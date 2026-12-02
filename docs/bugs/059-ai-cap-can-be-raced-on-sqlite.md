---
id: 059
title: "The per-app AI call cap can be raced on SQLite"
status: open
priority: p3
created: 2026-12-02
updated: 2026-12-02
source: bug 002 review
repo: aso-light
files: backend/app/services/metadata/translate.py, backend/tests/test_ai_cap_concurrency.py
---

# BUG 059 - The per-app AI call cap can be raced on SQLite

> **TL;DR** — `_record_billed_call` counts, then inserts; on PostgreSQL an advisory lock serializes the pair, on SQLite nothing does until the INSERT. Three concurrent calls at 499 all passed in a probe (final count 502). Dev-only today: production is PostgreSQL. Nothing to do unless a SQLite deployment ships.

## Symptom

With a 20 ms pause forced between count and insert, three concurrent `reserve_draft_call`s at 499 all succeed. Without the pause the window is narrow (3–6 concurrent calls held at 500 in a few runs).

## Root cause

SQLite takes its write lock at the first write, not at the count; `_acquire_app_cap_lock` is a no-op off PostgreSQL.

## Fix

`BEGIN IMMEDIATE` for the reservation on SQLite, or insert-then-count with rollback. Either changes transaction behaviour for every `translate_with_cache` caller — `keyword_variants` catches the quota error and keeps using the session — so check those callers first.

## Regression test

`backend/tests/test_ai_cap_concurrency.py`: N concurrent reservations at cap−1 → exactly one succeeds.
