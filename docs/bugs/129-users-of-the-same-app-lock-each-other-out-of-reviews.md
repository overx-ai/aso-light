---
id: 129
title: "Users of the same app lock each other out of reviews"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 113 review
repo: aso-light
files: backend/app/models/review_app_map.py, backend/app/services/reviews/ownership.py, backend/alembic/versions/, backend/tests/test_review_app_map.py
release:
---

# BUG 129 - Users of the same app lock each other out of reviews

> **TL;DR** — If two users have the same app here, only the one who loaded the review list last can open and answer its reviews. The other one gets "Review not found for this app" until they load the list again.

## Symptom

Reproduced with a fake Apple server. Users A and B have the same app. A loads the reviews, then B does, then A opens one. Expected: it opens. Actual: 404.

## Root cause

`review_app_map` has `review_id` alone as its key, so loading the list moves the review to the last user's app row. The comment in `ownership.py` calls this case unreachable.

## Fix

Key the table by review and app, with a migration, and check for the pair. The table only caches what the list returned, so the migration may start it empty.

## Regression test

Two users of the same app load the list in turn: both can open, answer and delete. A review of another app stays refused.
