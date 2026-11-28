---
id: 022
title: "Clone retry always rewires RevenueCat, ignoring the original swap_revenuecat=False"
status: fixed
priority: p0
created: 2026-11-28
updated: 2026-11-29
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
`CloneOperation` now stores nullable `swap_revenuecat` and `new_name` (migration `f1a2c3d4e5b6_clone_operation_replay_flags`). All four creation sites persist them: REST `clone_subscription` / `clone_iap` (backend/app/api/v1/clone.py) and MCP `swap_subscription_product` / `swap_iap` (backend/app/mcp/tools/swap.py). `retry_clone_operation` replays `new_name` and `bool(op.swap_revenuecat)`, so a NULL on a pre-migration row means False: RevenueCat is never rewired unless the original call asked for it. The MCP `clone_retry_operation` calls `retry_clone_operation` directly, so it gets the same fix.

## Regression test
backend/tests/test_clone_retry_replays_flags.py: clones with `swap_revenuecat=False, new_name="Renamed"` through the REST route (fake cloner + fake RC swap), then retries. It asserts the RC swap is never called and the retry replays `new_name`. A second case NULLs both columns (a legacy row) and asserts no RC swap. Before the fix the first case failed because the retry called the RC swap.
