---
id: 064
title: "The RevenueCat swap re-points packages at a clone that failed at Apple"
status: open
priority: p1
created: 2026-12-02
updated: 2026-12-02
source: bug 042 review
repo: aso-light
files: backend/app/api/v1/clone.py, backend/tests/test_swap_skips_revenuecat_after_asc_errors.py
---

# BUG 064 - The RevenueCat swap re-points packages at a clone that failed at Apple

> **TL;DR** — `finalize_swap` runs the RevenueCat swap whenever a target exists, even when the clone recorded ASC errors and the archive was skipped. Offering packages then point at an incomplete product (no prices or no territories), so offerings-driven apps stop selling the old one and cannot sell the new one. Skip the RevenueCat swap when `asc_errs` is non-empty.

## Symptom

`backend/app/api/v1/clone.py` `finalize_swap`: `if swap_revenuecat and op.target_asc_id and rc_cred is not None:` — `asc_errs` is not consulted. A clone with a failed price step still detaches the old product from every package that carried it.

## Root cause

The RevenueCat step is gated on "a target exists", not on "the target is complete". Bug 042 gated the Apple archive on `errors`; this is the same hole one layer up.

## Fix

When `asc_errs` is non-empty, do not call `swap.swap`; record one RevenueCat step `swap` / `skipped` with a fixed detail (`ASC clone incomplete — retry the operation`). A retry that clones cleanly then runs it. Both REST and MCP go through `finalize_swap`, so one change covers them.

## Regression test

`backend/tests/test_swap_skips_revenuecat_after_asc_errors.py`: `finalize_swap` with `asc_errs=["prices: …"]` and a RevenueCat credential makes no RevenueCat call and reports the step `skipped`; with no ASC errors it runs.
