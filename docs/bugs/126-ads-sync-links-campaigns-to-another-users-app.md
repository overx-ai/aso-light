---
id: 126
title: "An Apple Ads sync can link campaigns to another user's app"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 108 review
repo: aso-light
files: backend/app/services/asa/sync.py, backend/tests/test_asa_sync_app_link.py
release:
---

# BUG 126 - An Apple Ads sync can link campaigns to another user's app

> **TL;DR** — If two users had the same app here, an Apple Ads sync failed for its campaigns. If only another user had it, the campaign was linked to their app. A campaign is now linked only to an app of the user who owns the Apple Ads key. Old links are corrected the next time you sync.

## Symptom

Both are reproduced in the test. Two users have the app; one syncs an Apple Ads key. Expected: the campaign is linked to the syncing user's app. Actual: `MultipleResultsFound`, and the entity step of the organization is marked failed.

## Root cause

`run_sync` looks up `App.asc_app_id == adam_id` over all users with `scalar_one_or_none()`.

## Fix

`run_sync` looks only at apps whose App Store key belongs to the owner of the Apple Ads key. If that user has the app under two keys, the campaign is linked to the one added first. The search-term report and Apple's keyword suggestions go by this link, so they show nothing for the second copy.

A sync corrects the link of every campaign Apple still returns. A campaign that is already archived here keeps its old link; that shows its data to nobody else, but the search-term report of its owner leaves it out.

## Regression test

`backend/tests/test_asa_sync_app_link.py`: with two users the campaign gets the syncing user's app, also when that user has it under two keys; if only another user has it, `app_id` stays empty and the sync still finishes. A link to the other user's app from before the fix is corrected by the next sync.
