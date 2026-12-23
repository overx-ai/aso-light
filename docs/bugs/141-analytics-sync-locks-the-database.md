---
id: 141
title: "An analytics sync locks the database while it downloads"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: review
repo: aso-light
files: backend/app/services/analytics.py, backend/tests/test_analytics_sync_lock.py
release:
---

# BUG 141 - An analytics sync locks the database while it downloads

> **TL;DR** — On SQLite, an analytics sync blocks every other save until all of Apple's reports are downloaded. Someone saving in the app meanwhile can get an error. The daily job (spec 027) makes this happen once a day for each enrolled app.

## Symptom

Start an analytics sync with two or more report segments and save something else during the second download. Expected: the save works. Actual: it fails with "database is locked" after five seconds. Shown by a probe in the review of spec 027.

## Root cause

`_ingest_report` writes each segment as it arrives, but `sync_app_analytics` commits once, after the last download. SQLite allows one writer, so the first write holds the lock during all later requests to Apple.

## Fix

Commit after each segment. The upserts can be repeated safely, so a sync that stops halfway leaves correct rows and the next one adds the rest.

## Regression test

`backend/tests/test_analytics_sync_lock.py`: a second session writes during the second download.
