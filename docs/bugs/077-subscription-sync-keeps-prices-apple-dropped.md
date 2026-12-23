---
id: 077
title: "A subscription price sync keeps prices Apple no longer has"
status: fixed
priority: p1
created: 2026-12-22
updated: 2026-12-23
source: bug 049 review
repo: aso-light
files: backend/app/services/pricing/sync.py, backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/tests/test_price_sync_service.py
release:
---

# BUG 077 - A subscription price sync keeps prices Apple no longer has

> **TL;DR** — A subscription price sync added and updated prices but never removed one that Apple no longer has, so previews, the ±50% band and clones could use an old price. A sync now makes the stored prices equal to Apple's. Sync each subscription's prices once.

## Symptom

Remove a territory's price at Apple, then sync. Expected: its row is gone, as for an IAP since bug 044. Actual: the old row stays and counts as synced.

Worse since [bug 080](080-price-sync-ignores-plan-type.md): a monthly price that was stored as the yearly one stays in countries without an upfront price in effect. A clone then gives the new yearly product that monthly amount.

## Root cause

`sync_subscription_prices` (REST and MCP) loops over Apple's answer only. The IAP sync in `services/pricing/sync.py` deletes rows missing from a complete answer.

## Fix

- `sync_subscription_prices` in `services/pricing/sync.py` deletes the row of every country without an upfront price in effect at Apple. REST and MCP both call it; their two loops are gone, and in-app purchases share the row code.
- Rows are deleted only after a complete read. A failed page or a price without a country stops the sync and changes nothing.
- If Apple reports no prices at all, all rows go, as for an in-app purchase.
- This is the subscription half of spec 037. Left there: the in-app purchase price routes, which still have a loop of their own ([bug 073](073-iap-price-read-caches-scheduled-prices.md)).

**Limit.** A country whose first price starts later has no row until that day. An apply there counts as its opening price: it takes effect at once. Since [bug 121](121-no-price-band-where-the-price-starts-later.md) the ±50% band compares it with that later price.

## Regression test

`backend/tests/test_price_sync_service.py`, by REST and MCP: a country missing from Apple's answer has no row after a sync, another subscription keeps its rows, and an incomplete read changes nothing.
