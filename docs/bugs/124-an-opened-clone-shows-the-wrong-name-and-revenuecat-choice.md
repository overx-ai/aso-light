---
id: 124
title: "An opened clone shows the wrong name and RevenueCat choice"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 104 review
repo: aso-light
files: backend/app/schemas/clone.py, backend/app/api/v1/clone.py, frontend/src/types/index.ts, frontend/src/components/pricing/CloneVersionBumpModal.tsx, backend/tests/test_clone_retry_replays_flags.py
release:
---

# BUG 124 - An opened clone shows the wrong name and RevenueCat choice

> **TL;DR** — When you opened an unfinished clone, the dialog showed an empty name field and a ticked "Update RevenueCat", not what you had chosen. It now shows your original choices, the ones a retry uses. Nothing to do.

## Symptom

Clone with another name and without RevenueCat, then open the unfinished clone. Expected: the name and the unticked box. Actual: an empty name field, which suggests that the product id was used, and a ticked box.

## Root cause

`CloneOperationOut` returns neither `new_name` nor `swap_revenuecat`, although both are stored.

## Fix

`CloneOperationOut` returns `new_name` and `swap_revenuecat`, and the dialog shows them for an opened operation. Clones from before these choices were stored show an empty name and an unticked box, because a retry of those does not touch RevenueCat.

## Regression test

`backend/tests/test_clone_retry_replays_flags.py`: a serialized operation carries both values, also for old rows. The dialog was checked in a browser with a faked API.
