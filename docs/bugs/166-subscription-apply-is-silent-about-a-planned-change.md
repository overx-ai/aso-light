---
id: 166
title: "A subscription price apply does not mention a planned change that will replace it"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-24
source: bug 121 review
repo: aso-light
files: backend/app/services/asc/pricing.py, backend/app/services/pricing/sync.py, backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/app/schemas/pricing.py, backend/tests/test_subscription_apply_unsynced.py
release:
---

# BUG 166 - A subscription price apply does not mention a planned change

> **TL;DR** — If a price change is already planned at Apple, a price you apply now should be replaced on that date, and the result did not say so. It now names the country and the date. Nothing to do.

## Symptom

From reading the code, not tried against the live API. Germany has a price now and another one planned for March. Apply a new price in January. Expected: the result names Germany and the date of the planned change. Actual: it only says that the price was applied.

## Root cause

The apply reads Apple's price list, but looks only at the price that counts for the check. In-app purchase applies already report planned changes in `notices`.

## Fix

- `ASCPricingService` remembers the upfront start dates of the price list it reads. `planned_change_notices` in `services/pricing/sync.py` names each country where a price was applied and another one starts after it, with the first such date. REST and MCP return it in `notices`, and the page shows it.
- No further request: every price sent needs that list anyway (bug 120).
- A change planned for the day the new price starts is not named: both would start on the same day. The monthly plan is not looked at.

Not known: whether Apple keeps the planned change when an earlier price is added. The text therefore says "should replace".

## Regression test

`backend/tests/test_subscription_apply_unsynced.py`, by REST and MCP: only the country with a later upfront price is named, with the first date; a first price is told about the one planned later; a skipped country is not named.
