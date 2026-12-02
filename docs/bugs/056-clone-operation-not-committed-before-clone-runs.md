---
id: 056
title: "A clone that crashes mid-run leaves no CloneOperation row"
status: open
priority: p2
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: backend/app/api/v1/clone.py, backend/app/mcp/tools/swap.py, backend/tests/test_clone_operation_committed_first.py
---

# BUG 056 - A clone that crashes mid-run leaves no CloneOperation row

> **TL;DR** — The clone route flushes the `CloneOperation` row but commits only when the request ends, so a
> process death during the multi-minute Apple sequence rolls it back. The new product exists at Apple with
> no local record and nothing to retry. Commit the `running` row before the first Apple call.

## Symptom

`api/v1/clone.py:482-483` flushes the operation, then runs the cloner inline. Kill the server mid-clone:
`clone_list_operations` shows nothing, while App Store Connect has a half-built product.

## Root cause

The row shares the request transaction, which commits after the whole clone.

## Fix

Commit the operation in state `running` before calling the cloner (REST and the MCP swap tools); the
existing completion write updates it. `clone_retry_operation` already handles a non-completed row.

## Regression test

`backend/tests/test_clone_operation_committed_first.py`: a cloner fake that raises `BaseException` mid-run
leaves a `running` row visible from a second session.
