---
id: 066
title: "A subscription clone copies prices from a partial or stale local cache"
status: open
priority: p2
created: 2026-12-02
updated: 2026-12-23
source: bug 042 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/tests/test_clone_price_source.py
---

# BUG 066 - A subscription clone copies prices from a partial or stale local cache

> **TL;DR** — The cloner copies prices from the local `SubscriptionPrice` cache. Bug 042 made an empty cache fail the step when Apple holds prices, but a cache holding only some territories, or old prices, still clones as `done` and (with `auto_archive`) archives the source. Read the source prices from Apple in step 5.

## Symptom

`SubscriptionCloner.clone` step 5 iterates local `SubscriptionPrice` rows. Territories missing from the cache are not priced on the clone and no error is recorded. A cached row with `price_point_id is None` is counted as copied.

A second case: the cache is empty, a country has a monthly price now and an upfront price that starts later. The clone finds "nothing to copy" and does not mention the later price.

Also with a filled cache: a country that has only a later price has no stored row since [bug 077](077-subscription-sync-keeps-prices-apple-dropped.md). The clone leaves it out without an error, and a swap can then take the old product off sale.

## Root cause

The local cache is filled only by an explicit sync, and the cloner treats it as the full schedule of the source.

## Fix

Decision first: make Apple the source of truth for step 5 (`get_subscription_prices(source)`, one paginated read), or compare the territory set of the cache with Apple's and fail the step on a mismatch. The first is simpler and removes `_unsynced_prices_detail`. Go lane.

## Regression test

`backend/tests/test_clone_price_source.py`: a source priced in two territories at Apple with one cached locally → both priced on the clone, or the step fails; never `done` with one.
