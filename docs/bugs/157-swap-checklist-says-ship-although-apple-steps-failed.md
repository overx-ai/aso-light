---
id: 157
title: "Without RevenueCat, the swap checklist says to ship the new product although copying it failed"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 087 review
repo: aso-light
files: backend/app/mcp/tools/swap.py, backend/tests/test_swap_warning_texts.py
release:
---

# BUG 157 - Without RevenueCat, the swap checklist says to ship the new product although copying it failed

> **TL;DR** — For an app without RevenueCat, a swap by an AI agent tells it to put the new product into the app even if its prices or texts were not copied. Until fixed: check that the swap's status is `done` before you change the app.

## Symptom

From reading the code, not reproduced. Run `swap_iap` or `swap_subscription_product` for an app without a RevenueCat key and let the price step fail. Expected: the checklist says not to change the app yet. Actual: it says to replace the product id and ship a new version.

## Root cause

`_ios_checklist` in `mcp/tools/swap.py` learns about failed Apple steps only through `RC_SWAP_GATED_WARNING`, which needs RevenueCat. The last branch (PATH 3) does not look at the operation's status.

## Fix

If an Apple step failed, say first which one and that the app must not change until a retry is done. Then show the direct StoreKit steps as the later part.

## Regression test

`backend/tests/test_swap_warning_texts.py`: without RevenueCat and with a failed step, the checklist starts with "do not change iOS yet" and does not say to ship.
