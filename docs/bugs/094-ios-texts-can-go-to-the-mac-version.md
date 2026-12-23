---
id: 094
title: "iOS texts and screenshots can go to the Mac version of the app"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 093 review
repo: aso-light
files: backend/app/services/metadata/client.py, backend/app/services/metadata/snapshot.py, backend/app/services/asc/screenshots.py, backend/app/services/asc/cpp.py, backend/tests/test_version_platform.py
release:
---

# BUG 094 - iOS texts and screenshots can go to the Mac version of the app

> **TL;DR** — If one app had an iPhone and a Mac version in preparation, iPhone texts and screenshots could be written to the Mac version. Only the iPhone version is used now. If you have such an app, run "Sync" on its Metadata page once, and check the Mac texts in App Store Connect.

## Symptom

Reproduced with a fake Apple. An app has an iOS and a macOS version, both in `PREPARE_FOR_SUBMISSION`, and the macOS one was created later. Sync the metadata or upload screenshots. Expected: the iOS version. Actual: the macOS version, without a message.

## Root cause

`list_app_store_versions` asks for all platforms, and `_pick_editable_version` and `_most_recent` take the newest by `createdDate`. `apps.platform` does not help: the sync reads a `platform` attribute that falls back to iOS when it is missing.

The comparison of a custom product page with the main page had the same fault: it could show the Mac page.

## Fix

- `ASCMetadataService.list_main_versions` returns the iOS versions as soon as the app has one, else all of them, so a Mac-only app keeps working. Texts, screenshots, previews and the comparison all pick from it.
- An iOS version that is live or in review never falls through to an editable Mac version.
- States are filtered in our code instead of by Apple. With Apple's filter, an iOS version in another state looks like no iOS version. This also removes the list of states Apple accepts as a filter, and one request per sync.

**Limits.** The Mac texts of an app that is also on the iPhone cannot be edited here. The stored state of an affected app names the Mac version until its next metadata sync.

## Regression test

`backend/tests/test_version_platform.py`: a newer Mac version loses to the iOS one for texts, screenshots and the comparison; a live iOS version with an editable Mac one is promo-only for texts and "not editable" for screenshots; a Mac-only app keeps its version.
