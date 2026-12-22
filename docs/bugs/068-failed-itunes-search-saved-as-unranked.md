---
id: 068
title: "A failed iTunes search is saved as 'not ranked' and scored as difficulty 0"
status: open
priority: p1
created: 2026-12-22
updated: 2026-12-22
source: audit
repo: aso-light
files: backend/app/services/keywords/itunes_search.py, backend/app/services/keywords/tracker.py, backend/app/services/visibility/poller.py, backend/app/services/keyword_intel/free.py, backend/app/services/keyword_intel/niche.py, backend/app/services/idea_digest.py, backend/app/api/v1/keywords.py, backend/app/mcp/tools/keywords.py
release:
---

# BUG 068 - A failed iTunes search is saved as 'not ranked' and scored as difficulty 0

> **TL;DR** — `search_apps` returns `[]` when Apple answers 403/5xx, so an outage looks like an empty result. Rank history records a false drop, visibility stores an empty snapshot, and difficulty becomes 0, which makes the term look like the easiest target.

## Symptom

Make `/search` return 403 and refresh rankings. Expected: no row, failure reported. Actual: `KeywordRanking(rank=None)` is stored. `organic_difficulty([], [], "x")` returns `0`.

## Root cause

`_do_search` catches `httpx.HTTPError` and returns `[]`. `response.json()` is unguarded, so a malformed body escapes as a raw `JSONDecodeError`.

## Fix

- Raise a dedicated `ITunesSearchError` for HTTP failures and non-JSON bodies. Never a bare `ValueError`.
- Tracker: skip the failed job, keep the rest, return `failed` beside `recorded`.
- Poller: write no snapshot on failure.
- Scoring: a failed term has `difficulty = null` and is left out of packing and ranking.
- Niche scan and idea digest: catch the error where they test for `[]` today. Keep the 5-failures stop.
- REST maps it to 502 with a fixed detail; MCP to `ToolError`.
- A real 200 with zero results stays `rank=None`.

## Regression test

`test_keyword_hardening.py`: 403 on one of two keywords stores one row and reports one failure; an empty 200 still stores `rank=None`; a failed search never yields difficulty 0.
