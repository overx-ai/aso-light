---
id: 161
title: "Changing the RevenueCat project keeps the app of the old project"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-24
source: bug 107 review
repo: aso-light
files: frontend/src/pages/RevenueCatSettingsPage.tsx, frontend/src/lib/revenueCatSave.ts, frontend/src/lib/hooks.ts, backend/app/api/v1/revenuecat.py, backend/app/mcp/tools/revenuecat.py, backend/tests/test_swap_waits_for_approval.py
release:
---

# BUG 161 - Changing the RevenueCat project keeps the app of the old project

> **TL;DR** — After you changed the project ID, the settings kept the RevenueCat app of the old project without a word, and a product swap could then skip RevenueCat. The app field now says when the saved app is not in the project. Nothing to do.

## Symptom

From reading the code, not reproduced. Save a different project ID and leave the app alone. Expected: the app is chosen again, or the page says that it does not belong to the project. Actual: the old app id stays stored. The dropdown shows nothing, because the id is not in the new list. A swap looks up products with that id and reports the RevenueCat step as skipped if none comes back.

## Root cause

The app id belongs to a project, but nothing connects the two when the project changes. Cached products, entitlements and offerings of the old project are not dropped either.

## Fix

- When the project's list is loaded and the saved app is not in it, the field says so. The app is never cleared silently: a corrected typo in the project ID keeps it.
- "Test connection" and the MCP tool `revenuecat_test_credential` fail with the same reason. `revenuecat_update_credential` asks agents to run the test after a new project.
- A save with another project or key, and a disconnect, drop the cached apps, products, entitlements, offerings and packages. Such a save drops them also when it fails, because it can be stored although the answer was lost. Other saves reload them.
- A save or a disconnect removes the last "Test connection" result, which was about the old settings. The app field cannot be edited while the list loads, because the list then replaces it.
- If the project's apps cannot be loaded, for example because the key belongs to another project, the page says so. Before, it showed an empty field.

## Regression test

- `frontend/src/lib/revenueCatSave.test.ts`: app in the list, not in it, list empty or not loaded; which saves drop the lists.
- `backend/tests/test_swap_waits_for_approval.py`: the connection test with an app of this project, no app and an app of another project, by REST and MCP.
