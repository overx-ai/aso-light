---
id: 124
title: "An opened clone shows the wrong name and RevenueCat choice"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 104 review
repo: aso-light
files: backend/app/schemas/clone.py, backend/app/api/v1/clone.py, frontend/src/types/index.ts, frontend/src/components/pricing/CloneVersionBumpModal.tsx
release:
---

# BUG 124 - An opened clone shows the wrong name and RevenueCat choice

> **TL;DR** — When you open an unfinished clone, the dialog shows an empty name field and a ticked "Update RevenueCat", not what you chose then. A retry still uses your original choices.

## Symptom

Clone with another name and without RevenueCat, then open the unfinished clone. Expected: the name and the unticked box. Actual: an empty name field, which suggests that the product id was used, and a ticked box.

## Root cause

`CloneOperationOut` returns neither `new_name` nor `swap_revenuecat`, although both are stored.

## Fix

Return both and show them for an opened operation, as the dialog does for the other options.

## Regression test

A serialized operation carries both values; the dialog shows them (browser check).
