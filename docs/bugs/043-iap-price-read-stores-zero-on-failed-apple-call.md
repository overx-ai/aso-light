---
id: 043
title: "A failed Apple call during an IAP price read is stored as a 0.00 price and switches the safety band off"
status: fixed
priority: p0
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: backend/app/services/asc/pricing.py, backend/app/services/pricing/safety.py, backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/tests/test_iap_price_read_failures.py
---

# BUG 043 - A failed Apple call during an IAP price read is stored as a 0.00 price and switches the safety band off

> **TL;DR** — A failed or missing price-point read during an IAP price sync was stored as 0.00, and a 0.00 current price switched the ±50% safety band off. The sync now fails loudly and stores nothing, and apply skips a non-positive current price with `current price unknown — sync first`. Nothing to do.

## Symptom

`services/asc/pricing.py:1082-1118`: `customer_price = 0.0`, `if pp_raw.status_code >= 400: break`, then the row is appended. `get_iap_prices`/`sync_iap_prices` persist it; IAP apply reads it (`api/v1/pricing.py:1857-1861`) and `safety.py:70` returns None for `<= 0`.

## Root cause

`get_iap_price_schedule` resolves each manual price by paging the territory's price-point ladder with raw
`http.get`. It started from `customer_price = 0.0`, left the loop with `break` on any status >= 400, and
appended the row whether or not the price point had been found, so a failed read looked exactly like a
resolved price of 0.00. `get_iap_prices` / `sync_iap_prices` (REST and MCP) upserted it into `IAPPrice`.
`safety_skip_item` then read `current_price <= 0` as "nothing to compare against" and returned `None`, the
same answer as for a territory that has no row at all, so the ±50% band was off for every such territory.

## Fix

- `get_iap_price_schedule` (`backend/app/services/asc/pricing.py`): a failed price-point page goes through
  the existing `_raise_for_asc_error`; a price point absent from every page raises
  `ASCAPIError(502, IAP_PRICE_POINT_MISSING_DETAIL)`. No row is built without a resolved price point. All
  five callers already catch `ASCAPIError` before their upsert loop (`asc_http_exception` on REST,
  `_asc_error` on MCP), so a failed read persists nothing. The never-priced path (schedule 404 -> probe ->
  `[]`) is untouched.
- The unresolved price point raises instead of being dropped from the result: IAP apply pads the schedule
  replace from the `IAPPrice` cache, so a territory without a row would be reset on the next apply.
- `safety_skip_item` (`backend/app/services/pricing/safety.py`): a non-positive current price returns a
  skip item with `UNKNOWN_CURRENT_PRICE_REASON` (`current price unknown — sync first`); only `None` stays
  unchecked. `force` still bypasses the check, as before.
- `PriceApplySkippedItem.diff_percent` is nullable (there is no diff from an unknown price); the two REST
  skip log lines print the reason instead of formatting `diff_percent`.
- The four `safety_skip_item` callers needed no change: each passes `current_price_by_code.get(tc)`, which
  is `None` for a territory with no stored price.

## Regression test

`backend/tests/test_iap_price_read_failures.py`:

- a 429 on a price-point page raises `ASCAPIError` (429);
- the REST `sync_iap_prices` on the same failure raises and leaves no `IAPPrice` row;
- a price point absent from the ladder raises;
- `safety_skip_item(current_price=0, ...)` returns a skip item with the unknown-price reason;
- `safety_skip_item(current_price=None, ...)` still returns `None`.

The first four failed before the fix (`DID NOT RAISE`, `assert None is not None`).
