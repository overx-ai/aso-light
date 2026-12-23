---
id: 105
title: "Three more dialogs lose typed text when data is refreshed"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 081 review
repo: aso-light
files: frontend/src/components/pricing/SubscriptionFormModal.tsx, frontend/src/components/pricing/SubscriptionGroupFormModal.tsx, frontend/src/components/metadata/FixMissingLocalesModal.tsx, frontend/src/lib/unsavedEdits.ts, frontend/src/lib/unsavedEdits.test.ts
release:
---

# BUG 105 - Three more dialogs lose typed text when data is refreshed

> **TL;DR** — A refresh in the background could replace the name you were typing for a subscription or a group, and select languages again that you had removed in "Fix missing locales". What you typed or chose now stays. Nothing to do.

## Symptom

Reproduced in a browser with a fake server. While the dialog is open, a refetch with changed data arrives:

- `SubscriptionFormModal.tsx:52`: the typed name is replaced. The review note is only shown for a new subscription, where no data arrives.
- `SubscriptionGroupFormModal.tsx:28`: any change to a subscription in the group resets the typed group name.
- `ReviewDrawer.tsx`: fixed with [bug 085](085-late-ai-draft-lands-on-another-review.md).
- `FixMissingLocalesModal.tsx:131`: deselected locales are selected again.

## Root cause

The same pattern as in bug 081: an effect copies query data into form state each time it changes.

## Fix

- Both name dialogs hold only what was typed and show the server's name until then. The text is dropped when the dialog opens again or for another item.
- "Fix missing locales" holds the user's choice; until there is one, all missing languages are selected, 30 at most. A language that got its texts meanwhile drops out of the choice. A failed translation no longer selects everything again.

## Regression test

- `frontend/src/lib/unsavedEdits.test.ts`: `chosenLocales`.
- The dialogs were compared in a browser, old page and new: typed names and a removed language survive a refetch with changed data, a save sends the typed name, and an untouched field follows the server.
