---
id: 172
title: "A clone can take the old product off sale while RevenueCat still sells it"
status: open
priority: p2
created: 2026-12-24
updated: 2026-12-24
source: bug 167 review
repo: aso-light
files: frontend/src/components/pricing/CloneVersionBumpModal.tsx, backend/app/api/v1/clone.py
release:
---

# BUG 172 - A clone can take the old product off sale while RevenueCat still sells it

> **TL;DR** — If you clone a subscription with "Auto-archive old product" ticked and "Update RevenueCat" not ticked, the old product goes off sale, but your paywall still offers it through RevenueCat. New customers may then be unable to buy, and nothing warns you. Until fixed: tick both or neither.

## Symptom

From reading the code, not reproduced. RevenueCat is connected. Clone a subscription with the archive, but without the RevenueCat swap, because the box is not ticked or the preview failed. Expected: a warning that the RevenueCat packages still point to the old product. Actual: the operation ends as "done" without a word about RevenueCat.

## Root cause

`finalize_swap` warns (`OLD_OFF_SALE_WHILE_WAITING_WARNING`) only when a swap was requested and its packages wait for Apple's approval. Without a requested swap it does not look at RevenueCat.

## Fix

- Clone dialog: when the archive is ticked and RevenueCat is connected, or the preview failed, and no swap will run, say so next to the archive box.
- `finalize_swap`: add a warning when the archive is done, a RevenueCat key is linked and no swap was requested. It covers agents too.

## Regression test

An archive without a swap warns with a linked key, and does not without one or with the swap.
