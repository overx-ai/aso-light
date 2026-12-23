---
id: 108
title: "A deleted Apple Ads key leaves its metrics and access token behind"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 083 review
repo: aso-light
files: backend/app/api/v1/asa.py, backend/app/mcp/tools/asa.py, backend/app/services/asa/auth.py, backend/app/services/asa/client.py, backend/tests/test_asa_credential_delete.py, backend/tests/test_asa_auth.py
release:
---

# BUG 108 - A deleted Apple Ads key leaves its metrics and access token behind

> **TL;DR** — On SQLite, a new Apple Ads key could show the metrics of a deleted one, and for up to an hour use the access token of a deleted or rejected one, even another user's. Deleting now removes everything, and a token belongs to exactly one stored key. Nothing to do.

## Symptom

Reproduced. On SQLite, delete the newest Apple Ads key and add another. Expected: the new key starts empty. Actual: it can get the old id, and the old daily metrics and sync history count as its own.

A second way, reproduced too: user A adds a key that Apple rejects. The row is rolled back, but its token stays cached. User B adds a key, gets the same id, and the check at Apple runs with A's token.

## Root cause

`session.delete(cred)` relies on database delete rules for `asa_metric_daily` and `asa_sync_operations`, and SQLite does not run them (see bug 083). The token cache in `services/asa/auth.py` is keyed by the credential id and is not cleared on delete (backlog B-037).

## Fix

- Both delete paths (REST and MCP) use `delete_with_dependents`, so no metrics or sync history stay behind.
- The token cache is keyed by the ciphertext of the stored key, which differs for every saved key, instead of the row id. Clearing the token on delete would not have covered rejected keys, nor a sync that is still running and stores the token again. Backlog B-037 is done with it.

**Limits.** Rows left behind by an earlier delete stay, and on SQLite a key that gets that id shows them. On SQLite a delete during a running sync of any key fails with "database is locked" and removes nothing; try again when the sync is done. On PostgreSQL the delete waits for the sync and then removes its rows too (from reading the code). Only a sync that has read the key but not yet written anything when the delete commits can still leave rows, on SQLite.

## Regression test

`backend/tests/test_asa_credential_delete.py`: after a delete by REST or MCP no row points at the key; a key added after a rejected one asks Apple with its own token.
