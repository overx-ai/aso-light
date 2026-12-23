---
id: 077
title: "A subscription price sync keeps prices Apple no longer has"
status: open
priority: p1
created: 2026-12-22
updated: 2026-12-23
source: bug 049 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/app/services/pricing/sync.py, backend/tests/test_price_sync_service.py
release:
---

# BUG 077 - A subscription price sync keeps prices Apple no longer has

> **TL;DR** — A subscription sync updates and adds rows but never deletes one. A territory Apple no longer prices stays in the cache, and the ±50% band, the start date and the preview use its old price.

## Symptom

Remove a territory's price at Apple, then sync. Expected: its row is gone, as for an IAP since bug 044. Actual: the old row stays and counts as synced.

Worse since [bug 080](080-price-sync-ignores-plan-type.md): a monthly price that was stored as the yearly one stays in countries without an upfront price in effect. A clone then gives the new yearly product that monthly amount.

## Root cause

`sync_subscription_prices` (REST and MCP) loops over Apple's answer only. The IAP sync in `services/pricing/sync.py` deletes rows missing from a complete answer.

## Fix

Do the same for subscriptions, only after a complete read. Spec 037 moves this loop into the shared service; whichever lands first does it.

## Regression test

After a sync, a stored territory missing from Apple's answer has no row; a failed read deletes nothing.
