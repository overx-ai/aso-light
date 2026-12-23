---
id: 159
title: "Name, subtitle and privacy link are offered for editing when Apple does not allow it"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 095 review
repo: aso-light
files: backend/app/services/metadata/snapshot.py, backend/app/services/metadata/guard.py, backend/tests/test_app_info_choice.py
release:
---

# BUG 159 - Name, subtitle and privacy link are offered for editing when Apple does not allow it

> **TL;DR** — Without a new version in preparation, the metadata page still lets you edit name, subtitle and privacy link. Apple lists them as not editable then, so saving probably fails with Apple's error. Until fixed: create a new version in App Store Connect first, then sync the metadata.

## Symptom

From reading the code, not reproduced. Sync an app that has only a live version. Expected: only the promotional text can be edited. Actual: name, subtitle and privacy link are offered too, on the page, in a bulk change and to AI agents. Their languages can also be deleted in any state.

## Root cause

`sync_app` (step C) adds the app info fields to `editable_fields` whenever any app info record exists, without looking at its state. `assert_locale_deletable` checks only version texts.

## Fix

Add them only if the chosen record is in an editable state, and refuse a deletion otherwise. Check first against a real app, read-only where possible: whether the privacy link can be changed on a live record, and which fields Apple allows in `WAITING_FOR_REVIEW`. In doubt keep a field editable, since Apple's own refusal is shown to the user.

Decide in the same step what to show while a version is in review or approved and waits for its release: the live name (today) or the submitted one.

## Regression test

`backend/tests/test_app_info_choice.py`: a live record gives `editable_fields` without name and subtitle, an editable one with them; deleting a language of a live record is refused.
