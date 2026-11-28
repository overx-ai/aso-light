---
id: 034
title: "make migrate fails without an activated venv"
status: fixed
priority: p2
created: 2026-11-28
updated: 2026-11-29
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
The Makefile `migrate` and `migration` targets now run `cd backend && uv run alembic ...`, like the other backend targets, so they work without an activated venv. The expansion documented in CONTRIBUTING.md was updated to match.

## Regression test
No pytest test, since this is a Makefile/doc change. The check is `make -n migrate migration msg=x`: before the fix it printed `cd backend && alembic upgrade head` and `cd backend && alembic revision ...`; it now prints `cd backend && uv run alembic upgrade head` and `cd backend && uv run alembic revision --autogenerate -m "x"`.
