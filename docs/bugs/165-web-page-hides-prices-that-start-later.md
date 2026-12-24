---
id: 165
title: "The pricing page does not show a price that starts later, nor which countries an apply skipped"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-24
source: bug 121 review
repo: aso-light
files: frontend/src/lib/forceSkipped.ts, frontend/src/lib/resultToasts.ts, frontend/src/lib/confirm.tsx, frontend/src/pages/PricingPage.tsx, backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/tests/test_price_apply_outage.py
release:
---

# BUG 165 - The pricing page does not show a price that starts later

> **TL;DR** — If a country's only price at Apple starts later, the apply skipped the country and the page only said "1 skipped". It now names each skipped country with the reason and the date, and asks whether to send those prices anyway. Nothing to do.

## Symptom

From reading the code. A subscription's only German price starts in the future. The preview shows no current price, and the confirm window says that the limit cannot check such countries. The apply skips Germany when the new price is more than 50% away; the message gives a count, without the country or the date.

## Root cause

The preview knows only stored prices, and a sync stores none before the start date. The page never shows the `skipped_items` of the answer.

## Fix

- The message after an apply names the skipped countries and the reasons, up to three.
- After an apply that skipped countries, a window lists all of them with the old price, the new price and the reason, for subscriptions and in-app purchases. Confirming sends exactly these prices again with `force`, without the free trial. The countries the preview already marked as skipped are not sent, as before, so they are not in this list.
- The window does not open if the page was left during the apply or another question is open. The message still appears; sync the prices, then preview and apply again to get the offer.
- A country whose stored price is unreadable is not offered: `force` does not help there.
- The "Not tried" line of [bug 154](154-price-writes-keep-trying-during-an-outage.md) and the failure that stopped the apply come first in `errors`, by REST and MCP, so the message always shows them.

Not changed: the preview still shows no current price for such a country.

## Regression test

- `frontend/src/lib/forceSkipped.test.ts`: only the skipped prices are offered, all are named, unreadable prices are not offered, and an open question is not replaced.
- `frontend/src/lib/resultToasts.test.ts`: the message names the country and the reason.
- `backend/tests/test_price_apply_outage.py`: the failure that stopped the apply and the "Not tried" line come before earlier errors.
