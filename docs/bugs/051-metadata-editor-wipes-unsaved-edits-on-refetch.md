---
id: 051
title: "Saving one metadata field wipes unsaved edits in the others"
status: fixed
priority: p1
created: 2026-12-02
updated: 2026-12-22
source: review 2026-12-02
repo: aso-light
files: frontend/src/components/metadata/LocaleEditor.tsx, frontend/src/components/metadata/localeDraft.ts, frontend/src/components/metadata/localeDraft.test.ts
---

# BUG 051 - Saving one metadata field wipes unsaved edits in the others

> **TL;DR** — Every save, sync or background refresh reset all fields of the metadata editor, so unsaved text in the other fields was lost. A refresh now updates only fields without unsaved text. Nothing to do.

## Symptom

Metadata → edit description and keywords → save description: the keywords edit disappears. `LocaleEditor.tsx:303-328`, deps `[..synced_at, selectedLocale, localeGroup]`.

## Root cause

The reset effect ran whenever `localeGroup` changed identity, and every new snapshot builds a new one. It did not look
at whether a field had unsaved text. Every save refetches the snapshot, so every save reset all nine fields, also the
text typed into the saved field while the request ran.

A second way to lose the text: `MetadataPage` replaced the whole editor with an error when a refetch failed.

## Fix

- `reconcileDrafts` in `frontend/src/components/metadata/localeDraft.ts` decides per field. The draft follows the
  server only if it equals the previous server value. A new app, locale, or AppInfo or version id resets the field.
- When a save finishes, the text that was sent counts as the previous server value. A value the server normalised
  replaces the draft; text typed during the save stays and is unsaved.
- `LocaleEditor` calls it during render when the snapshot, app or locale changes. The effect is gone.
- The field rows remount when the locale changes, so a save or translation started in one locale no longer writes into
  another.
- `MetadataPage` shows a failed refetch above the editor and keeps the editor.
- Found in review, both older than this bug: picking the already selected locale again deselected it and reset
  everything (`allowDeselect={false}` now), and a finished translation replaced text typed while it ran. The
  suggestion is now dropped if the text has changed since the click.

Unchanged: switching the locale, or a new version or AppInfo id after a sync, discards unsaved edits without a warning
(backlog). The same loss in other screens is [bug 081](081-other-editors-lose-unsaved-edits-on-refetch.md).

Known limit: if the server value of a field with unsaved text changes, the user's text stays and nothing shows the
newer value. Saving overwrites it.

## Regression test

`frontend/src/components/metadata/localeDraft.test.ts`: a refetch with one dirty field keeps it and refreshes the clean
ones; a server change under a dirty field keeps the text; switching the locale resets all; another version resets only
the version fields; a saved field is clean and follows the server; text typed during the save stays; a first save that
creates the localization keeps the other fields. The component wiring has no automated test.
