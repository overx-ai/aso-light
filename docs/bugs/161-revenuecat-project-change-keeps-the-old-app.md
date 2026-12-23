---
id: 161
title: "Changing the RevenueCat project keeps the app of the old project"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 107 review
repo: aso-light
files: frontend/src/pages/RevenueCatSettingsPage.tsx, frontend/src/lib/revenueCatSave.ts, frontend/src/lib/hooks.ts, backend/app/api/v1/revenuecat.py, backend/app/services/revenuecat/swap.py
release:
---

# BUG 161 - Changing the RevenueCat project keeps the app of the old project

> **TL;DR** — After you change the project ID, the settings still hold the RevenueCat app of the old project, while the list looks empty. A product swap then may not find the product and skip RevenueCat. Until fixed: after changing the project, pick the app again and save.

## Symptom

From reading the code, not reproduced. Save a different project ID and leave the app alone. Expected: the app is chosen again, or the page says that it does not belong to the project. Actual: the old app id stays stored. The dropdown shows nothing, because the id is not in the new list. A swap looks up products with that id and reports the RevenueCat step as skipped if none comes back.

## Root cause

The app id belongs to a project, but nothing connects the two when the project changes. Cached products, entitlements and offerings of the old project are not dropped either.

## Fix

- When the project changed and the app was not picked again: if the stored app is in the new project's list, keep it, otherwise say so next to the field and offer the new list. Do not clear it silently, a corrected typo would lose it.
- Drop the cached RevenueCat lists after a save that changed the project or the key.

## Regression test

A pure function: app in the new list, not in it, list not loaded.
