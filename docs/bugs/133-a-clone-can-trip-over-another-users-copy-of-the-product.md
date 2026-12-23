---
id: 133
title: "A clone can trip over another user's copy of the product"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 123 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/tests/test_clone_existing_target.py
release:
---

# BUG 133 - A clone can trip over another user's copy of the product

> **TL;DR** — If two users have the same app here, a clone can stop with an error in the middle, or leave the new product out of your own list. Syncing the app brings it back.

## Symptom

From reading the code, not reproduced. Users A and B have the same Apple app. A clones a product, B syncs and gets it too, then A continues the clone. Expected: the row of A is used. Actual: with two rows a `MultipleResultsFound` error; with only the row of B, A gets none.

## Root cause

The cloners look for the new product by Apple's id alone (`asc_subscription_id`, `asc_iap_id`). Neither column is unique, because each user has rows of their own.

## Fix

Look within the group of the source, or within the app for in-app purchases.

## Regression test

With a second user's row for the same Apple id, the clone finishes and its own app gets a row.
