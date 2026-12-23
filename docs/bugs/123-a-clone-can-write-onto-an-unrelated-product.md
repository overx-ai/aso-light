---
id: 123
title: "A clone can write onto an unrelated product"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 104 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/app/api/v1/clone.py, backend/app/mcp/tools/swap.py, backend/tests/test_clone_existing_target.py
release:
---

# BUG 123 - A clone can write onto an unrelated product

> **TL;DR** — If the new product id you type already belongs to another product that Apple has not approved yet, the clone takes that product for its own and overwrites its texts, prices and screenshot. Check that the id is new before you clone.

## Symptom

From reading the code, not reproduced. A subscription `app.pro.max` is in preparation. Clone `app.pro` and enter `app.pro.max` by mistake. Expected: a refusal. Actual: the step says "already exists", and the copy steps write onto it. The same happens for in-app purchases and through MCP.

## Root cause

To resume an interrupted clone, the cloners look for the new id at Apple and continue on it. Only products past review are refused (`_refuse_past_review`). Whether an earlier clone made the product is not checked.

## Fix

Continue on an existing product only if a `CloneOperation` of the same source and new id exists. Otherwise refuse with "this product id is already in use". An operation row is written before Apple is called, so an interrupted first run counts, but the row of the current run must not.

## Regression test

In `test_clone_existing_target.py`, for both kinds: an existing product without an earlier operation is refused and nothing is written; with one, the clone continues.
