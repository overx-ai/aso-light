---
id: 117
title: "A test file outside the test folder wiped the dev database"
status: fixed
priority: p0
created: 2026-12-23
updated: 2026-12-23
source: tick 23
repo: aso-light
files: backend/tests/__init__.py, backend/tests/conftest.py, backend/tests/test_tests_never_use_the_dev_db.py, CLAUDE.md
release:
---

# BUG 117 - A test file outside the test folder wiped the dev database

> **TL;DR** — On 2026-12-22 at 22:25 an agent of the loop ran a throwaway test that deleted all data of the local `aso_light.db`. A restored copy (8 apps) is next to it as `aso_light.db.bak-restored-20261223`; the owner decides when to swap it in. Test code can no longer reach the dev database this way.

## Symptom

The local database held one app called "IAP App" and one user, both test rows, instead of the real apps. Apple, RevenueCat and Google were not touched: the test used a fake client.

## Root cause

The redirect to a throwaway database was in `backend/tests/conftest.py`. pytest loads that file only for tests below its folder. The review agent of bug 049 put a probe file in a scratch folder and ran it from `backend/`, so the settings came from `.env`. The probe imported `tests.test_subscription_apply_unsynced`, whose seeding calls `drop_all` and `create_all`.

## Fix

- The redirect moved to `backend/tests/__init__.py`, which runs before any test module, wherever the importing file is.
- Importing `tests` after the app raises: the app would already be bound to the real database.

**Limit.** A script that imports only the app and writes still uses the database of `.env`. `CLAUDE.md` says so. Migrations are [bug 118](118-a-migration-can-empty-the-database-without-a-backup.md).

## Regression test

`backend/tests/test_tests_never_use_the_dev_db.py`: a process outside pytest gets the throwaway database; importing the app first is refused.

## Recovery

- The backup of 2026-12-11 held 7 apps with their prices, texts and keywords. Migrated to the current schema, it is the restored copy.
- From the free pages of the damaged file: the app "Red Spiral: Metronome & Timer", added to the copy, and its launch prices of 2026-12-18, saved as `aso_light.db.bak-red-spiral-prices-20261223.json`. Its products were not recovered, so the price version has nothing to point to.
- After the swap: sync apps, metadata and prices.
- The damaged file is kept as `aso_light.db.bak-damaged-20261223`.
