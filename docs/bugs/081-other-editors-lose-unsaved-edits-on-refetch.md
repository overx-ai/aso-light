---
id: 081
title: "Five more screens lose unsaved edits when data is refreshed"
status: open
priority: p1
created: 2026-12-22
updated: 2026-12-22
source: bug 051 review
repo: aso-light
files: frontend/src/components/pricing/LocalizationEditor.tsx, frontend/src/pages/PricingPage.tsx, frontend/src/pages/AvailabilityPage.tsx, frontend/src/pages/RevenueCatSettingsPage.tsx, frontend/src/components/metadata/BulkFanoutDrawer.tsx, frontend/src/pages/PlayListingPage.tsx, frontend/src/components/play/listingDraft.ts, frontend/src/components/pricing/localizationRows.ts, frontend/src/lib/unsavedEdits.ts, frontend/src/lib/hooks.ts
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

- Product texts, availability and RevenueCat settings keep only what the user changed and lay it over the current server data. A refetch cannot remove an edit, and a save no longer sends old values for things the user did not touch.
- Each form belongs to one app or product, so edits never carry over to another one.
- After a save the sent edits are dropped once the saved data is loaded. Edits made meanwhile stay. If Apple refused part of a save, all edits stay. A product text without a name or description is not sent and stays too.
- Bulk edit fills in the source value when the locale is picked, not again on every refetch.
- Google Play: a late translation keeps newer text in the other fields, and is dropped if its own field was edited.

## Regression test

On pure functions (`unsavedEdits.test.ts`, `localizationRows.test.ts`, `listingDraft.test.ts`): a refetch with unsaved edits keeps them, a clean form follows the server, and a late translation does not replace newer text.
