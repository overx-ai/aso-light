---
id: 127
title: "Negative keywords break the Apple Ads sync"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 108 review
repo: aso-light
files: backend/app/models/asa.py, backend/app/services/asa/sync.py, backend/alembic/versions/, backend/tests/test_asa_negative_keyword_sync.py
release:
---

# BUG 127 - Negative keywords break the Apple Ads sync

> **TL;DR** — An Apple Ads sync stops at the first negative keyword, and what comes after it in that organization is not updated. The sync history then shows a raw database error.

## Symptom

Reproduced on SQLite. Sync an organization with one negative keyword. Expected: it is stored. Actual: "ON CONFLICT clause does not match any PRIMARY KEY or UNIQUE constraint", in the `error_log` of the operation too. PostgreSQL needs the same constraint and probably aborts the whole sync (from reading).

## Root cause

`sync.py` upserts on `asa_negative_keyword_id`, but neither the model nor the migration has a unique index on it.

## Fix

- Unique indexes on (`campaign_id`, `asa_negative_keyword_id`) and (`ad_group_id`, `asa_negative_keyword_id`), with a migration, and the upsert on the matching pair. Not on Apple's id alone: two users can sync the same organization, and one would take over the other's row.
- Write a fixed text to `error_log` and the exception to the log.

## Regression test

Two syncs in a row store a negative keyword of a campaign and one of an ad group once each; two users with the same organization each keep their own.
