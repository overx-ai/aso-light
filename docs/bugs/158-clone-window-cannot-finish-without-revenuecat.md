---
id: 158
title: "The clone window cannot finish a swap after RevenueCat was given up"
status: open
priority: p3
created: 2026-12-23
updated: 2026-12-23
source: bug 089 review
repo: aso-light
files: frontend/src/components/pricing/CloneVersionBumpModal.tsx, backend/app/api/v1/clone.py, backend/tests/test_swap_waits_for_approval.py
release:
---

# BUG 158 - The clone window cannot finish a swap after RevenueCat was given up

> **TL;DR** — If you disconnect RevenueCat for good while a swap is unfinished, the clone window shows that swap as unfinished forever. Nothing else is affected. Until fixed: ignore it, or let an AI agent repeat the swap for the same new product id with `swap_revenuecat=false`.

## Symptom

From reading the code, not reproduced. Start a swap with RevenueCat, disconnect it, retry. Expected: a way to finish without RevenueCat. Actual: `partial` on every retry.

## Root cause

A retry repeats the first run's `swap_revenuecat`, and the window hides the "Update RevenueCat" checkbox when no key is linked. Since [bug 089](089-swap-retry-hides-a-missing-revenuecat-key.md) the missing key is reported instead of hidden.

## Fix

Let a retry leave RevenueCat out, and offer that in the window next to the retry when RevenueCat is not connected.

Do the same for a copy step that can never succeed, such as an introductory offer whose country Apple does not name ([bug 103](103-clone-sends-free-trial-without-its-country.md)): a retry repeats the same parts each time, and the tools for AI agents cannot leave a part out at all. Today the way out is a new clone onto the same product id with that part switched off, in the window or over REST.

## Regression test

`backend/tests/test_swap_waits_for_approval.py`: a retry that leaves RevenueCat out ends `done`.
