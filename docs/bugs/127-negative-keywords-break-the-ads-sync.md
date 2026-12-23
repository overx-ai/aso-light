---
id: 127
title: "Negative keywords break the Apple Ads sync"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 108 review
repo: aso-light
files: backend/app/models/asa.py, backend/app/services/asa/sync.py, backend/app/api/v1/asa_app.py, backend/app/mcp/tools/asa.py, backend/alembic/versions/e3b7d1f9a2c6_asa_negative_keywords_unique.py, backend/tests/test_asa_negative_keyword_sync.py, backend/tests/test_database_bootstrap.py
release:
---

# BUG 127 - Negative keywords break the Apple Ads sync

> **TL;DR** — An Apple Ads sync stopped at the first negative keyword, and what came after it in that organization was not updated. It now stores them. If you use Apple Ads, run MCP `asa_sync` with `full=true` once.

## Symptom

Sync an organization with one negative keyword. Expected: it is stored. Actual: "ON CONFLICT clause does not match any PRIMARY KEY or UNIQUE constraint" in the server log. Since bug 146 the sync was then `partial` every time, so each further one loaded the same days again. Reproduced on SQLite; PostgreSQL needs the same constraint (from reading).

## Root cause

`sync.py` upserted on `asa_negative_keyword_id`, but neither the model nor the migration had a unique index on it.

## Fix

- Unique indexes on (`campaign_id`, `asa_negative_keyword_id`) and (`ad_group_id`, `asa_negative_keyword_id`). Not on Apple's id alone: two users can sync the same organization, and one would take over the other's row.
- Migration `e3b7d1f9a2c6` first removes duplicates and keeps the newest row. Adding a negative by hand could create them.
- `store_negative_keywords` upserts on the matching pair. The sync and both add routes use it, so adding a negative that is already stored returns that row.

## Regression test

`backend/tests/test_asa_negative_keyword_sync.py`, and `test_duplicate_negative_keywords_collapse_to_the_newest` in `test_database_bootstrap.py`.
