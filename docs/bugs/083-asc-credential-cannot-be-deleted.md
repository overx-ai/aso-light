---
id: 083
title: "An App Store Connect credential cannot be deleted in the app"
status: fixed
priority: p1
created: 2026-12-22
updated: 2026-12-23
source: bug 054 review
repo: aso-light
files: frontend/src/pages/CredentialsPage.tsx, frontend/src/lib/hooks.ts, frontend/src/types/index.ts, backend/app/db/delete.py, backend/app/api/v1/credentials.py, backend/app/api/v1/play/credentials.py, backend/tests/test_relationship_loading.py, backend/app/services/asc/apps.py, backend/app/services/asc/errors.py, backend/app/services/asc/client.py
release:
---

# BUG 083 - An App Store Connect credential cannot be deleted in the app

> **TL;DR** — Deleting an App Store Connect key always failed. It works now, removes everything stored for its apps, and the dialog says so before you confirm. Nothing changes in App Store Connect. To replace a key, add the new one and sync apps before you delete the old one.

## Symptom

From reading the code, not reproduced. Credentials → Delete → confirm. Expected: the key is deleted. Actual: the server answers 409, and the toast hides the reason.

## Root cause

1. `DELETE /credentials/{id}` requires `confirm_app_count` to equal the number of bound apps, and a missing value does not equal 0. `useDeleteCredential` never sent it, and the `ASCCredential` type left out `apps_count`.
2. Behind that, the delete itself was incomplete, for Google Play keys too. It left the tables without an ORM cascade to the database's own delete rules:
   - SQLite runs with foreign keys off, so texts, price versions, keyword watches and more stayed behind. SQLite can give the deleted app's id to the next app, which then showed them as its own. Reproduced.
   - PostgreSQL refuses the delete when a price version exists, because `price_versions` has no delete rule. Reproduced on SQLite with foreign keys on, not on PostgreSQL.

## Fix

- The list shows the number of apps per key, and the delete sends the number the user was shown.
- The dialog names the key, the number of apps and what goes with them, and says that nothing changes in App Store Connect.
- An error shows the server's reason. Keys and apps are loaded again either way.
- `delete_with_dependents` (`backend/app/db/delete.py`) follows the foreign keys and deletes the dependents itself. Apple Ads campaigns stay and lose their link to the app.
- Analytics rows of apps that moved to another key go to that key before the delete. Deleting a replaced key would have erased them.
- RevenueCat keys that no app uses any more are deleted too, as "Disconnect" does.
- Replacing a key: no route can swap the file of a stored key, but the error text said "Re-upload your .p8", and docs/007 said to delete the key first. Both now say to add a new key and sync apps first, and the delete dialog does too. A full sync goes through the keys oldest first, so the apps end up on the newest.

Rows left behind by keys that were deleted earlier are not cleaned up. No Apple key could be deleted in the app, so only Google Play keys can have left any.

## Regression test

- `credentials.test.ts`: the request carries the count from the list, 0 included.
- `test_relationship_loading.py`: after a delete nothing points at the app, with and without enforced foreign keys; analytics of a moved app survive; an unused RevenueCat key goes.
- `test_apps_sync_rebinding.py`: a full sync settles on the newest key.
