---
id: 100
title: "Cloning an in-app purchase drops its scheduled price changes"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 071 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/tests/test_clone_iap_price_points.py
release:
---

# BUG 100 - Cloning an in-app purchase drops its scheduled price changes

> **TL;DR** — A clone or swap of an in-app purchase copied only today's prices and lost planned changes. Fixed together with [bug 087](087-iap-clone-without-prices-reports-success.md): planned changes and end dates are copied. Check the prices of purchases you cloned before.

## Symptom

From reading the code, not reproduced. The source has Germany at A now and at B from next month. Clone it. Expected: the same schedule on the new product, or a message. Actual: Germany stays at A, and the step reports "done, N territories".

## Root cause

The `price_schedule` step in `clone.py` builds its entries from the local `IAPPrice` rows. Those hold only the price in effect today, without dates.

## Fix

See [bug 087](087-iap-clone-without-prices-reports-success.md): the clone reads the schedule from Apple, keeps its dates and counts the planned changes in the step detail. It does not read the result back as an apply does; that is backlog item B-087.

## Regression test

`backend/tests/test_clone_iap_price_points.py`: `test_planned_changes_are_copied_and_past_prices_are_not`.
