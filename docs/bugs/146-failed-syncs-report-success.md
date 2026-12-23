---
id: 146
title: "A sync reports success although Apple failed"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 052 review
repo: aso-light
files: backend/app/services/asc/apps.py, backend/app/api/v1/apps.py, backend/app/mcp/tools/apps.py, backend/app/schemas/app.py, backend/app/services/asc/price_point_cache.py, backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, frontend/src/lib/hooks.ts, frontend/src/types/index.ts, backend/tests/test_sync_failures.py
release:
---

# BUG 146 - A sync reports success although Apple failed

> **TL;DR** — Syncing apps, price tiers or Apple Ads can say "complete" although Apple refused some or all of it. Until fixed: if a sync finds fewer apps than you expect, test the key on the Credentials page.

## Symptom

From reading the code, not reproduced:

- **Apps:** a key that Apple rejects, or that cannot be decrypted, is skipped. The answer is a success with 0 apps, or with the apps of the other keys only.
- **Price tiers:** countries that failed are only logged. The answer names every country as synced.
- **Apple Ads:** a sync that ended as `failed` or `partial` shows "ASA sync complete".

## Root cause

`sync_apps_for_credentials` and `fetch_and_cache_all` log a failure and return only what worked. `useASASync` does not read the `status` it gets.

## Fix

- Both services also return what failed, with the reason (`asc_error_detail`); the routes and the MCP tools pass it on. When every key or every country failed, the answer is an error.
- The page shows a yellow message that names the key or the number of countries and the reason. For Apple Ads it uses `status` and the first entry of `error_log`, without raw exception text.
- `app/jobs/daily_sync.py` uses neither service.

## Regression test

`backend/tests/test_sync_failures.py`: one rejected key of two is named and the other one is synced, only rejected keys are an error, a failed country is counted as failed.
