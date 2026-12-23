---
id: 157
title: "Without RevenueCat, the swap checklist says to ship the new product although copying it failed"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-24
source: bug 087 review
repo: aso-light
files: backend/app/mcp/tools/swap.py, backend/tests/test_swap_skips_revenuecat_after_asc_errors.py
release:
---

# BUG 157 - Without RevenueCat, the swap checklist says to ship the new product although copying it failed

> **TL;DR** — For an app without RevenueCat, a swap by an AI agent said to put the new product into the app even if its prices or texts were not copied. The checklist now says not to change the app yet and names the failed steps. Nothing to do.

## Symptom

Reproduced in the test. Run `swap_iap` or `swap_subscription_product` for an app without a RevenueCat key and let the price step fail. Expected: the checklist says not to change the app yet. Actual: it says to replace the product id and ship a new version.

## Root cause

`_ios_checklist` in `mcp/tools/swap.py` learns about failed Apple steps only through `RC_SWAP_GATED_WARNING`, which needs RevenueCat. The last branch (PATH 3) does not look at the operation's status.

## Fix

- `_ios_checklist` gets the errors of the App Store Connect steps. If there are any, it says first "Do not change iOS yet", names the failed steps and asks for a retry, whether RevenueCat is connected or not. The warnings follow. The guidance for later is a link to doc 006; the general items (test a purchase in the sandbox) are left out.
- The advice follows `error_log`, because a retry does not help everywhere: subscription prices that are intended need a clone without prices, and a product that Apple has approved is refused. A further retry uses the operation that the last one returned.
- This replaces the branch that recognised the failure by its RevenueCat warning. It also corrects the advice for a connected RevenueCat whose swap was not asked for: it said to attach the unfinished product to entitlements. It now says that a retry does not update RevenueCat either.

## Regression test

`backend/tests/test_swap_skips_revenuecat_after_asc_errors.py`: with a failed step, with and without RevenueCat, the checklist starts with "Do not change iOS yet", names the steps once and does not say to ship or to test a purchase; a complete clone without RevenueCat still does.
