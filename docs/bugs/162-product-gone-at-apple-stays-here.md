---
id: 162
title: "A product that is gone at Apple cannot be removed here"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 109 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/tests/test_iap_lifecycle.py
release:
---

# BUG 162 - A product that is gone at Apple cannot be removed here

> **TL;DR** — A subscription or in-app purchase deleted in App Store Connect stays in ASO-Light: a sync does not remove it, and deleting it here ends in Apple's "not found". Until fixed: ignore the leftover.

## Symptom

From reading the code, not reproduced. Delete a draft product in App Store Connect, then sync. It is still listed. Delete it here: Apple answers 404, the page shows an error, the product stays. The same happens when Apple's delete worked but the local one failed.

## Root cause

The four delete paths pass every error of Apple on, also a 404. A sync adds and updates products and never removes one.

## Fix

- After a 404 from the delete, read the parent list (the app's in-app purchases, the group's subscriptions). If that answers and does not hold the product, delete it here. A 404 alone is not enough: a wrong key or app also gives one.
- Do not let a sync remove products: one incomplete answer would delete prices and versions.

## Regression test

A 404 with a list that lacks the product removes it here; a 404 with a list that holds it, or that cannot be read, removes nothing.
