---
id: 056
title: "A clone that crashes mid-run leaves no CloneOperation row"
status: fixed
priority: p2
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: backend/app/api/v1/clone.py, backend/app/mcp/tools/swap.py, backend/tests/test_clone_operation_committed_first.py, frontend/src/types/index.ts
---

# BUG 056 - A clone that crashes mid-run leaves no CloneOperation row

> **TL;DR** — The clone route flushed the `CloneOperation` row but committed only when the request ended, so a
> process death during the multi-minute Apple sequence rolled it back. The new product existed at Apple with
> no local record and nothing to retry. The row is now committed as `running` before the first Apple call.

## Symptom

`api/v1/clone.py:482-483` flushed the operation, then ran the cloner inline. Kill the server mid-clone:
`clone_list_operations` showed nothing, while App Store Connect had a half-built product.

## Root cause

`clone_subscription` / `clone_iap` (`backend/app/api/v1/clone.py`) and `swap_subscription_product` / `swap_iap`
(`backend/app/mcp/tools/swap.py`) each did `session.add(op); await session.flush()` and then awaited
`cloner.clone(...)` in the same transaction. The only commit was the one `get_session` / `session_scope` issue
after the handler returns, so the row existed solely inside an open transaction for the whole Apple sequence.
Anything that ended the process (or cancelled the task — both skip the `except Exception` path) closed the
session and rolled the insert back.

## Fix

`start_clone_operation(op, session)` in `backend/app/api/v1/clone.py` sets `status = "running"`, adds the row
and **commits**. All four entry points call it as the first statement of the `try:` that wraps
`cloner.clone(...)` — after the ASC client is built, so a refusal that never reaches Apple (undecryptable
`.p8`, missing credential) still leaves no row, and immediately before the cloner's first Apple call.
`finalize_swap` is unchanged: its completion write moves the row to `done` / `partial` / `failed` in the
request's second transaction. `frontend/src/types/index.ts` gains `"running"` in `CloneOperationOut.status`.

A row left in `running` is a clone that died mid-run; `clone_retry_operation` re-runs it by target productId
(as a new operation row — the stale `running` row is not rewritten).

## Regression test

`backend/tests/test_clone_operation_committed_first.py`:

- `test_a_clone_killed_mid_run_leaves_a_running_operation` — a cloner fake that raises a `BaseException`
  mid-run leaves a `running` row visible from a second session, for REST subscription, REST IAP,
  `swap_subscription_product` and `swap_iap`. Before the fix all four failed with `assert [] == ['running']`.
- `test_a_clone_that_finishes_overwrites_the_running_status` — a completed clone ends `done` / `partial`.
- `test_a_clone_refused_before_any_apple_call_leaves_no_operation` — a credential failure before the cloner
  runs leaves no row.
