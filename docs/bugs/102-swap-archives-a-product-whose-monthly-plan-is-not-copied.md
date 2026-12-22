---
id: 102
title: "A swap can take a product off sale although its monthly plan was not copied"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 078 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/app/api/v1/clone.py, backend/app/mcp/tools/clone.py, backend/tests/test_clone_monthly_plan.py
release:
---

# BUG 102 - A swap can take a product off sale although its monthly plan was not copied

> **TL;DR** — If a yearly subscription also offers the monthly plan with a commitment, a clone does not copy that plan, and only its introductory offers are mentioned in a step detail. A swap still takes the old product off sale. Do not use "archive the old product" for such a subscription.

## Symptom

From reading the code, not reproduced. The source sells both plans. Swap it with auto-archive. Expected: the plan is copied, or the old product stays on sale with a clear warning. Actual: the swap ends as "done", the old product is off sale, and the new one has only the standard plan. MCP callers see nothing in `warnings` or `ios_checklist`.

## Root cause

Nothing in the backend handles `planType`: the clone copies the prices of one plan and never looks for a second one. The left-out offers are named only in `asc_steps[].detail`.

## Fix

- Read the source's plans first. Check a real response or Apple's current docs for how a plan is listed and created.
- When the source has the monthly plan, do not archive it on its own: skip that step with a reason, and let the user archive after creating the plan.
- Put the plan and its left-out offers into the warnings of the clone result, so the page alert and `ios_checklist` show them.
- Bug 080 covers the price sync that mixes the two plans; share the plan check.

## Regression test

`backend/tests/test_clone_monthly_plan.py`: a source with both plans stays on sale and the warning names the plan, by REST and MCP; a source with one plan is archived as today.
