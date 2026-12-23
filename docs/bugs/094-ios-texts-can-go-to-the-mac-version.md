---
id: 094
title: "iOS texts and screenshots can go to the Mac version of the app"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 093 review
repo: aso-light
files: backend/app/services/metadata/client.py, backend/app/services/metadata/snapshot.py, backend/app/services/asc/screenshots.py, backend/app/services/asc/cpp.py, backend/app/services/metadata/guard.py, backend/app/api/v1/metadata.py, backend/app/mcp/tools/metadata.py, backend/alembic/versions/c4f7a9d2e6b8_forget_stored_app_store_versions.py, backend/tests/test_version_platform.py
release:
---

# BUG 094 - iOS texts and screenshots can go to the Mac version of the app

> **TL;DR** — If one app had an iPhone and a Mac version in preparation, iPhone texts and screenshots could be written to the Mac version. Only the iPhone version is used now. **After the update, sync the metadata of each app once**: until then its version texts are read-only. If an app is also on the Mac, check the Mac texts in App Store Connect.

## Symptom

Reproduced with a fake Apple. An app has an iOS and a macOS version, both in `PREPARE_FOR_SUBMISSION`, and the macOS one was created later. Sync the metadata or upload screenshots. Expected: the iOS version. Actual: the macOS version, without a message.

## Root cause

`list_app_store_versions` asks for all platforms, and `_pick_editable_version` and `_most_recent` take the newest by `createdDate`. `apps.platform` does not help: the sync reads a `platform` attribute that falls back to iOS when it is missing.

The comparison of a custom product page with the main page had the same fault: it could show the Mac page.

## Fix

- `ASCMetadataService.list_main_versions` returns the iOS versions as soon as the app has one, else all of them, so a Mac-only app keeps working. Texts, screenshots, previews and the comparison all pick from it.
- An iOS version that is live or in review never falls through to an editable Mac version.
- States are filtered in our code instead of by Apple. With Apple's filter, an iOS version in another state looks like no iOS version. This also removes the list of states Apple accepts as a filter, and one request per sync.

- The version stored before this fix can be the Mac one, and nothing stored says for which apps. A migration forgets it for every app: texts stay readable, name, subtitle and privacy URL stay editable, version texts are locked until the next sync.
- A sync removes stored texts of another platform's version, also while the iOS version is in review.
- Deleting a language checked nothing before it called Apple. For version texts it now needs an editable version, in REST and MCP.

**Limits.** The Mac texts of an app that is also on the iPhone cannot be edited here. An app with Mac and TV versions but no iOS one still gets the newer of the two.

## Regression test

`backend/tests/test_version_platform.py`: a newer Mac version loses to the iOS one for texts, screenshots and the comparison; a live iOS version with an editable Mac one is promo-only for texts and "not editable" for screenshots; a Mac-only app keeps its version; stored Mac texts go, iOS ones stay. `test_database_bootstrap.py` covers the migration, `test_metadata_field_lock.py` the delete.
