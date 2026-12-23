---
id: 170
title: "Without RevenueCat, the swap checklist says to ship a product that nobody can buy yet"
status: open
priority: p2
created: 2026-12-24
updated: 2026-12-24
source: bug 157 review
repo: aso-light
files: backend/app/mcp/tools/swap.py, backend/app/api/v1/clone.py, backend/app/services/asc/clone.py, backend/tests/test_swap_skips_revenuecat_after_asc_errors.py
release:
---

# BUG 170 - Without RevenueCat, the swap checklist says to ship a product that nobody can buy yet

> **TL;DR** — For an app without RevenueCat, the checklist after a swap says to ship the new product id, but not to submit the product to Apple first. Until fixed: submit it, wait for the approval and check its countries in App Store Connect before you ship.

## Symptom

From reading the code, not reproduced. PATH 3 (direct StoreKit) is shown

- before Apple has approved the new product, without a word about submitting it,
- when the new subscription lacks the monthly plan of the old one: only a warning above it says so,
- when the old subscription is sold in no country, for example because it is already archived: the `availability` step is `skipped`, the clone can end `done`, and the new product is on sale nowhere.

## Root cause

The approval is read only for the RevenueCat packages. `_ios_checklist` learns about failed steps, not about a missing plan or missing countries.

## Fix

- PATH 3 starts with: submit the new product in App Store Connect and ship the app only after the approval.
- With a missing monthly plan or without any country, say first what to complete.

## Regression test

Without RevenueCat: the checklist names the approval before the app change; a missing plan and a product without countries are named first.
