---
id: 052
title: "Mutation error toasts drop the backend's detail"
status: open
priority: p2
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: frontend/src/lib/hooks.ts, frontend/src/components/pricing/IntroOffersModal.tsx
---

# BUG 052 - Mutation error toasts drop the backend's detail

> **TL;DR** — 34 mutations in `lib/hooks.ts` use a fixed-string `onError: () =>` instead of the existing `errorToast`, so backend 409/429/502/504 details ("re-upload your .p8", "No ppp index data — refresh indices") never reach the user.

## Symptom

With empty indices, price preview shows a generic "Preview failed"; the backend sent `No ppp index data for territory 'US'`. Same at `hooks.ts:259, 319, 357, 447, 475, 518, 643, 671, 706, 836, 884, 1337, 3610` and `IntroOffersModal.tsx:74-80`.

## Root cause

`errorToast` (`hooks.ts:~119`) exists and uses `apiErrorMessage`, but most mutations were written before it.

## Fix

Replace each fixed-string `onError` with `errorToast(title)` (identical mechanical edit); `IntroOffersModal` uses the hook path instead of its own toast.

## Regression test

Extend the existing hooks/api vitest with one case: a mutation rejected with `{detail: "x"}` toasts `x`.
