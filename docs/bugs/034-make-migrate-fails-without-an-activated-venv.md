---
id: 034
title: "make migrate fails without an activated venv"
status: open
priority: p2
created: 2026-11-28
updated: 2026-11-28
source: audit
repo: aso-light
files: Makefile, CONTRIBUTING.md
release:
---

# BUG 034 - make migrate fails without an activated venv

> **TL;DR** — `migrate` and `migration` call bare `alembic` instead of `cd backend && uv run alembic`, unlike every other backend target, so the documented Postgres preflight fails with "alembic: command not found" on a clean machine.

## Symptom
Fresh clone, `make migrate` → `alembic: command not found`.

## Root cause
Makefile:19 and :22; CONTRIBUTING.md:149 documents the same.

## Fix
To do. Suggested: `cd backend && uv run alembic upgrade head` / `uv run alembic revision --autogenerate -m "$(msg)"`; fix CONTRIBUTING.

## Regression test
`make -n migrate` prints a `uv run alembic` command.
