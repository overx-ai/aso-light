---
id: 087
title: "An in-app purchase cloned without prices reports success"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 062 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/tests/test_clone_price_source.py
release:
---

# BUG 087 - An in-app purchase cloned without prices reports success

> **TL;DR** — Cloning an in-app purchase whose prices were never synced here creates it without any price and reports the clone as done. Until fixed: sync the prices of an in-app purchase before you clone it.

## Symptom

From reading the code, not reproduced. Clone an IAP that has prices at Apple and no local `IAPPrice` rows. Expected: the prices are copied, as for a subscription since bug 066. Actual: the step is `skipped` ("source has no priced territories") without an error, so the operation can be `done`. A screenshot that cannot be downloaded is skipped silently in the same way.

## Root cause

`IAPCloner` reads only the local cache and takes an empty one for "the source has no prices". `SubscriptionCloner` reads the prices from Apple since [bug 066](066-clone-copies-prices-from-a-partial-or-stale-local-cache.md).

## Fix

Read the schedule from Apple, as `SubscriptionCloner._copy_prices` does, and skip only if Apple has no prices either. A stale or partial cache is then no problem. Also take the base territory from Apple (`get_iap_base_territory`): the clone uses the US if priced, so the prices of an IAP with another base can differ in every territory without its own price. Make a screenshot that exists but cannot be downloaded a failed step, as for subscriptions. Then remove the two IAP texts from `REPAIRABLE_SKIP_DETAILS`.

## Regression test

`backend/tests/test_clone_price_source.py`: an empty cache and prices at Apple copies them, an unreadable schedule fails the step; an IAP without prices at Apple is still skipped.
