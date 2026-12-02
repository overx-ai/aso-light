---
id: 051
title: "Saving one metadata field wipes unsaved edits in the others"
status: open
priority: p1
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: frontend/src/components/metadata/LocaleEditor.tsx, frontend/src/components/metadata/localeDraft.ts, frontend/src/components/metadata/localeDraft.test.ts
---

# BUG 051 - Saving one metadata field wipes unsaved edits in the others

> **TL;DR** — The draft-reset effect in `LocaleEditor.tsx` depends on `localeGroup`, which is a new object after every snapshot refetch, so any save (or background refetch) resets every field's draft to server values.

## Symptom

Metadata → edit description and keywords → save description: the keywords edit disappears. `LocaleEditor.tsx:303-328`, deps `[..synced_at, selectedLocale, localeGroup]`.

## Root cause

Object identity of `localeGroup` is used as the reset trigger.

## Fix

Reset drafts only when the locale changes; on a refetch, update a field's draft only if it is not dirty (draft equals the previous server value). Put that merge in a pure function so it is testable.

## Regression test

`localeDraft.test.ts`: a refetch with one dirty field keeps it and refreshes the clean ones; switching locale resets all.
