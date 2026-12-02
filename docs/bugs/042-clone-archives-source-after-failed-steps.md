---
id: 042
title: "Subscription/IAP clone takes the source off sale even when earlier steps failed"
status: open
priority: p0
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: backend/app/services/asc/clone.py, backend/tests/test_clone_archive_gating.py
---

# BUG 042 - Subscription/IAP clone takes the source off sale even when earlier steps failed

> **TL;DR** — With `auto_archive` on, the cloner posts an empty-territory availability for the source without looking at `errors`, so a clone that failed to price territories still removes the old product from sale while the new one is unapproved. Skip the archive whenever an earlier step failed.

## Symptom

`SubscriptionCloner.clone` step 8 (`clone.py:641-663`) runs whenever `scope.auto_archive` is true. The price step can end `partial` (`:397-446`). Reproduce with a fake pricing service whose price creation fails for one territory: `create_subscription_availability(..., available_alpha3_codes=[])` is still called.

## Root cause

The archive step is gated only on the flag, never on the accumulated `errors` list. The IAP cloner has the same shape.

## Fix

In both cloners: when `errors` is non-empty, do not archive; record the step as `skipped` with detail `earlier steps failed` and return `archive_status="skipped"`. No default changes here (the REST/UI default of `auto_archive=True` versus MCP `False` is an owner decision).

## Regression test

`backend/tests/test_clone_archive_gating.py`: a clone with one failed price territory does not call the availability create and reports `archive_status == "skipped"`; a clean clone still archives.
