---
id: 036
title: "Parallel pytest runs in two worktrees share one SQLite file"
status: open
priority: p3
created: 2026-11-29
updated: 2026-11-29
files: backend/tests/conftest.py
---

# BUG 036 - Parallel test runs share one SQLite file

> **TL;DR** — conftest puts the test DB at `$TMPDIR/aso_light_pytest.db` and deletes it on start, so two worktrees
> running pytest at once break each other ("attempt to write a readonly database"). Workaround: a distinct `TMPDIR`.

## Symptom

2026-11-29: the bug-025 full suite gave 87 failures and 8 errors while the bug-028 worktree ran pytest; each file passed alone.

## Root cause

A fixed file name under the shared temp dir.

## Fix

To do. Suggested: name the file per run (pid or a `tmp_path_factory` directory).

## Regression test
