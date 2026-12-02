---
id: 058
title: "A clone that raises leaves its operation row stuck in running, and a running row can be retried"
status: open
priority: p2
created: 2026-12-02
updated: 2026-12-02
source: bug 056 review
repo: aso-light
files: backend/app/api/v1/clone.py, backend/app/mcp/tools/swap.py, backend/app/mcp/tools/clone.py, backend/tests/test_clone_operation_failure_state.py
---

# BUG 058 - A failed clone stays `running`, and a `running` clone can be retried

> **TL;DR** — Since bug 056 the operation row is committed as `running` before the clone starts. A clone that raises (an Apple error outside a step's own `try`) never updates it, so it looks identical to a live clone, and `clone_retry_operation` accepts any status — retrying a live one starts a second concurrent clone on the same productId.

## Symptom

- `cloner.clone(...)` raises `ASCAPIError` / `ASCNetworkError` (e.g. `list_subscriptions` at `services/asc/clone.py:228`): the row keeps `status="running"`, no `completed_at`, no error log.
- `retry_clone_operation` (`api/v1/clone.py:658`) and MCP `clone_retry_operation` have no status filter.

## Root cause

`start_clone_operation` has no failure counterpart at the four call sites, and retry never looked at status because no row existed mid-run before bug 056.

## Fix

Decision needed first: (a) mark the row `failed` in an `except` at the call sites (one shared helper, second commit), and (b) refuse retry of a `running` row younger than a timeout (constant), allowing it once stale. Go lane.

## Regression test

`backend/tests/test_clone_operation_failure_state.py`: a clone that raises → row `failed`; retry of a fresh `running` row → 409; retry of a stale one runs.
