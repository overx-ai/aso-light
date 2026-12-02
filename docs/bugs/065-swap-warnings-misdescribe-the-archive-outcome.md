---
id: 065
title: "Swap warnings say the old product is archived when it was left on sale"
status: open
priority: p3
created: 2026-12-02
updated: 2026-12-02
source: bug 042 review
repo: aso-light
files: backend/app/api/v1/clone.py, backend/app/mcp/tools/swap.py, backend/tests/test_swap_warning_texts.py
---

# BUG 065 - Swap warnings say the old product is archived when it was left on sale

> **TL;DR** — `TRANSITION_NOTE` always says "The old productId is archived", and `ARCHIVE_INCOMPLETE_WARNING` says "verify the old product is off sale" even on a clean run with `auto_archive=False` or after the archive was deliberately skipped. Make both texts depend on `archive_status` and on whether the archive was requested.

## Symptom

- `backend/app/mcp/tools/swap.py` `TRANSITION_NOTE`: fixed text, returned on every swap.
- `backend/app/api/v1/clone.py` `_swap_warnings`: `archive_status in {"failed", "skipped"}` → `ARCHIVE_INCOMPLETE_WARNING`, and `skipped` is also the value when the caller never asked for an archive.

## Root cause

`archive_status` has one `skipped` value for three outcomes: not requested, gated by earlier errors (bug 042), and Apple-cannot-archive (IAP). `_swap_warnings` received only that status, so for a subscription it treated every `skipped` as a failed archive and returned `ARCHIVE_INCOMPLETE_WARNING` — on a clean `auto_archive=False` run (where the text also landed in `error_log` of a `done` operation) and on a gated run, where the old product was left on sale on purpose and "verify it is off sale" points the operator the wrong way. `TRANSITION_NOTE` was a single constant that `_to_swap_response` attached without looking at the outcome at all.

## Fix

- `backend/app/api/v1/clone.py`: `_swap_warnings` takes a keyword-only `archive_requested`. `finalize_swap` derives it from the operation's stored scope, `CloneScope(**(op.scope_json or {})).auto_archive`, so a missing key falls back to the schema default (`True`), the same default the cloner applies. Subscription outcomes: not requested → no warning; requested + `skipped` → the new `ARCHIVE_GATED_WARNING` ("Old product left on sale — the archive was skipped because earlier steps failed. Fix them and retry the operation."); `failed` → `ARCHIVE_INCOMPLETE_WARNING`, unchanged; `done` → none. IAP behaviour is unchanged: the old IAP is live whatever was requested, so `IAP_STILL_LIVE_WARNING` stays unconditional.
- `backend/app/mcp/tools/swap.py`: `TRANSITION_NOTE` is split into a shared `TRANSITION_GUIDANCE` (the "accept BOTH old and new productIds" part, always returned) and two leads. `_to_swap_response` receives `archive_status` and returns `TRANSITION_NOTE_ARCHIVED` only on `done`, otherwise `TRANSITION_NOTE_STILL_ON_SALE` — which is also what every IAP swap now gets.

Response schemas, status computation and the RevenueCat step are untouched.

## Regression test

`backend/tests/test_swap_warning_texts.py`:

- `test_subscription_archive_warning_matches_the_outcome` — `_swap_warnings` over the four subscription outcomes (not requested, gated, failed, done).
- `test_transition_note_claims_archived_only_after_a_done_archive` — drives the MCP `_finalize_swap` with `archive_status` `skipped` and `done`; the note says "archived" only for `done` and carries the both-productIds guidance in both.

Before the fix the not-requested and gated cases and the transition-note test failed; failed and done already passed.
