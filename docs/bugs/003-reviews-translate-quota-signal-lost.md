---
id: 003
title: "Reviews module: translate swallows the quota signal into a generic 502"
status: fixed
severity: critical
priority: p0
created: 2026-08-26
updated: 2026-12-02
source: audit
repo: aso-light
files: backend/app/api/v1/reviews.py, backend/app/mcp/tools/reviews.py
---

# BUG 003 - Reviews module: translate swallows the quota signal into a generic 502

> **TL;DR** — The reviews translate handler wrapped everything in a blanket `except
> Exception` to 502, so hitting the AI cap reported "service unavailable". Fixed: the quota
> error is caught first — REST 429, MCP `ToolError`, both with the cap message. Nothing to do.

## Symptom

Unlike `app/api/v1/metadata.py:652-661` (which maps `TranslationQuotaExceededError → 429` and
`TranslatorUnavailableError → 502`), the reviews translate handler
(`app/api/v1/reviews.py:307-316`, MCP mirror `app/mcp/tools/reviews.py:294-310`) wraps the call in a
blanket `except Exception → 502 "AI translation service unavailable."`.

**Repro (expected → actual):** Hit the per-app AI-call cap, then call
`POST /apps/{id}/reviews/{review_id}/translate`. Expected: 429 with a clear "cap exceeded" message,
matching the metadata translation path. Actual: 502 "AI translation service unavailable" — the user is
told the service is down when it's actually rate-limiting them, and the cap message is lost.

Full analysis: `docs/014-reviews-module-security-findings.md` (finding C3).

## Root cause

`translate_with_cache` (`app/services/metadata/translate.py`) raises `TranslationQuotaExceededError` from
its cap pre-check, before any provider is called. Both reviews callers —
`app/api/v1/reviews.py::translate_review` and `app/mcp/tools/reviews.py::translate_review`
(`reviews_translate`) — wrapped that call in a single `except Exception` written for provider failures,
so the quota error took the same branch: logged as "Anthropic translate failed" and answered with
502 / `ToolError` "AI translation service unavailable". The cap message never left the log. The metadata
path catches the quota error by type first; the reviews path never got that clause.

## Fix

Both handlers catch `TranslationQuotaExceededError` ahead of the broad fallback, mapped the same way as
the draft path (bug 002) and the metadata path:

- `app/api/v1/reviews.py`: HTTP 429, `detail` = the quota message
  ("App N has used 500 AI calls in the last 30 days (cap: 500)").
- `app/mcp/tools/reviews.py`: `ToolError` carrying the same message.

The broad fallback is unchanged and still required: it answers anything else `translate_with_cache`
raises (e.g. a DB error) with the fixed text. It also still answers
`TranslatorUnavailableError` with 502 / "AI translation service unavailable", so no separate clause was
added for it — its body would have been a copy of the fallback's. That mapping is pinned by a test.

## Regression test

`backend/tests/test_reviews_translate_quota.py`:

- `test_rest_translate_at_cap_is_429_with_the_cap_message` — 500 usage rows in the window, then a
  translate. Before the fix it failed with `assert 502 == 429`.
- `test_mcp_translate_at_cap_is_tool_error_with_the_cap_message` — same through `reviews_translate`.
  Before the fix it failed with `assert 'cap: 500' in 'AI translation service unavailable'`.
- `test_rest_translate_provider_failure_is_502_with_a_fixed_detail` and the MCP twin, each run with a
  `TranslatorUnavailableError` and with an unexpected `RuntimeError` — guards, green before and after:
  a provider failure is still 502 / `ToolError` with the fixed text and no exception text.
