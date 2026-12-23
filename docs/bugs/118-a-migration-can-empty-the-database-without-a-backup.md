---
id: 118
title: "A migration can empty the local database without a backup"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 117 review
repo: aso-light
files: backend/app/db/migration_guard.py, backend/alembic/env.py, backend/app/core/config.py, backend/tests/test_database_bootstrap.py, .gitignore
release:
---

# BUG 118 - A migration can empty the local database without a backup

> **TL;DR** — Nothing made a copy of the local database before a migration, and going back to the first version dropped every table without a question. A copy is made now each time the version changes, and the full drop is refused while the database holds an account. To go back: stop the server and put `aso_light.db.before-migration-…` in the place of `aso_light.db`.

## Symptom

From reading the code, not run:

- `alembic downgrade base` without `DATABASE_URL` uses the database of `.env`; `000_base_schema.py` calls `drop_all` there.
- `make dev`, `make migrate` and every app start migrate the database without a copy.
- The default path `./aso_light.db` depends on the start folder. An old, empty file in the repo root may come from that.

## Root cause

`alembic/env.py` falls back to the configured database for every command, and no step makes a backup.

## Fix

- `app/db/migration_guard.py`, called from `alembic/env.py`, so it covers `make migrate`, every app start and the `alembic` command. Before a SQLite file changes its version it is copied with SQLite's backup API to `<file>.before-migration-<time>-<old version>`, readable only by its owner. No copy, no migration.
- The first copy of each of the last three versions stays, and the newest copy: a migration that fails at every start does not push out the good copy. Files with any other name, such as your own `.bak-…`, are never removed.
- `alembic downgrade base` is refused while there is an account; `alembic -x drop-everything=yes downgrade base` does it, after a copy. A relative step such as `-1` is copied, not refused.
- The default path is absolute (`backend/aso_light.db`).
- `.gitignore` covers copies of a database and its journal files (`*.db.*`, `*.db-*`): they hold accounts and encrypted keys, and the repository is public.
- PostgreSQL gets the refusal, but no copy, so a relative step there has neither.

## Regression test

`backend/tests/test_database_bootstrap.py`: an older file is copied before the upgrade and one at the latest version is not; foreign files survive the clean-up; repeated failures keep the first copy; a `file:` URI is copied too; the full drop is refused with an account and works with the flag; the default path does not depend on the start folder.
