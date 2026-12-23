---
id: 087
title: "An in-app purchase cloned without prices reports success"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 062 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/app/services/asc/pricing.py, backend/app/services/pricing/sync.py, backend/app/api/v1/clone.py, backend/app/mcp/tools/clone.py, backend/tests/test_clone_iap_price_points.py, backend/tests/test_swap_waits_for_approval.py
release:
---

# BUG 087 - An in-app purchase cloned without prices reports success

> **TL;DR** — Cloning an in-app purchase whose prices were never synced here created it without any price and reported success. Prices now come from Apple, with planned changes and the base territory, so no sync is needed first. Purchases cloned before may lack prices: check them in App Store Connect.

## Symptom

Reproduced with a fake Apple. Clone an IAP that has prices at Apple and no local `IAPPrice` rows. Expected: the prices are copied, as for a subscription since bug 066. Actual: the step is `skipped` ("source has no priced territories") without an error, so the operation can be `done`. A screenshot that cannot be downloaded is skipped silently in the same way.

## Root cause

`IAPCloner` reads only the local cache and takes an empty one for "the source has no prices". `SubscriptionCloner` reads the prices from Apple since [bug 066](066-clone-copies-prices-from-a-partial-or-stale-local-cache.md).

## Fix

- `IAPCloner._copy_price_schedule` reads the source's schedule and base territory from Apple. It copies the prices of today, their end dates and planned changes, with price point ids of the new product. If either cannot be read, the step fails and nothing is sent.
- `list_iap_schedule_entries` (`services/asc/pricing.py`) is the schedule without amounts, which would cost a request per price.
- The step is skipped only if Apple has no prices, or only ended ones.
- A review screenshot that exists but cannot be downloaded fails the step. A lost connection there broke off the whole clone, for subscriptions too.
- A retry after Apple's approval does not repeat a failed price or screenshot step of an in-app purchase: Apple approves none without them, so they were added by hand. The step becomes `skipped` and says to compare the prices, because nothing checks them.
- Two different planned prices for one country and day fail the step, as in an apply (`_one_price_per_start`).

Not tried against Apple. That it accepts planned changes on a new product is documented, not confirmed.

## Regression test

- `backend/tests/test_clone_iap_price_points.py`: prices and base territory from Apple, planned and past prices, unreadable schedule or base, no prices, a screenshot that cannot be downloaded.
- `backend/tests/test_swap_waits_for_approval.py`: the retry after the approval.
