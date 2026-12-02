---
id: 043
title: "A failed Apple call during an IAP price read is stored as a 0.00 price and switches the safety band off"
status: open
priority: p0
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: backend/app/services/asc/pricing.py, backend/app/services/pricing/safety.py, backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/tests/test_iap_price_read_failures.py
---

# BUG 043 - A failed Apple call during an IAP price read is stored as a 0.00 price and switches the safety band off

> **TL;DR** — `get_iap_price_schedule` breaks out of its price-point loop on any 4xx/5xx and still appends the row with `customer_price = 0.0`; `safety_skip_item` treats `current_price <= 0` as "no check". One 429 during a sync lets the next apply move those territories by any amount.

## Symptom

`services/asc/pricing.py:1082-1118`: `customer_price = 0.0`, `if pp_raw.status_code >= 400: break`, then the row is appended. `get_iap_prices`/`sync_iap_prices` persist it; IAP apply reads it (`api/v1/pricing.py:1857-1861`) and `safety.py:70` returns None for `<= 0`.

## Root cause

A failed read is indistinguishable from a resolved price, and "0" doubles as "unknown" in the safety check.

## Fix

- Raise `ASCAPIError` on a non-2xx price-point page instead of `break`; never append a row whose price point was not found.
- In `safety_skip_item`, a known-but-non-positive current price is a skip with reason `current price unknown — sync first` (only `None` on a product with no schedule stays unchecked).
- Keep REST and MCP on the shared helper so both get the change.

## Regression test

`backend/tests/test_iap_price_read_failures.py`: a 429 on a price-point page raises and persists nothing; `safety_skip_item(current_price=0, ...)` returns a skip item.
