---
id: 156
title: "Retrying an in-app purchase clone replaces prices set by hand on the new product"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 087 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/tests/test_clone_iap_price_points.py
release:
---

# BUG 156 - Retrying an in-app purchase clone replaces prices set by hand on the new product

> **TL;DR** — If you change prices of a cloned in-app purchase and then retry the clone, the old product's prices replace yours without a notice. Until fixed: retry first, then change prices.

## Symptom

From reading the code, not reproduced. A clone ends `partial`, for example because of its screenshot. Set other prices on the new product in App Store Connect and retry before Apple approves it. Expected: your prices stay, or the retry says that they differ. Actual: they are replaced and the step is `done`.

## Root cause

`IAPCloner._copy_price_schedule` always writes the whole schedule. It does not read what the new product already has. For subscriptions the opposite happens, see [bug 152](152-clone-retry-keeps-a-different-price.md).

## Fix

Read the new product's schedule first. None: copy. The same prices: done without a write. Different ones: write nothing, fail the step and name the countries, as bug 152 plans for subscriptions.

## Regression test

`backend/tests/test_clone_iap_price_points.py`: a target with another price in one country is not written and the country is named; one with the same prices is done without a write.
