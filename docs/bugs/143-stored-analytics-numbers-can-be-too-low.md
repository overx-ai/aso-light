---
id: 143
title: "Stored analytics numbers can be too low or outdated"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 141
repo: aso-light
files: backend/app/services/analytics.py, backend/tests/test_analytics_sync_lock.py
release:
---

# BUG 143 - Stored analytics numbers can be too low or outdated

> **TL;DR** — ASO-Light combined Apple's analytics files wrongly, so impressions, page views and downloads could be too low. Fixed; sync each app's analytics once to correct the last 30 days.

## Symptom

- **Split rows.** A daily report has two files, each with impressions of the same day, country, source and device for a different iOS version. Expected: the sum. Actual: the number of the last file.
- **Old over new.** Apple's file of one day repeats the days before it with more complete numbers. Expected: the newest file counts. Actual: whichever file Apple lists last.

Both reproduced with made-up files in Apple's format, not with a real account.

## Root cause

`parse_segment` adds up lines that differ only in fields we do not store, but only within one file; the next file replaced the row. The instances were stored in the order Apple lists them, row by row. Apple's rule is that the instance with the latest `processingDate` replaces the whole day: [Data Completeness and Corrections](https://developer.apple.com/documentation/analytics-reports/data-completeness-corrections).

## Fix

`_read_instance` adds up all files of an instance and skips an instance with a damaged or missing file; the instances older than it then only fill days without any rows. `_ingest_instances` goes through the instances of the snapshot and the ongoing report together, newest first, and replaces each day once.

Days older than the synced window keep their numbers. A sync with `days=365` corrects as much as Apple still offers.

## Regression test

`backend/tests/test_analytics_sync_lock.py`: split rows, listing order, an older snapshot, a day stored before, a damaged file, an older instance behind an unreadable one.
