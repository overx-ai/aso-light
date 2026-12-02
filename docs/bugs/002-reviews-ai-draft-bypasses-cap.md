---
id: 002
title: "Reviews module: AI draft path bypasses the 500-call/month cap"
status: fixed
severity: critical
priority: p0
created: 2026-08-26
updated: 2026-12-02
source: audit
repo: aso-light
files: backend/app/api/v1/reviews.py, backend/app/mcp/tools/reviews.py, backend/app/services/reviews/draft.py, backend/app/services/metadata/translate.py
---

# BUG 002 - Reviews module: AI draft path bypasses the 500-call/month cap

> **TL;DR** — `draft_review_reply` (REST and MCP) called the drafter directly, so the
> documented 500-call/30-day per-app AI cap was never checked or counted and every draft was an
> uncapped Anthropic call. Both entry points now reserve the call through the cap machinery of
> `translate_with_cache` before drafting: at the cap the draft is refused (429 / `ToolError`) and
> the provider is not called; below it the draft is counted.

## Symptom

`draft_review_reply` (`app/api/v1/reviews.py:234-242`, MCP mirror `app/mcp/tools/reviews.py:236-244`)
calls `draft_reply(...)` directly instead of going through `translate_with_cache`. CLAUDE.md documents a
per-app 500-call/30-day soft cap for AI calls (`MetadataTranslationCache`), but the draft path has **no
cap check, no counter, nothing recorded** — every draft is an uncapped, uncached Anthropic call.

**Repro (expected → actual):** Call `POST /apps/{id}/reviews/{review_id}/draft` (or the MCP equivalent)
more than 500 times in a rolling 30-day window for one app. Expected: 429 once the cap is hit, matching
the metadata translation path. Actual: unlimited calls succeed — spend-DoS risk and a contract violation
of the documented cap.

Full analysis: `docs/014-reviews-module-security-findings.md` (finding C2).

## Root cause

`draft_reply()` (`app/services/reviews/draft.py`) builds its own Anthropic client, and both callers —
`app/api/v1/reviews.py::draft_review_reply` and `app/mcp/tools/reviews.py::draft_review_reply` — invoked
it directly. The cap lived only inside `translate_with_cache` (`app/services/metadata/translate.py`): it
counts the app's `metadata_translation_cache` rows of the last 30 days and inserts one row per billed
translation. The draft path never went near that function, so it neither read the count nor added to it.

## Fix

- `app/services/metadata/translate.py`: the critical section of `translate_with_cache` (advisory lock →
  re-check the cap → insert → commit) is extracted as `_record_billed_call`, and
  `enforce_and_record_ai_call(session, app_id, *, kind, model)` records an AI call that has no cacheable
  output as a usage row in the same table (`field_kind=kind`, a random `source_hash`, empty text). No
  migration: the cap is a row count, and a usage row can never be served as a translation because the
  cache lookup matches `field_kind` and a SHA-256 `source_hash`. The default cap is now the constant
  `MONTHLY_AI_CALL_CAP`, and the quota message says "AI calls" instead of "translations".
- `app/services/reviews/draft.py`: `reserve_draft_call(session, app_id)` records a draft as
  `field_kind="review_draft"`.
- `app/api/v1/reviews.py` and `app/mcp/tools/reviews.py` call `reserve_draft_call` after the review is
  fetched and has a body, before `draft_reply(...)`, and map `TranslationQuotaExceededError` to HTTP 429 /
  `ToolError`. The mapping is local to the draft path; the translate path's mapping is still bug 003.

Consequences worth knowing:

- Drafts and metadata translations share one 500-call budget per app.
- A draft is counted when it is reserved, so a draft the provider then fails still uses one call. The
  reservation is atomic, which a check-then-record-after would not be under concurrent drafts.

## Regression test

`backend/tests/test_reviews_draft_cap.py`:

- `test_rest_draft_at_cap_is_429_and_never_calls_the_drafter` and
  `test_mcp_draft_at_cap_is_tool_error_and_never_calls_the_drafter` — 500 usage rows in the window, then a
  draft. Before the fix both failed with `DID NOT RAISE`.
- `test_rest_draft_below_cap_is_counted_and_the_next_one_is_refused` and the MCP twin — 499 rows, one
  draft succeeds and the count becomes 500, the next draft is refused and the drafter ran once. Before the
  fix both failed with `assert 499 == 500`.
