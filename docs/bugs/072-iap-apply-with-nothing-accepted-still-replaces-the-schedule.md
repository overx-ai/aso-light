---
id: 072
title: "An IAP apply with nothing accepted still replaces the schedule"
status: open
priority: p2
created: 2026-12-22
updated: 2026-12-22
source: bug 044 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/tests/test_price_versions.py, backend/tests/test_iap_apply_stale_cache.py
release:
---

# BUG 072 - An IAP apply with nothing accepted still replaces the schedule

> **TL;DR** — When every requested territory is skipped or fails, the apply still sends the preserved prices to Apple. That gains nothing, drops scheduled changes, and can change the IAP's base territory.

## Symptom

Apply one price that the ±50% band skips, on an IAP with other prices. Expected: no write to Apple. Actual: `set_iap_price` is called with the preserved prices. Also, the base territory sent is the request's `base_territory_code` (default `US`), never the one the IAP has at Apple.

## Root cause

Both apply flows test `if price_entries`, which includes the preserved entries, instead of the accepted ones. Apple's current base territory is never read.

## Fix

Send only when at least one requested price was accepted; still record the version. Read the current base territory with the schedule and keep it unless the request names another one. The same territory twice in one request is refused. One test asserts today's behaviour on purpose and has to change.

## Regression test

REST and MCP: an apply whose only item is skipped makes no write; an IAP based in GB keeps GB when the request names no base; a duplicate territory is refused.
