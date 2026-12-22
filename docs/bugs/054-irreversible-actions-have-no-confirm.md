---
id: 054
title: "Public review replies and other irreversible actions run without a confirm"
status: open
priority: p1
created: 2026-12-02
updated: 2026-12-22
source: review 2026-12-02
repo: aso-light
files: frontend/src/components/reviews/ReviewDrawer.tsx, frontend/src/pages/Experiments.tsx, frontend/src/pages/SettingsPage.tsx, frontend/src/pages/VisibilityPage.tsx, frontend/src/components/pricing/IntroOffersModal.tsx, frontend/src/pages/RevenueCatSettingsPage.tsx, frontend/src/pages/RevenueCatEntitlementsPage.tsx, frontend/src/lib/confirm.tsx
---

# BUG 054 - Public review replies and other irreversible actions run without a confirm

> **TL;DR** — Posting or deleting a public App Store review reply, experiment submit/stop/delete, PAT revoke, watch delete and intro-offer delete fire on one click; three other places use the native `confirm()`. One Mantine confirm helper, used everywhere.

## Symptom

Reviews → Reply → Save posts to the App Store immediately (`ReviewDrawer.tsx:163-181`). Also `Experiments.tsx:424-466`, `SettingsPage.tsx:591`, `VisibilityPage.tsx:337`, `IntroOffersModal.tsx:210`; native `confirm()` at `SettingsPage.tsx:192`, `RevenueCatSettingsPage.tsx:75`, `RevenueCatEntitlementsPage.tsx:380`.

## Root cause

The app had no shared confirm. Each page wrote its own modal, used the native `confirm()`, or asked nothing.

## Fix

- `frontend/src/lib/confirm.tsx`: `confirmAction({title, message, confirmLabel, destructive, onConfirm})` opens the one
  `ConfirmDialog` mounted in `main.tsx`. Cancel has the focus; Escape, a click outside and a page change cancel. The
  question closes before the action runs, so a second click does nothing.
- `ConfirmDialog` is mounted before the pages: every open Mantine modal listens for Escape on `window`, and this one
  has to catch the key first, or the drawer below closes too and the reply text is lost.
- All sites above use it, including the three native calls. The reply texts say that the reply is public.
- Also covered, in the same files: deleting a treatment, archiving a RevenueCat entitlement or offering.

Actions in other files that still run without a confirm are listed in the [plan](../plans/bug-054.md). "Apply to all
territories" belongs to [spec 022](../specs/022-consent-gate-covers-destructive-writes.md).

## Regression test

`frontend/src/lib/confirm.test.ts`: two clicks run the action once; a click after a cancel runs nothing; no file under
`frontend/src` calls the native `confirm()`. The wiring of the pages has no automated test.
