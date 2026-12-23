---
id: 046
title: "Deleting a credential or app fails on PostgreSQL once a price version exists"
status: fixed
priority: p2
created: 2026-12-02
updated: 2026-12-23
source: review 2026-12-02
repo: aso-light
files: backend/app/db/session.py, backend/app/db/delete.py, backend/app/models/clone_operation.py, backend/app/models/revenuecat_credential.py, backend/scripts/cleanup_test_credentials.py, backend/tests/test_delete_cascades.py, backend/tests/test_relationship_loading.py
---

# BUG 046 - Deleting a credential or app fails on PostgreSQL once a price version exists

> **TL;DR** — Deleting an App Store Connect key works on PostgreSQL since bug 083. What was left: SQLite did not check foreign keys, so tests could not see such a gap. It does now. One other delete, in a cleanup script, had the same gap and is fixed.

## Symptom

`price_versions` declares its foreign keys without a delete rule and `api/v1/credentials.py` deleted the credential with an ORM cascade that did not know the table. PostgreSQL refused at commit; SQLite left orphaned rows, and a new row with the same id could inherit them.

## Root cause

SQLite checks foreign keys only after `PRAGMA foreign_keys=ON`, which was set nowhere. Development and CI both run on SQLite.

## Fix

- The deletion itself: `delete_with_dependents` ([bug 083](083-asc-credential-cannot-be-deleted.md)) walks every table that points at the row.
- `app/db/session.py` turns the checks on for every SQLite connection of the app. Alembic has its own engine and stays without them: rebuilding a table there drops the old one, and SQLite would then delete the rows that point at it.
- Three foreign keys in the models had lost the `CASCADE` of their migration: `clone_operations.app_id`, `clone_operations.user_id`, `revenuecat_credentials.user_id`.
- `scripts/cleanup_test_credentials.py` still deleted keys with the ORM cascade, which the checks refuse once an app has a price version. It uses `delete_with_dependents` now.
- No migration for `price_versions`: nothing deletes an app or a user except through `delete_with_dependents`, and SQLite would have to rebuild the table that holds the price history.

`test_relationship_loading.py` switched the checks off on a pooled connection and left them off for later tests. It switches them back on now. The suite exposed no other child table; the script has no test and was found by reading every delete.

## Regression test

`backend/tests/test_delete_cascades.py`: SQLite refuses to delete an app that a price version points at, and models and migrations agree on every foreign key. The deletion of a whole credential is covered in `test_relationship_loading.py`.
