---
id: 154
title: "Applying or cloning subscription prices keeps trying every country during an Apple outage"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 079
repo: aso-light
files: backend/app/services/asc/errors.py, backend/app/services/asc/pricing.py, backend/app/services/pricing/sync.py, backend/app/services/pricing/intro_offers.py, backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/app/services/asc/clone.py, backend/tests/test_price_apply_outage.py, backend/tests/test_clone_intro_offers.py
release:
---

# BUG 154 - Applying or cloning subscription prices keeps trying every country during an Apple outage

> **TL;DR** — If Apple could not be reached while subscription prices were applied, each remaining country was tried with all its retries, so the page could hang for over an hour. The apply and the clone now stop at the first such failure and name the countries not tried. After an apply, check the country that got no answer in App Store Connect, then apply the rest; after a clone, retry it.

## Symptom

Reproduced in the test. Apply prices for 175 countries while connections to Apple fail. Expected: the apply stops soon and names the countries not tried. Actual: one country after the other goes through six attempts.

## Root cause

The loops around `create_subscription_price` in `api/v1/pricing.py`, `mcp/tools/pricing.py` and `SubscriptionCloner._copy_prices` have no stop. Each loop can also read price points from Apple first: REST and MCP when the tiers are not cached (`fetch_and_cache`, whose error a broad `except Exception` hides), the clone for every country. The clone's introductory offer loop has no stop either. The free trials got one with [bug 079](079-free-trial-apply-keeps-trying-in-an-outage.md).

## Fix

- `is_outage(exc, create=True)` in `services/asc/errors.py` holds the rule that the free trials already had: no answer or a rate limit after all retries stops the loop; a 5xx on a POST does not, because the client does not retry it. A 5xx on a read stops it too, but an unreadable or incomplete answer for one country does not.
- The REST and MCP applies, the clone's prices and the clone's introductory offers use it, for the writes and for the price points they read first.
- The countries not tried count as failed. One text names up to five and counts the rest (`not_tried` in `services/pricing/sync.py`). The price version is saved as before.
- After an outage the free trial of the same apply still makes its first read, and later clone steps still start: each ends after its own retries.

## Regression test

`backend/tests/test_price_apply_outage.py`, by REST and MCP: no answer on the second country stops the apply, the rest are named and the first stays applied; a rate limit while price tiers are read stops it; one 5xx does not. The clone stops the same way and ends `partial`; an incomplete list for one country does not stop it. `test_clone_intro_offers.py`: the offers stop too.
