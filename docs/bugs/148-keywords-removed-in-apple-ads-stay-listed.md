---
id: 148
title: "Keywords removed in Apple Ads stay listed as active"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 127
repo: aso-light
files: backend/app/services/asa/sync.py, backend/tests/test_asa_removed_keywords.py
release:
---

# BUG 148 - Keywords removed in Apple Ads stay listed as active

> **TL;DR** — A keyword or negative keyword that you delete in Apple Ads itself stays in ASO-Light for good. A search term can look blocked although it costs money again.

## Symptom

From reading, not reproduced. Delete a negative keyword in Apple Ads, then sync. Expected: it is gone from the list. Actual: it is still there. The same for a targeting keyword, although it has an `archived_at`.

## Root cause

`run_sync` archives campaigns and ad groups that Apple no longer returns, but not keywords, and it never deletes a negative keyword.

## Fix

- After a complete list call: set `archived_at` on keywords that are missing, and delete negative keywords that are missing in that campaign or ad group (they carry no figures).
- Check in Apple's documentation whether `find` also returns deleted ones with `deleted: true`, and treat those as missing.

## Regression test

Second sync without the keyword and the negative: the keyword is archived, the negative is gone, those of the other ad group stay.
