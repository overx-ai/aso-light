---
id: 141
title: "An analytics sync locks the database while it downloads"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: review
repo: aso-light
files: backend/app/services/analytics.py, backend/tests/test_analytics_sync_lock.py
release:
---

# BUG 141 - An analytics sync locks the database while it downloads

> **TL;DR** — On SQLite, an analytics sync blocked every other save until all of Apple's reports were downloaded, so saving something meanwhile could fail. The sync now saves in small steps between the downloads.

## Symptom

Start an analytics sync with two or more report segments and save something else during the second download. Expected: the save works. Actual: it fails with "database is locked" after five seconds. Shown by a probe in the review of spec 027.

## Root cause

`_ingest_report` writes each segment as it arrives, but `sync_app_analytics` commits once, after the last download. SQLite allows one writer, so the first write holds the lock during all later requests to Apple.

## Fix

Each report instance is downloaded completely, then written and committed at once. No request to Apple happens while a write is open. A sync that stops halfway keeps the instances it has written; the next one repeats them.

## Regression test

`backend/tests/test_analytics_sync_lock.py::test_another_save_works_during_a_download`.
