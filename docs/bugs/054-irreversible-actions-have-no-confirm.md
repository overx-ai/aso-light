---
id: 054
title: "Public review replies and other irreversible actions run without a confirm"
status: open
priority: p1
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: frontend/src/components/reviews/ReviewDrawer.tsx, frontend/src/pages/Experiments.tsx, frontend/src/pages/SettingsPage.tsx, frontend/src/pages/VisibilityPage.tsx, frontend/src/components/pricing/IntroOffersModal.tsx, frontend/src/pages/RevenueCatSettingsPage.tsx, frontend/src/pages/RevenueCatEntitlementsPage.tsx, frontend/src/lib/confirm.tsx
---

# BUG 054 - Public review replies and other irreversible actions run without a confirm

> **TL;DR** — Posting or deleting a public App Store review reply, experiment submit/stop/delete, PAT revoke, watch delete and intro-offer delete fire on one click; three other places use the native `confirm()`. One Mantine confirm helper, used everywhere.

## Symptom

Reviews → Reply → Save posts to the App Store immediately (`ReviewDrawer.tsx:163-181`). Also `Experiments.tsx:424-466`, `SettingsPage.tsx:591`, `VisibilityPage.tsx:337`, `IntroOffersModal.tsx:210`; native `confirm()` at `SettingsPage.tsx:192`, `RevenueCatSettingsPage.tsx:75`, `RevenueCatEntitlementsPage.tsx:380`.

## Root cause

No shared confirm; each page decided for itself.

## Fix

`lib/confirm.tsx`: a thin wrapper over `modals.openConfirmModal` (already available via `@mantine/modals` if installed, else a small `Modal`-based helper — no new dependency). Use it at each site; the review-reply confirm states that the reply is public.

## Regression test

None beyond `tsc` — no logic.
