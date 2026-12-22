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

From reading the code, not reproduced. Clone an IAP that has prices at Apple and no local `IAPPrice` rows. Expected: the price step fails with "sync its prices and retry", as for a subscription since bug 042. Actual: the step is `skipped` ("source has no priced territories") without an error, so the operation can be `done`. A screenshot that cannot be downloaded is skipped silently in the same way.

## Root cause

`IAPCloner` reads only the local cache and takes an empty one for "the source has no prices". `SubscriptionCloner` asks Apple first (`_unsynced_prices_detail`).

## Fix

With an empty cache, ask Apple. If it holds prices, fail the step with the detail the subscription clone uses; if not, the skip is right. Make a screenshot that exists but cannot be downloaded a failed step, as for subscriptions. Then remove the two IAP texts from `REPAIRABLE_SKIP_DETAILS`. Do it together with bug 066 if that makes Apple the source of the prices.

## Regression test

`backend/tests/test_clone_price_source.py`: empty cache and prices at Apple fails the step and leaves the operation `partial`; an IAP without prices at Apple is still skipped.
