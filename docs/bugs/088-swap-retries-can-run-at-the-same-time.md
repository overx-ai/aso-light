---
id: 088
title: "Two runs of the same clone or swap can overlap"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 062 review
repo: aso-light
files: backend/app/api/v1/clone.py, backend/app/mcp/tools/clone.py, backend/tests/test_clone_retry_overlap.py
release:
---

# BUG 088 - Two runs of the same clone or swap can overlap

> **TL;DR** — Nothing stops a second retry while the first is still running. No package can end up empty, but Apple writes can repeat on a product that is not approved yet, and the history shows confusing failed rows.

## Symptom

From reading the code, not reproduced. Press Retry in two tabs, or retry an operation whose row is `running`. Expected: the second call is refused with "already running". Actual: both run.

## Root cause

The retry route and the clone routes never look for a `running` operation for the same target.

## Fix

Refuse with 409 (`ToolError` in MCP) while a `running` row for the same app and target product id is younger than a named limit. The age limit is needed because a killed process leaves its row `running` for good; an older row counts as dead and may be retried.

## Regression test

`backend/tests/test_clone_retry_overlap.py`: a fresh `running` row refuses a retry and a new clone of the same target; an old one does not; another target is not affected.
