---
id: 053
title: "Failed queries render as "nothing found""
status: open
priority: p2
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: frontend/src/components/QueryError.tsx, frontend/src/pages/PricingPage.tsx, frontend/src/pages/DashboardPage.tsx, frontend/src/pages/CredentialsPage.tsx, frontend/src/pages/SettingsPage.tsx, frontend/src/pages/Experiments.tsx, frontend/src/pages/VisibilityPage.tsx, frontend/src/pages/MetadataPage.tsx, frontend/src/pages/ReviewsPage.tsx, frontend/src/pages/RevenueCatSettingsPage.tsx, frontend/src/pages/RevenueCatEntitlementsPage.tsx
---

# BUG 053 - Failed queries render as "nothing found"

> **TL;DR** — Pages ignore `isError`, so a failed list query shows "No subscriptions found" / "No in-app purchases found" and the user concludes the data is gone. Add one `<QueryError>` (message via `apiErrorMessage`, retry button) and render it before the empty state.

## Symptom

Stop the backend and open Pricing: "No subscriptions found" (`PricingPage.tsx:167, 413, 713, 933`). `MetadataPage.tsx:63` and `ReviewsPage.tsx:143` print raw `error.message`.

## Root cause

No shared error state; `PaidSearchPage` is the only page that handles it.

## Fix

`components/QueryError.tsx` modelled on PaidSearchPage's error state; each listed page renders it when its primary query has `isError`.

## Regression test

Component vitest: renders the API detail and calls `refetch` on click.
