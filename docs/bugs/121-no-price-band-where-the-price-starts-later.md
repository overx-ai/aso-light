---
id: 121
title: "No ±50% check where a subscription's price starts later"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 077 review
repo: aso-light
files: backend/app/services/asc/pricing.py, backend/app/services/pricing/safety.py, backend/app/services/pricing/sync.py, backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/tests/test_subscription_apply_unsynced.py, backend/tests/test_subscription_price_sync_schedule.py
release:
---

# BUG 121 - No ±50% check where a subscription's price starts later

> **TL;DR** — In a country whose only yearly price at Apple starts on a later date, an apply sent any new price without the ±50% check. It is now compared with that upcoming price. REST and MCP answers name the date of a skipped country; the web page does too since [bug 165](165-web-page-hides-prices-that-start-later.md).

## Symptom

Reproduced with a fake Apple, by REST and MCP. The only price for Germany starts in the future. Apply 99.99 there. Expected: a comparison with the upcoming price, or a refusal. Actual: 99.99 is sent undated, so it can take effect at once, without `force`.

## Root cause

`assert_subscription_prices_synced` reads only prices in effect today. A country with a later price looks like one without any price, and the new price counts as its first.

## Fix

- `get_subscription_prices(with_upcoming=True)` also returns the first later price of a country that has none in effect, from the same read.
- `assert_subscription_prices_synced` hands those prices to the apply, which uses them for the ±50% check. The reason of a skipped country names the start date.
- `force` still applies the price. An accepted price is sent undated as before, so it is the country's opening price. The later price is not touched, so it should replace the applied one on its date. That Apple accepts an undated price beside a later one is an assumption, not tried against the live API.
- Not covered: a country with only the monthly plan has no upfront price to compare with.
- Not covered: the preview of the web page. It knows no current price for such a country, so it says the limit cannot check it and shows no force button. The offer after the apply came with [bug 165](165-web-page-hides-prices-that-start-later.md).
- The check and the plan lookup of bug 120 share one read of the price list.

## Regression test

`backend/tests/test_subscription_apply_unsynced.py`, by REST and MCP: a price far from the upcoming one is skipped with the date in the reason, `force` or a near price is applied undated, all with one read. A country without any price works as before.

`backend/tests/test_subscription_price_sync_schedule.py`: the earliest later upfront price is picked in either order, never a monthly one, and never where a price is in effect.
