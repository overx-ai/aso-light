---
id: 166
title: "A subscription price apply does not mention a planned change that will replace it"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 121 review
repo: aso-light
files: backend/app/services/pricing/sync.py, backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/tests/test_subscription_apply_unsynced.py
release:
---

# BUG 166 - A subscription price apply does not mention a planned change

> **TL;DR** — If a price change is already planned at Apple, a price you apply now should be replaced on that date, and the result does not say so. Check planned changes in App Store Connect before you apply subscription prices.

## Symptom

From reading the code, not tried against the live API. Germany has a price now and another one planned for March. Apply a new price in January. Expected: the result names Germany and the date of the planned change. Actual: it only says that the price was applied.

## Root cause

The apply reads Apple's price list, but looks only at the price that counts for the check. In-app purchase applies already report planned changes in `notices`.

## Fix

Name the countries with a later planned upfront price, and the first date, in `notices`, as in-app purchases do. The price list is already read once per apply (bug 120), so no further request is needed.

## Regression test

An apply to a country with a planned change returns a notice with the country and the date, by REST and MCP; without one there is no notice.
