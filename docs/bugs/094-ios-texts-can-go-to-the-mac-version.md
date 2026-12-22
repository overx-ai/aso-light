---
id: 094
title: "iOS texts and screenshots can go to the Mac version of the app"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 093 review
repo: aso-light
files: backend/app/services/metadata/client.py, backend/app/services/metadata/snapshot.py, backend/app/services/asc/screenshots.py, backend/tests/test_version_platform.py
release:
---

# BUG 094 - iOS texts and screenshots can go to the Mac version of the app

> **TL;DR** — If one app has an iPhone and a Mac version in preparation at the same time, the app picks the newer one, so iPhone texts and screenshots can be written to the Mac version. Apps with only an iPhone version are not affected.

## Symptom

From reading the code, not reproduced. An app has an iOS and a macOS version, both in `PREPARE_FOR_SUBMISSION`, and the macOS one was created later. Sync the metadata or upload screenshots. Expected: the iOS version. Actual: the macOS version, without a message.

## Root cause

`list_app_store_versions` asks for all platforms, and `_pick_editable_version` and `_most_recent` take the newest by `createdDate`. `apps.platform` does not help: the sync reads a `platform` attribute that falls back to iOS when it is missing.

## Fix

- Prefer versions with `platform == "IOS"`; use another platform only when the app has no iOS version at all, so a Mac-only app keeps working. Apple supports `filter[platform]` with IOS, MAC_OS, TV_OS and VISION_OS.
- Do it in one place, used by the metadata snapshot and by the screenshot and preview sync.
- An iOS version that is not editable must not fall through to an editable Mac version.

## Regression test

In `backend/tests/test_version_platform.py`: a newer macOS version loses to the iOS one for texts and for screenshots; a Mac-only app still gets its version; a live iOS version with an editable Mac version is "not editable".
