---
id: 126
title: "An Apple Ads sync can link campaigns to another user's app"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 108 review
repo: aso-light
files: backend/app/services/asa/sync.py, backend/tests/test_asa_sync_app_link.py
release:
---

# BUG 126 - An Apple Ads sync can link campaigns to another user's app

> **TL;DR** — If two users have the same app here, an Apple Ads sync fails for its campaigns. If only another user has it, the campaign is linked to their app.

## Symptom

The failure is reproduced, the wrong link is from reading the code. Two users have the app; one syncs an Apple Ads key. Expected: the campaign is linked to the syncing user's app. Actual: `MultipleResultsFound`, and the entity step of the organization is marked failed.

## Root cause

`run_sync` looks up `App.asc_app_id == adam_id` over all users with `scalar_one_or_none()`.

## Fix

Look only at apps whose App Store key belongs to the owner of the Apple Ads key, and take the first match, because one user can have the app under two keys.

## Regression test

Two users with the app: the campaign gets the id of the syncing user's app. Only another user has it: `app_id` stays empty.
