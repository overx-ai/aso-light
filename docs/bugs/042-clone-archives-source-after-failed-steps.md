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

`SubscriptionCloner.clone` step 8 ran whenever `scope.auto_archive` was true. An earlier step could fail (availability, localizations, prices, intro offers, screenshot) and `create_subscription_availability(..., available_alpha3_codes=[])` was still posted for the source, taking the old product off sale while the new one was incomplete.

## Root cause

The archive step was gated only on the flag, never on the accumulated `errors` list.

## Fix

`backend/app/services/asc/clone.py`: with `auto_archive` on and `errors` non-empty, step 8 records `archive_source` as `skipped` with detail `earlier steps failed` (`ARCHIVE_SKIPPED_DETAIL`) and makes no Apple call; `archive_status` stays `skipped`, which `_swap_warnings` already reports as an incomplete archive. A retry that completes cleanly archives as before.

`IAPCloner` is unchanged: Apple has no IAP-archive API, so its step makes no call and always reports `skipped`. Defaults are unchanged (`auto_archive` REST/UI `True` vs MCP `False` is an owner decision).

## Regression test

`backend/tests/test_clone_archive_gating.py`: a clone whose availability step fails posts no empty-territory availability for the source and reports `archive_status == "skipped"`; a clean clone still archives.
