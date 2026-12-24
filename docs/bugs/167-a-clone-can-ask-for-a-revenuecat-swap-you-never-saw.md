---
id: 167
title: "A clone can ask for a RevenueCat swap you never saw"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-24
source: bug 124 review
repo: aso-light
files: frontend/src/components/pricing/CloneVersionBumpModal.tsx, frontend/src/lib/cloneOperation.ts, frontend/src/lib/hooks.ts, frontend/src/lib/cloneOperation.test.ts
release:
---

# BUG 167 - A clone can ask for a RevenueCat swap you never saw

> **TL;DR** — The "Update RevenueCat" box in the clone dialog appears only after the preview has loaded, but it counted as ticked before that. A clone now changes RevenueCat only if the box was on the screen and ticked. Nothing to do.

## Symptom

From reading the code, not reproduced.

- The preview is still loading or failed. Type a product id and press "Run clone". The request says `swap_revenuecat: true`, although no such box was on the screen.
- RevenueCat is not connected. The clone stores `true`. If you connect RevenueCat later and retry, the swap runs.

## Root cause

`swapRevenuecat` starts as `true` and is always sent. The box is shown only when `preview.revenuecat_connected` is true.

## Fix

- `swapsRevenuecat` sends `true` only when the preview shows a RevenueCat connection and the box is ticked, otherwise `false`.
- "Run clone" waits until the preview has loaded or failed, also when it is loaded again, so that a quick click does not leave RevenueCat out.
- Connecting or disconnecting RevenueCat discards the cached preview, which would show the old connection.
- If the preview fails, the dialog says why, offers "Try again" and says that neither the clone nor a retry updates RevenueCat. Before, it showed nothing.
- An opened operation that will update RevenueCat on a retry shows the ticked box also without the preview.

A clone started without RevenueCat stays without it when it is retried.

## Regression test

`frontend/src/lib/cloneOperation.test.ts`: the choice sent is `false` without a preview and without a connection, and follows the box with one.
