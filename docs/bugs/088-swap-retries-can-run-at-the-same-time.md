---
id: 088
title: "Two runs of the same clone or swap can overlap"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 062 review
repo: aso-light
files: backend/app/api/v1/clone.py, backend/app/mcp/tools/clone.py, backend/tests/test_clone_retry_overlap.py
release:
---

# BUG 088 - Two runs of the same clone or swap can overlap

> **TL;DR** — The same defect as [bug 058](058-clone-operation-stays-running-after-a-failure.md) and fixed there: a second run is refused while one onto the same product id is running. Nothing to do.

## Symptom

From reading the code, not reproduced. Press Retry in two tabs, or retry an operation whose row is `running`. Expected: the second call is refused with "already running". Actual: both run.

## Root cause

The retry route and the clone routes never look for a `running` operation for the same target.

## Fix

`running_clone` in `api/v1/clone.py`, with the age limit `CLONE_STALE_AFTER`.

## Regression test

`test_nothing_starts_beside_a_running_clone` in `backend/tests/test_clone_operation_failure_state.py`.
