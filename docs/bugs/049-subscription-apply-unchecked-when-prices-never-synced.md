---
id: 049
title: "Subscription price apply skips the safety band when prices were never synced"
status: fixed
priority: p1
created: 2026-12-02
updated: 2026-12-22
source: review 2026-12-02
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/tests/test_subscription_apply_unsynced.py
---

# BUG 049 - Subscription price apply skips the safety band when prices were never synced

> **TL;DR** — A subscription apply took a price missing from the local cache for "no price at Apple" and skipped the ±50% band. It now asks Apple first and refuses the whole apply when a price there is not synced here. Nothing to do.

## Symptom

`api/v1/pricing.py:852-866` reads cached prices; `safety.py:70` returns None for a missing price. Apply to a subscription imported by app sync but never price-synced: nothing is skipped.

## Root cause

Both apply paths (REST and MCP) read current prices from the `SubscriptionPrice` rows only, and took a missing
row to mean "no price at Apple". It can also mean "never synced". `current_price` was then `None`, so:

- `safety_skip_item` had nothing to compare with and let any price through;
- `keeps_current_price` returned False, so an increase reached existing subscribers even when asked not to;
- `subscription_price_start_date` returned no date, so the change went out as an initial price, which Apple
  refuses for an approved subscription (bug 013) but can accept before approval.

The same happened for one missing territory in an otherwise synced subscription. The IAP side had a guard, the
subscription side did not.

## Fix

- `assert_subscription_prices_synced` in `backend/app/services/pricing/sync.py`, called by both apply paths before
  any write. If a requested territory has no local row, it reads Apple's current prices once. If Apple holds a
  price for any such territory, the whole apply is refused and up to five territories are named.
- `SubscriptionPricesUnsyncedError` becomes 409 in REST and `ToolError` in MCP. `force` does not bypass it.
- A territory with no price at Apple applies as before. When every requested territory has a row, nothing extra
  is read. A failed read, or a price Apple returns without its territory, stops the apply before any write.
- An unknown territory code refuses the whole apply (400 / `ToolError`) before any call. It used to stop the loop
  halfway, with earlier prices already at Apple and no saved version.
- `POST .../sync` maps an Apple failure like its IAP twin; it was a raw 500.
- The frontend apply toast shows the backend's message, which it used to replace with "please try again".

Not covered: an apply with no items and only a free trial requests no territory, so it is not checked ([bug 076](076-free-trial-apply-deletes-live-offers.md)).

## Regression test

`backend/tests/test_subscription_apply_unsynced.py`, REST and MCP: refused with no write for an empty cache and for
one missing territory, with and without `force`; a sync and then the same apply works; no price at Apple applies
undated; every row present reads nothing extra; a failed read writes nothing.
