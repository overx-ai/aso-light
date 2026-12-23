---
id: 053
title: "Failed queries render as "nothing found""
status: fixed
priority: p2
created: 2026-12-02
updated: 2026-12-23
source: review 2026-12-02
repo: aso-light
files: frontend/src/components/QueryError.tsx, frontend/src/components/QueryError.test.tsx, frontend/src/pages/, frontend/src/components/Layout.tsx, frontend/src/components/keywords/TrackedKeywordIntelPanel.tsx, frontend/src/components/play/PlayCredentialsSection.tsx, frontend/src/components/pricing/GroupLocalizationsModal.tsx, frontend/src/components/pricing/IntroOffersModal.tsx, frontend/src/components/pricing/PriceGrid.tsx, frontend/src/components/pricing/ReviewScreenshotUpload.tsx, frontend/src/components/pricing/GDPBracketEditor.tsx, frontend/src/components/reviews/ReviewDrawer.tsx, frontend/src/components/visibility/VisibilityDrawer.tsx
---

# BUG 053 - Failed queries render as "nothing found"

> **TL;DR** — When a request failed, pages said "No subscriptions found", "No credentials yet" or "Not connected", as if the data were gone. They now say what could not be loaded and why, with a "Try again" button. Nothing to do.

## Symptom

Stop the backend and open Pricing: "No subscriptions found". The page test, with every request failed, showed an empty state or a message without the reason on 19 of the 20 pages that load data (Compare loads on its second tab). Metadata and Reviews showed the raw `error.message`.

Two could mislead into an action: RevenueCat settings offered to connect an app that was connected, and the localization editor looked empty.

## Root cause

No shared error state. Each page had to handle a failure itself; most did not, and TanStack Query then gives `data: undefined`, the same as "nothing".

## Fix

- `components/QueryError.tsx`: what failed, the backend's reason (`apiErrorMessage`) and "Try again". It renders nothing while the query is fine.
- The empty state is hidden on `isLoadingError`: the data was never loaded. Tables say "Could not be loaded" (`NOT_LOADED`).
- A failed refresh keeps the loaded data and typed text on screen and says that it may be out of date.
- Used on every page, and in the dialogs and drawers with an empty state.

Not covered: values beside the main content, such as the app's name in a title, still fall back silently.

## Regression test

- `frontend/src/pages/failedQueries.test.tsx` renders every page with all requests failed. A new page is covered without a change. It sees only what a page shows at once: not dialogs, drawers, a second tab that loads later, or tabs behind a failed key or connection check.
- `frontend/src/components/QueryError.test.tsx`.
