---
id: 167
title: "A clone can ask for a RevenueCat swap you never saw"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 124 review
repo: aso-light
files: frontend/src/components/pricing/CloneVersionBumpModal.tsx, frontend/src/lib/cloneOperation.ts, frontend/src/lib/cloneOperation.test.ts
release:
---

# BUG 167 - A clone can ask for a RevenueCat swap you never saw

> **TL;DR** — The "Update RevenueCat" box in the clone dialog appears only after the preview has loaded, but it counts as ticked before that. A clone started without the preview therefore changes RevenueCat. Until fixed, wait for the preview, or reopen the dialog if it does not load.

## Symptom

From reading the code, not reproduced.

- The preview is still loading or failed. Type a product id and press "Run clone". The request says `swap_revenuecat: true`, although no such box was on the screen.
- RevenueCat is not connected. The clone stores `true`. If you connect RevenueCat later and retry, the swap runs.

## Root cause

`swapRevenuecat` starts as `true` and is always sent. The box is shown only when `preview.revenuecat_connected` is true.

## Fix

Send `true` only when the box is on the screen and ticked, otherwise `false`.

## Regression test

The choice sent is `false` without a preview and without a connection, and follows the box with one.
