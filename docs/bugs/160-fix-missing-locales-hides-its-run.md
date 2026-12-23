---
id: 160
title: "Fix missing locales can be closed while it runs and can hide its failures"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 105 review
repo: aso-light
files: frontend/src/components/metadata/FixMissingLocalesModal.tsx
release:
---

# BUG 160 - Fix missing locales can be closed while it runs and can hide its failures

> **TL;DR** — Escape closes the dialog during a run; the run goes on unseen, and a second one can be started. If no language is missing afterwards, the list with the errors is replaced by "Nothing to fix". Until fixed: do not press Escape during a run, and read the message at the end for the number of failures.

## Symptom

From reading the code, not reproduced.

- Start a run and press Escape. Expected: the dialog stays, as with a click outside. Actual: it closes. Opened again after the end, it shows "Done · 0/0".
- Run for all missing languages, and let Apple refuse the version texts of one. Expected: that language is listed with its error. Actual: the dialog says that every language has metadata, because one of its two parts was created.

## Root cause

- Only `closeOnClickOutside` and `withCloseButton` depend on the step, `closeOnEscape` does not, and closing clears step and results.
- The dialog checks "no language missing" before it looks at the step.

## Fix

Block Escape during a run. Show the results whenever there are any, and "Nothing to fix" only before a run.

## Regression test

In a browser with a fake backend: Escape during a run changes nothing; a run that leaves nothing missing still lists its failures.
