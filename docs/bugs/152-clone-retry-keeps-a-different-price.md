---
id: 152
title: "A clone retry keeps a different price on the new product and still reports success"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 066 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/tests/test_clone_price_source.py
release:
---

# BUG 152 - A clone retry keeps a different price on the new product and still reports success

> **TL;DR** — A retry of a subscription clone skips every country that already has a price on the new product, whatever the amount. It can end as done and take the old product off sale while prices differ. Until fixed: compare the prices of both products before you retry a clone made before 2026-12-23.

## Symptom

From reading the code, not reproduced. A clone made before [bug 066](066-clone-copies-prices-from-a-partial-or-stale-local-cache.md) copied an old price from the local copy and ended `partial` for another reason. Retry it with `auto_archive`. Expected: the different price is reported and the old product stays on sale. Actual: the country counts as copied, the step is `done`, and the old product goes off sale.

## Root cause

`SubscriptionCloner._copy_prices` asks only whether the target has a price in a country, not which one.

## Fix

Read the target's current prices with their amounts, and report each country where the amount differs as an error with both amounts. Do not overwrite: the new price can be intended. That leaves such a clone `partial`, so a price changed on purpose needs a way to finish the swap: say in the text to take the old product off sale in App Store Connect.

## Regression test

`backend/tests/test_clone_price_source.py`: a target with another amount in one country ends `partial`, names the country and both amounts, creates no price and leaves the source on sale.
