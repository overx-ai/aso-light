---
id: 105
title: "Four more dialogs lose typed text when data is refreshed"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 081 review
repo: aso-light
files: frontend/src/components/pricing/SubscriptionFormModal.tsx, frontend/src/components/pricing/SubscriptionGroupFormModal.tsx, frontend/src/components/reviews/ReviewDrawer.tsx, frontend/src/components/metadata/FixMissingLocalesModal.tsx
release:
---

# BUG 105 - Four more dialogs lose typed text when data is refreshed

> **TL;DR** — Editing a subscription or a group, writing a review reply, and choosing languages in "Fix missing locales" can still be reset by a refresh in the background. Finish these dialogs before you start a sync.

## Symptom

From reading the code, not reproduced. While the dialog is open, a refetch with changed data arrives:

- `SubscriptionFormModal.tsx:52`: typed name and review note are replaced.
- `SubscriptionGroupFormModal.tsx:28`: any change to a subscription in the group resets the typed group name.
- `ReviewDrawer.tsx:104`: a changed theme or response replaces a typed reply. Bug 085 covers only a late AI draft.
- `FixMissingLocalesModal.tsx:131`: deselected locales are selected again.

## Root cause

The same pattern as in bug 081: an effect copies query data into form state each time it changes.

## Fix

Start the form state when the dialog opens for an item (a `key` with its id), or hold only the edits and lay them over the server data (`lib/unsavedEdits.ts`).

## Regression test

On pure functions where one results; otherwise check in a browser with a fake backend that typed text survives a refetch.
