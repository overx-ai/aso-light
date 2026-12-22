---
id: 095
title: "After a rejection, name and subtitle edits go to the live record"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 093 review
repo: aso-light
files: backend/app/services/metadata/snapshot.py, backend/tests/test_app_info_choice.py
release:
---

# BUG 095 - After a rejection, name and subtitle edits go to the live record

> **TL;DR** — After Apple rejects a version, the metadata page can load the live name and subtitle instead of the rejected ones. Saving is then probably refused by Apple, so the rejected texts must be fixed in App Store Connect.

## Symptom

From reading the code, not reproduced. An app has a live app info record and a second one in `REJECTED`, and Apple lists the live one first. Expected: the rejected one is edited. Actual: the live one is read and written.

## Root cause

`_pick_editable_app_info` accepts only `PREPARE_FOR_SUBMISSION` and otherwise takes the first record.

## Fix

Accept every editable state, reusing the set the version code already has, before falling back to the first record.

## Regression test

In `backend/tests/test_app_info_choice.py`: live first and rejected second gives the rejected one; only a live record gives the live one.
