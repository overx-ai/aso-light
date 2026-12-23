---
id: 082
title: "A metadata sync can put old text back over a save made meanwhile"
status: fixed
priority: p2
created: 2026-12-22
updated: 2026-12-23
source: bug 051 review
repo: aso-light
files: backend/app/services/metadata/snapshot.py, backend/app/services/metadata/bulk.py, backend/app/api/v1/metadata.py, backend/app/mcp/tools/metadata.py, backend/tests/test_metadata_sync_race.py
release:
---

# BUG 082 - A metadata sync can put old text back over a save made meanwhile

> **TL;DR** — If you saved a text while a metadata sync was running, the editor could show the old text again, although Apple had the new one. A sync now leaves texts alone that were saved while it was reading. Nothing to do.

## Symptom

Reproduced with a fake Apple. Start a sync, and save a field after the sync has read that locale but before it commits. Expected: the snapshot holds the saved text. Actual: it holds the old one, while Apple has the new one. Creating a locale runs the same sync.

## Root cause

`sync_app` in `services/metadata/snapshot.py` replaced every row with an answer that can be older than the row. It also deleted languages added meanwhile. A save did not update `synced_at`, so the two could not be told apart.

## Fix

- Every save (REST, MCP, bulk edit) sets `synced_at`. A sync sets it to the time it started reading, not the time it ended.
- `_upsert_localizations` neither replaces nor deletes a row that is newer than the start of the sync. Of two syncs of the same version, the one that started later wins. A row of another version is still replaced, and so is a row with a time in the future (the clock was set back).

Known limit: a language deleted while a sync runs can come back in the editor until the next sync (backlog B-085).

## Regression test

`backend/tests/test_metadata_sync_race.py`: a save by REST, MCP and bulk edit, an added language, two overlapping syncs in both orders, a new version, and a time in the future.
