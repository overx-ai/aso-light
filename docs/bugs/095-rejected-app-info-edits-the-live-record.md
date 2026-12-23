---
id: 095
title: "After a rejection, name and subtitle edits go to the live record"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 093 review
repo: aso-light
files: backend/app/services/metadata/snapshot.py, backend/tests/test_app_info_choice.py
release:
---

# BUG 095 - After a rejection, name and subtitle edits go to the live record

> **TL;DR** — After Apple rejects a version, the metadata page could load the live name and subtitle instead of the rejected ones, and Apple would probably refuse to save them. It now loads the rejected ones. Sync the metadata once after a rejection.

## Symptom

Reproduced in a test; the order in which Apple lists the records is not documented. An app has a live app info record and a second one in `REJECTED`, and Apple lists the live one first. Expected: the rejected one is edited. Actual: the live one is read and written.

## Root cause

`_pick_editable_app_info` accepts only `PREPARE_FOR_SUBMISSION` and otherwise takes the first record.

## Fix

`_pick_editable_app_info` takes the record in an editable state, the same set as for versions (`EDITABLE_VERSION_STATES`), and as before one in `PREPARE_FOR_SUBMISSION` first. Without one it takes the live record, also when another is in review, so an outdated one (`REPLACED_WITH_NEW_INFO`) is not used only because it is listed first. Else the first. It reads `state` before `appStoreState`, which Apple deprecated.

Not tried against Apple.

## Regression test

`backend/tests/test_app_info_choice.py`: live first and an editable one second, for each state and the older attribute name; two editable ones; both attributes with different values; no editable record; neither.
