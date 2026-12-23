---
id: 118
title: "A migration can empty the local database without a backup"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 117 review
repo: aso-light
files: backend/alembic/env.py, backend/app/db/bootstrap.py, backend/app/core/config.py, backend/tests/test_database_bootstrap.py
release:
---

# BUG 118 - A migration can empty the local database without a backup

> **TL;DR** — Going back to the first database version drops every table, and nothing makes a copy before a migration. Copy `backend/aso_light.db` before you run `alembic downgrade`.

## Symptom

From reading the code, not run:

- `alembic downgrade base` without `DATABASE_URL` uses the database of `.env`; `000_base_schema.py` calls `drop_all` there.
- `make dev`, `make migrate` and every app start migrate the database without a copy.
- The default path `./aso_light.db` depends on the start folder. An old, empty file in the repo root may come from that.

## Root cause

`alembic/env.py` falls back to the configured database for every command, and no step makes a backup.

## Fix

- Before migrating a SQLite file that is not at the latest version, copy it with SQLite's backup API to `aso_light.db.bak-<old version>` and keep the last three.
- Refuse a downgrade to base on a database that holds users, unless a flag says so.
- Make the default path absolute.

## Regression test

In `test_database_bootstrap.py`: an older file is copied before the upgrade, one at the latest version is not, and a downgrade to base with a user is refused.
