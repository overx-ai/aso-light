---
id: 081
title: "Five more screens lose unsaved edits when data is refreshed"
status: open
priority: p1
created: 2026-12-22
updated: 2026-12-22
source: bug 051 review
repo: aso-light
files: frontend/src/components/pricing/LocalizationEditor.tsx, frontend/src/pages/PricingPage.tsx, frontend/src/pages/AvailabilityPage.tsx, frontend/src/pages/RevenueCatSettingsPage.tsx, frontend/src/components/metadata/BulkFanoutDrawer.tsx, frontend/src/pages/PlayListingPage.tsx, frontend/src/components/metadata/localeDraft.ts, frontend/src/components/metadata/localeDraft.test.ts
release:
---

# BUG 081 - Five more screens lose unsaved edits when data is refreshed

> **TL;DR** — The metadata editor no longer loses unsaved text (bug 051), but five other screens still do it in a similar way: a refresh or a finished translation replaces what the user has typed. Until fixed: save before you leave the window or start a sync.

## Symptom

From reading the code, not reproduced:

- **Product localizations** (`LocalizationEditor.tsx`): every new `localizations` array resets all rows. `PricingPage.tsx` passes a new `[]` on each render while there is no data.
- **Availability** (`AvailabilityPage.tsx`): a refetch with changed data drops unsaved country switches.
- **RevenueCat settings** (`RevenueCatSettingsPage.tsx`): the same for name, project and app id.
- **Bulk metadata** (`BulkFanoutDrawer.tsx`): a snapshot refetch overwrites the edited value with the source locale's value.
- **Google Play listing** (`PlayListingPage.tsx`, `translateField`): the finished translation uses the edits from the time of the click, so text typed in that locale meanwhile is lost.

## Root cause

Four of them reset local state in an effect whenever the query data changes identity, without checking for unsaved edits. The Play page closes over an old `edits` value.

## Fix

- Reset only when the edited item changes, or while there are no unsaved edits. Use `reconcileDrafts` where the state is a set of text fields; elsewhere a plain "has unsaved edits" check is enough.
- Play: apply the translation with a functional state update, and drop it if the text changed since the click, as `LocaleEditor` does.
- After a successful save the form follows the server again.

## Regression test

On pure functions, as in `localeDraft.test.ts`: a refetch with unsaved edits keeps them, a clean form follows the server, and a late translation does not replace newer text.
