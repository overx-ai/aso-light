---
id: 146
title: "A sync reports success although Apple failed"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 052 review
repo: aso-light
files: backend/app/services/asc/apps.py, backend/app/services/asc/errors.py, backend/app/services/asc/price_point_cache.py, backend/app/services/asa/sync.py, backend/app/services/asa/errors.py, backend/app/services/asa/auth.py, backend/app/api/v1/apps.py, backend/app/api/v1/pricing.py, backend/app/mcp/tools/apps.py, backend/app/mcp/tools/pricing.py, backend/app/schemas/app.py, backend/app/schemas/pricing.py, frontend/src/lib/resultToasts.ts, frontend/src/lib/hooks.ts, frontend/src/types/index.ts, backend/tests/test_sync_failures.py
release:
---

# BUG 146 - A sync reports success although Apple failed

> **TL;DR** — Syncing apps, price tiers or Apple Ads could say "complete" although Apple refused some or all of it. A sync now names what failed and why. If you use Apple Ads, run one full sync to fill gaps an earlier failure may have left: MCP `asa_sync` with `full=true`; the button in Settings loads 90 days only for a key that never synced.

## Symptom

- **Apps:** a key that Apple rejects, or that cannot be decrypted, was skipped. The answer was a success with 0 apps, or with the apps of the other keys only.
- **Price tiers:** countries that failed were only logged. The answer named every country as synced.
- **Apple Ads:** a sync that ended as `partial` showed "ASA sync complete". It also moved `last_synced_at`, and the next sync asks only for the days since then: up to 90 days stayed missing for good. A key rejected at sign-in was a 500 without a reason.

All reproduced with a stand-in for Apple.

## Root cause

`sync_apps_for_credentials` and `fetch_and_cache_all` logged a failure and returned only what worked. `run_sync` went on after the organisation list had failed, and `useASASync` did not read the `status` it got.

## Fix

- **Apps:** `failures` names each key with its reason. When every key fails, REST answers 502 and MCP raises, with the same text.
- **Price tiers:** `fetch_and_cache_all` returns the finished `PricePointSyncResponse` with `territories_failed` and Apple's first reason. It raises when every country it had to load failed; countries stored before do not count.
- **Apple Ads:** a refused sign-in or organisation list ends the sync as `failed`. `last_synced_at` moves only after a complete sync. `error_log` holds `asa_error_detail`, never the exception text; that goes to the server log. Each write has a savepoint, because one refused row made the session unusable and the whole sync a 500.
- **Page:** yellow for a sync with gaps, red for a failed one, both on screen for ten seconds.

`app/jobs/daily_sync.py` uses none of the three.

## Regression test

`backend/tests/test_sync_failures.py` and "sync toasts" in `frontend/src/lib/resultToasts.test.ts`.
