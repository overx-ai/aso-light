---
id: 058
title: "A clone that raises leaves its operation row stuck in running, and a running row can be retried"
status: fixed
priority: p2
created: 2026-12-02
updated: 2026-12-23
source: bug 056 review
repo: aso-light
files: backend/app/api/v1/clone.py, backend/app/mcp/tools/swap.py, backend/app/mcp/tools/clone.py, frontend/src/lib/cloneOperation.ts, backend/tests/test_clone_operation_failure_state.py, backend/tests/test_clone_existing_target.py
---

# BUG 058 - A failed clone stays `running`, and a `running` clone can be retried

> **TL;DR** — A clone that broke off with an error stayed `running` for good, and nothing stopped a second clone beside a running one. It is now marked `failed` with the reason and can be retried, and a second run is refused. If the server itself died during a clone, wait 2 hours before you retry.

## Symptom

- The cloner raised an error outside a step, for example when Apple refused the key: the row kept `status="running"` without a reason. REST answered a bare 500.
- A retry, a new clone or an MCP swap onto the same product id started a second clone while the first one was running.

## Root cause

`start_clone_operation` committed the row as `running` and had no counterpart for a failure. Nothing looked for a running operation.

## Fix

`running_clone` in `api/v1/clone.py` surrounds everything from the first Apple call to the final status. Both clone routes, both MCP swap tools and the RevenueCat retry use it.

- An error or a cancelled request marks the row `failed` with a readable reason. The new product's id stays, so a retry goes on from there. REST and MCP answer with Apple's reason, or with a fixed text for an unexpected error.
- A run onto a product id is refused with 409 while another one onto it is `running` and its row changed in the last 2 hours (`CLONE_STALE_AFTER`). A killed process cannot mark its row, so the time is the only sign. The limit is that long because a clone does not touch its row while it copies prices and offers, about 2000 Apple requests in the largest case.
- The clone window offers a retry for a `failed` operation whose new product exists; before, only for `partial` ones. A retry that fails before it reaches the new product no longer hides the operation it should finish.

Known limit: two requests in the same instant can both pass the check.

## Regression test

`backend/tests/test_clone_operation_failure_state.py` and "finds a clone that broke off …" in `frontend/src/lib/cloneOperation.test.ts`.
