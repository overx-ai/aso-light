---
id: 044
title: "IAP whole-schedule replace re-submits stale cached prices"
status: open
priority: p1
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/tests/test_iap_apply_stale_cache.py
---

# BUG 044 - IAP whole-schedule replace re-submits stale cached prices

> **TL;DR** — IAP apply rebuilds Apple's whole schedule from local `IAPPrice` rows with no freshness check, never drops rows Apple no longer has, and does not update the rows afterwards. A change made in App Store Connect since the last sync is silently overwritten.

## Symptom

`_assert_iap_schedule_replaceable` (`api/v1/pricing.py:1222-1256`) only guards the empty cache. The preserve loop (`:1950-1959`) re-submits untouched territories from the cache. The MCP apply (`mcp/tools/pricing.py:1983-2145`) does not refresh local rows after applying, so two applies in a row use pre-apply data.

## Root cause

The cache is treated as Apple's current schedule, but nothing keeps it current.

## Fix

- Inside apply, re-read the schedule from Apple and build the preserve list from that answer (one read per apply), in a helper shared by REST and MCP.
- On sync, delete local rows for territories missing from Apple's answer.
- After a successful apply, write the applied price points back to the local rows.

## Regression test

`backend/tests/test_iap_apply_stale_cache.py`: the cache says territory X is at point A, the fake Apple says B; applying to territory Y preserves B for X.
