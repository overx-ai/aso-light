---
id: 108
title: "A deleted Apple Ads key leaves its metrics and access token behind"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 083 review
repo: aso-light
files: backend/app/api/v1/asa.py, backend/app/mcp/tools/asa.py, backend/app/services/asa/auth.py, backend/app/db/delete.py, backend/tests/test_asa_auth.py
release:
---

# BUG 108 - A deleted Apple Ads key leaves its metrics and access token behind

> **TL;DR** — After an Apple Ads key is deleted, its metrics stay on SQLite, and its access token stays in memory for up to an hour. The next key can get the same id and then show those metrics or use that token, even if it belongs to another user. Affects only installs with an Apple Ads key.

## Symptom

From reading the code, not reproduced. On SQLite, delete the newest Apple Ads key and add another. Expected: the new key starts empty. Actual: it can get the old id, and the old daily metrics and sync history count as its own.

## Root cause

`session.delete(cred)` relies on database delete rules for `asa_metric_daily` and `asa_sync_operations`, and SQLite does not run them (see bug 083). The token cache in `services/asa/auth.py` is keyed by the credential id and is not cleared on delete (backlog B-037).

## Fix

- Both delete paths (REST and MCP) call one function that uses `delete_with_dependents` and clears the cached token.
- Remove backlog row B-037 with it.

## Regression test

After a delete no row points at the key, with and without enforced foreign keys, and a new key with the same id gets no cached token.
