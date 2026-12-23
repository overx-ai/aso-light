---
id: 102
title: "A swap can take a product off sale although its monthly plan was not copied"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 078 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/app/services/asc/pricing.py, backend/app/api/v1/clone.py, backend/app/mcp/tools/swap.py, frontend/src/lib/cloneOperation.ts, frontend/src/components/pricing/CloneVersionBumpModal.tsx, backend/tests/test_clone_monthly_plan.py
release:
---

# BUG 102 - A swap can take a product off sale although its monthly plan was not copied

> **TL;DR** — A yearly subscription can also sell a monthly plan with a 12-month commitment, and a clone does not copy that plan. A swap now says so and leaves the old product on sale. Create the plan on the new product in App Store Connect, then retry the operation to take the old one off sale.

## Symptom

Reproduced with a fake Apple. The source sells both plans. Swap it with auto-archive. Expected: the plan is copied, or the old product stays on sale with a clear warning. Actual: the swap ends as "done", the old product is off sale, and the new one has only the standard plan. MCP callers see nothing in `warnings` or `ios_checklist`.

## Root cause

Nothing in the backend handles `planType`: the clone copies the prices of one plan and never looks for a second one. The left-out offers are named only in `asc_steps[].detail`.

## Fix

- The clone asks Apple for a price of the monthly plan (`filter[planType]=MONTHLY`, documented, not tried against the real Apple). If the source has one and the new product does not, the result gets a skipped `monthly_plan` step and a warning, in the clone dialog and in the MCP `ios_checklist`.
- The old product is then not archived. The operation is `partial`, and a retry runs only the archive, which goes through once the new product has the plan.
- The clone dialog offers "Retry taking the old product off sale" for such an operation. Without it the warning asked for a retry that only MCP could start.
- If the plan cannot be read, the old product stays on sale as well.
- The plan itself is still not copied. [Bug 080](080-price-sync-ignores-plan-type.md) covers the price sync that mixes the plans.

**Limits.** One price of the monthly plan on the new product counted as "has the plan", also when it covered only some countries; fixed in [bug 119](119-archive-checks-the-monthly-plan-by-price-only.md). RevenueCat packages still move to the new product after its approval, with or without the plan. Create the plan before that.

## Regression test

`backend/tests/test_clone_monthly_plan.py`: a source with both plans stays on sale and is warned about by REST and MCP; it is archived once the new product has the plan; an unreadable answer archives nothing; a retry runs the archive alone. `test_clone_archive_gating.py`: a source with one plan is archived as before.
