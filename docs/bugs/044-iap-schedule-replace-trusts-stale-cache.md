---
id: 044
title: "IAP whole-schedule replace re-submits stale cached prices"
status: fixed
priority: p1
created: 2026-12-02
updated: 2026-12-22
source: review 2026-12-02
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/tests/test_iap_apply_stale_cache.py
---

# BUG 044 - IAP whole-schedule replace re-submits stale cached prices

> **TL;DR** — IAP apply rebuilt Apple's whole schedule from local rows that nothing kept current, so a price changed in App Store Connect since the last sync was silently overwritten. Every apply now starts from Apple's live schedule and refuses when that read is incomplete. Nothing to do.

## Symptom

`_assert_iap_schedule_replaceable` (`api/v1/pricing.py:1222-1256`) only guards the empty cache. The preserve loop (`:1950-1959`) re-submits untouched territories from the cache. The MCP apply (`mcp/tools/pricing.py:1983-2145`) does not refresh local rows after applying, so two applies in a row use pre-apply data.

## Root cause

Both apply flows took the `IAPPrice` rows as Apple's current schedule, but nothing kept them current. Only an
explicit sync wrote them, it never deleted a row, and an apply did not store what it had just sent. Apple
replaces the whole schedule on each apply, so every stale row went back to Apple as a live price. The ±50%
band and the saved version compared against the same stale rows.

## Fix

- New `backend/app/services/pricing/sync.py`, used by the sync route, the MCP sync tool and both applies:
  - `sync_iap_prices` reads the whole schedule, then upserts the rows and deletes those of territories Apple
    no longer lists.
  - `refresh_iap_prices_for_apply` does the same for an apply, with the empty-cache guard on the same single
    read (replaces `_assert_iap_schedule_replaceable`; still 409 / `ToolError`).
  - `store_applied_iap_prices` writes the applied points back once Apple has accepted them.
- `get_iap_price_schedule` raises when the schedule has no price link, a page has no data or a price id cannot
  be decoded. It used to skip these, which would now delete rows.
- It also returns each entry's start and end date. Only the price in effect today is mirrored: without this,
  the live re-read would have submitted a scheduled future price as the current one. Two different prices in
  effect for one territory are refused.
- An apply is refused, with nothing sent, when Apple reports no current prices while we hold some (409 / `ToolError`)
  and when Apple lists a territory we do not know (502). An explicit sync accepts both.
- Known amounts are reused, so an unchanged worldwide IAP costs 2 Apple reads per apply instead of 177.
- Not fixed here: scheduled changes are still dropped ([bug 071](071-iap-apply-drops-scheduled-price-changes.md)).

## Regression test

`backend/tests/test_iap_apply_stale_cache.py`, on REST and MCP: the live point is preserved over the cached
one; a territory Apple dropped is not re-submitted and a sync deletes its row; applied points are stored and
kept by the next apply; a failed read changes no row and sends nothing; a refused apply stores nothing new;
the safety band uses the live price; the guard reads once; a scheduled price is never submitted as current.
Plus three incomplete-schedule reads. 21 of 23 failed before the fix; the two that passed pin the guard.
