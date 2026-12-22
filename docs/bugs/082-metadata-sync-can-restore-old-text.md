---
id: 082
title: "A metadata sync can put old text back over a save made meanwhile"
status: open
priority: p2
created: 2026-12-22
updated: 2026-12-22
source: bug 051 review
repo: aso-light
files: backend/app/services/metadata/snapshot.py, backend/app/api/v1/metadata.py, backend/app/mcp/tools/metadata.py, backend/tests/test_metadata_sync_race.py
release:
---

# BUG 082 - A metadata sync can put old text back over a save made meanwhile

> **TL;DR** — A sync reads all metadata from Apple first and stores it at the end. A field saved in between is live at Apple, but the stored copy goes back to the old text, so the editor shows the old value until the next sync.

## Symptom

From reading the code, not reproduced. Start a sync, and save a field after the sync has read that locale but before it commits. Expected: the snapshot holds the saved text. Actual: it holds the old one, while Apple has the new one. Creating a locale runs the same sync.

## Root cause

`sync_app` in `services/metadata/snapshot.py` upserts every row from an answer that may be older than the row it replaces.

## Fix

Note the time before the first read, and do not overwrite a row whose `synced_at` is later than that.

## Regression test

`backend/tests/test_metadata_sync_race.py`: a row saved between the read and the commit keeps the saved text; the other rows are updated.
