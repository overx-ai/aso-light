---
id: 036
title: "Parallel pytest runs in two worktrees share one SQLite file"
status: fixed
priority: p3
created: 2026-11-29
updated: 2026-12-01
files: backend/tests/conftest.py
---

# BUG 036 - Parallel test runs share one SQLite file

> **TL;DR** — conftest put the test DB at a fixed `$TMPDIR/aso_light_pytest.db` and deleted it on start, so two
> worktrees running pytest at once broke each other. Each run now gets its own `mkdtemp` directory, removed at exit;
> no `TMPDIR` workaround needed.

## Symptom

2026-11-29: the bug-025 full suite gave 87 failures and 8 errors while the bug-028 worktree ran pytest; each file passed alone.

## Root cause

A fixed file name under the shared temp dir.

## Fix

`backend/tests/conftest.py`: `tempfile.mkdtemp(prefix="aso_light_pytest_")` per process, `atexit` `shutil.rmtree`.

## Regression test

`backend/tests/test_conftest_db_isolation.py`: a child process importing `tests.conftest` gets a different
`DATABASE_URL`, and its directory is gone after it exits.
