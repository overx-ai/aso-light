---
id: 042
title: "Subscription/IAP clone takes the source off sale even when earlier steps failed"
status: fixed
priority: p0
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: backend/app/services/asc/clone.py, backend/tests/test_clone_archive_gating.py
---

# BUG 042 - Subscription/IAP clone takes the source off sale even when earlier steps failed

> **TL;DR** — With `auto_archive` on, the subscription cloner took the source off sale even after an earlier step had failed. It now skips the archive whenever `errors` is non-empty, and three silent incompletes (availability 409 on a target with no territories, unsynced price cache, undownloadable screenshot) count as failures. Nothing to do.

## Symptom

`SubscriptionCloner.clone` step 8 ran whenever `scope.auto_archive` was true. An earlier step could fail (availability, localizations, prices, intro offers, screenshot) and `create_subscription_availability(..., available_alpha3_codes=[])` was still posted for the source, taking the old product off sale while the new one was incomplete.

## Root cause

The archive step was gated only on the flag, never on the accumulated `errors` list. Three paths also left a step incomplete without recording an error at all.

## Fix

`backend/app/services/asc/clone.py`:

- With `auto_archive` on and `errors` non-empty, step 8 records `archive_source` as `skipped` with detail `earlier steps failed` (`ARCHIVE_SKIPPED_DETAIL`) and makes no Apple call. `archive_status` stays `skipped`, which `_swap_warnings` already reports. A retry that completes cleanly archives as before.
- Availability: a 409 on the target counts as "already exists" only if the target really holds territories (`_has_territories`); otherwise the step fails.
- Prices: an empty local price cache is checked against Apple (`_unsynced_prices_detail`). If Apple holds prices, or the check fails, the step fails with `PRICES_UNSYNCED_DETAIL` (sync and retry). A never-priced source clones as before. Since [bug 066](066-clone-copies-prices-from-a-partial-or-stale-local-cache.md) the prices come from Apple and no sync is needed.
- Screenshot: a source screenshot that cannot be downloaded is `failed` (`SCREENSHOT_NOT_COPIED_DETAIL`), not `skipped`.

`IAPCloner` is unchanged: Apple has no IAP-archive API, so its step makes no call and always reports `skipped`. Defaults are unchanged.

Left open then: a partly synced or stale price cache still clones as `done` (bug 066, fixed); the RevenueCat swap still runs after ASC errors (bug 064); warning texts (bug 065).

## Regression test

`backend/tests/test_clone_archive_gating.py`: a failed availability step, a 409 on a target without territories, and an undownloadable screenshot each leave the source on sale with `archive_status == "skipped"`; a clean clone still archives. The price step is covered by `test_clone_price_source.py`.
