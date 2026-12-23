---
id: 163
title: "A percent sign in the database address stops the server start"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 118 review
repo: aso-light
files: backend/app/db/bootstrap.py, backend/alembic/env.py, backend/tests/test_database_bootstrap.py
release:
---

# BUG 163 - A percent sign in the database address stops the server start

> **TL;DR** — With a `%` in `DATABASE_URL`, for example an encoded sign in a PostgreSQL password, migrations and the server start stop with an error. The local SQLite file is not affected. Until fixed: use a password without special characters.

## Symptom

Set `DATABASE_URL=postgresql+asyncpg://u:a%40b@host/db` and start the server. Expected: it starts. Actual: `ValueError: invalid interpolation syntax`. Seen in a probe through `_alembic_config`.

## Root cause

`set_main_option` writes to a `ConfigParser`, which reads `%` as the start of a placeholder. `_alembic_config` and `alembic/env.py` pass the address as it is.

## Fix

Double each `%` in both places.

## Regression test

An address with `%40` comes back unchanged from the Alembic config.
