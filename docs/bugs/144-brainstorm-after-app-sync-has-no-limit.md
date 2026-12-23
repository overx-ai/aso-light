---
id: 144
title: "The keyword brainstorm after an app sync has no limit"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 047 review
repo: aso-light
files: backend/app/services/listing/background.py, backend/tests/test_listing_background.py
release:
---

# BUG 144 - The keyword brainstorm after an app sync has no limit

> **TL;DR** — Syncing apps starts a keyword search in the background for every app that never had one. With many new apps that is thousands of requests to Apple, and it goes on when Apple refuses them. Apple may then block the address for a while, which also stops rank checks.

## Symptom

From reading the code, not measured. One app can need up to about 530 iTunes requests: 25 terms with up to 20 suggestion lookups and one search each. A first sync of 50 apps can reach 26,000. When every request of an app fails, the next app starts anyway. Two syncs in quick succession work on the same apps twice.

It was so before bug 047 too, but only from the second sync on, because the first one did not find the new apps.

## Root cause

`brainstorm_new_apps` loops over all ids, catches every exception per app and knows nothing about other runs.

## Fix

- Stop the loop when an app ends with `ITunesSearchError`.
- Limit the apps per sync; the next sync takes the rest, because apps with stored results are skipped.
- Skip apps that another run in this process is working on.

## Regression test

`backend/tests/test_listing_background.py`: a refused app stops the loop, more apps than the limit leave the rest for the next sync, and two runs at the same time ask once.
