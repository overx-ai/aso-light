---
id: 046
title: "Deleting a credential or app fails on PostgreSQL once a price version exists"
status: open
priority: p2
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: backend/app/db/session.py, backend/app/models/price_version.py, backend/app/models/clone_operation.py, backend/app/models/app.py, backend/alembic/versions/, backend/tests/test_delete_cascades.py
---

# BUG 046 - Deleting a credential or app fails on PostgreSQL once a price version exists

> **TL;DR** — `price_versions.app_id/user_id` have no `ondelete`, and SQLite never enforces foreign keys here, so dev and CI orphan the rows while PostgreSQL raises at commit. Enforce foreign keys on SQLite and add the missing cascades.

## Symptom

`alembic/versions/c3a9e1f4b7d2_add_price_versions.py:40-41` declares the FKs bare; `models/app.py:40-55` cascades only four child collections; `api/v1/credentials.py:153` deletes the credential and its apps. No `PRAGMA foreign_keys=ON` anywhere. `models/clone_operation.py:30-31` omits the `ondelete` its migration has.

## Root cause

FK enforcement is off in every environment that runs tests, so the gap was never observable.

## Fix

- `PRAGMA foreign_keys=ON` on every SQLite connection (engine `connect` event).
- `ondelete="CASCADE"` on `price_versions` FKs (model + one migration, dialect-aware like the existing ones) and on the `clone_operations` model to match its migration.
- Fix whatever other child tables the now-enforcing test suite exposes; list them here.

## Regression test

`backend/tests/test_delete_cascades.py`: create app + price version + clone operation, delete the credential, commit succeeds and no rows remain.
