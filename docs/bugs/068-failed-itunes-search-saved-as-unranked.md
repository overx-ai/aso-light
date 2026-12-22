---
id: 068
title: "A failed iTunes search is saved as 'not ranked' and scored as difficulty 0"
status: fixed
priority: p1
created: 2026-12-22
updated: 2026-12-23
source: audit
repo: aso-light
files: backend/app/services/keywords/itunes_search.py, backend/app/services/keywords/tracker.py, backend/app/services/visibility/poller.py, backend/app/services/keyword_intel/free.py, backend/app/services/keyword_intel/niche.py, backend/app/services/idea_digest.py, backend/app/api/v1/keywords.py, backend/app/mcp/tools/keywords.py
release:
---

# BUG 068 - A failed iTunes search is saved as 'not ranked' and scored as difficulty 0

> **TL;DR** — When an App Store search failed, the app treated it as an empty result: a false "not ranked", an empty visibility snapshot and a difficulty of 0. A failure now stores nothing, shows as unknown and is reported. Old false rows cannot be told apart and stay.

## Symptom

Make `/search` return 403 and refresh rankings. Expected: no row, failure reported. Actual: `KeywordRanking(rank=None)` is stored. `organic_difficulty([], [], "x")` returns `0`.

## Root cause

`_do_search` caught `httpx.HTTPError` and returned `[]`, the same value as a real empty answer, so no caller could tell them apart. `response.json()` was unguarded: a block page with status 200 escaped as a raw `JSONDecodeError`, and a JSON body without `results` read as empty. `_do_lookup` did the same, so App Clash and the competitor export showed an outage as apps that are not in the store.

## Fix

- `ITunesSearchError` for an HTTP failure, a timeout or an unusable body (not JSON, an `errorMessage`, no `results` list, or entries that are not objects), for `/search` and `/lookup`. Fixed text for users; status and term go to the log. REST answers 502, MCP `ToolError`.
- Rank refresh: a failed search writes no row. The result has `recorded` and `failed`; it is an error when every search failed.
- Visibility poll: no snapshot, `last_polled_at` unchanged.
- Competitor comparison: a failed keyword has `search_failed: true`, and the page shows "Unknown".
- Scoring: `difficulty` is `null`. The packer leaves the term out and names it in `warnings`. Brainstorm lists it last, never as `missing`, never sends it to the proposals, and counts it in `unscored`. If every search failed, the stored brainstorm stays.
- Niche scan and idea digest: skipped and counted as before; the digest still stops after 5 failures.
- App Clash and the competitor export are errors. A failed icon lookup is skipped, so it never breaks an app sync.
- No new retries: pacing, concurrency and the number of requests are unchanged.

**Stored data is not repaired.** Rank rows, snapshots and difficulties saved by past failures look the same as real ones. A false "not ranked" row stays in the history; the next refresh sets the current rank. Re-run a brainstorm to replace its old scores.

## Regression test

- `backend/tests/test_keyword_hardening.py`: 403, timeout, non-JSON and missing `results` on one of two keywords store one row and report one failure, and the empty 200 beside it stores `rank=None`; every search failed; search route and tool; comparison cells; null difficulty; packing; poll; App Clash; icons; the stop after 5.
- `test_listing_optimizer.py`: brainstorm and proposals with some and with all searches failed. `test_visibility_competitor_sites.py`: a failed lookup.
- `frontend/src/lib/resultToasts.test.ts`: the refresh message.
