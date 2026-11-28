---
id: 022
title: "Clone retry always rewires RevenueCat, ignoring the original swap_revenuecat=False"
status: open
priority: p0
created: 2026-11-28
updated: 2026-11-28
source: audit
repo: aso-light
files: backend/app/api/v1/clone.py, backend/app/mcp/tools/clone.py, backend/app/models/clone_operation.py
release:
---

# BUG 022 - Clone retry always rewires RevenueCat, ignoring the original swap_revenuecat=False

> **TL;DR** — `retry_clone_operation` hardcodes `swap_revenuecat=True`, and its ungated MCP twin `clone_retry_operation` replays it, so retrying a `swap_iap(swap_revenuecat=False)` op rewires RevenueCat entitlements and packages anyway. Paying users can lose access; this undoes the 2026-08-27 audit fix that made the default False.

## Symptom
Run `swap_iap` with `swap_revenuecat=False`, let it fail midway, call `clone_retry_operation`: RevenueCat products are re-attached although the user opted out.

## Root cause
backend/app/api/v1/clone.py:689 passes `swap_revenuecat=True` regardless of the original op; CloneOperation does not store the flag (nor `new_name`).

## Fix
To do. Suggested: store `swap_revenuecat` and `new_name` on CloneOperation and replay the stored values on retry.

## Regression test
A retried op created with swap_revenuecat=False never calls the RevenueCat swap.
