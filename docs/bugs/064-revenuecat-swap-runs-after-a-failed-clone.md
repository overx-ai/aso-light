---
id: 064
title: "The RevenueCat swap re-points packages at a clone that failed at Apple"
status: open
priority: p1
created: 2026-12-02
updated: 2026-12-22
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

`finalize_swap` (`backend/app/api/v1/clone.py`), the one path of REST, MCP and both retries: with a non-empty `asc_errs` it makes no RevenueCat call and records one step `swap` / `skipped` (`RC_SWAP_SKIPPED_DETAIL`). The operation is `partial`, and `RC_SWAP_GATED_WARNING` joins the warnings and the error log.

A retry creates a new operation row and runs the clone again, so the skipped step is never read back as done; a clean retry runs the RevenueCat swap.

The MCP checklist (`backend/app/mcp/tools/swap.py`) told the operator to attach the new productId to the packages by hand after any RevenueCat problem. After a skipped swap it now says to retry instead.

A failed archive of the old product also counts as an ASC error, so it holds the RevenueCat swap back until a retry archives it.

## Regression test

`backend/tests/test_swap_skips_revenuecat_after_asc_errors.py`: a REST subscription clone and an MCP IAP swap whose clone reports a failed price make no RevenueCat call and report the step `skipped`; the MCP checklist does not advise attaching by hand; a retry that clones cleanly runs the swap.
