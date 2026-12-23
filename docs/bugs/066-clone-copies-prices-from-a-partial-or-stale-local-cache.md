---
id: 066
title: "A subscription clone copies prices from a partial or stale local cache"
status: fixed
priority: p2
created: 2026-12-02
updated: 2026-12-23
source: bug 042 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/tests/test_clone_price_source.py, backend/tests/test_clone_archive_gating.py
---

# BUG 066 - A subscription clone copies prices from a partial or stale local cache

> **TL;DR** — A cloned subscription got its prices from the local copy, so countries could be missing or have old prices while the clone reported success. It now reads them from Apple. Compare the prices of products cloned earlier with the old product.

## Symptom

`SubscriptionCloner.clone` step 5 iterates local `SubscriptionPrice` rows. Territories missing from the cache are not priced on the clone and no error is recorded. A cached row with `price_point_id is None` is counted as copied.

A second case: the cache is empty, a country has a monthly price now and an upfront price that starts later. The clone finds "nothing to copy" and does not mention the later price.

Also with a filled cache: a country that has only a later price has no stored row since [bug 077](077-subscription-sync-keeps-prices-apple-dropped.md). The clone leaves it out without an error, and a swap can then take the old product off sale.

## Root cause

The local cache is filled only by an explicit sync, and the cloner treats it as the full schedule of the source.

## Fix

- `SubscriptionCloner._copy_prices` reads the source's current upfront prices from Apple. No sync is needed before a clone. If Apple cannot be read, the step fails and the old product stays on sale.
- A country whose first price starts later is not copied. It is named with its date, the clone is `partial`, and a retry counts it as done once the new product has that price.
- A country that has a price now and a planned change gets the price of today only (backlog B-082).
- An amount Apple leaves out stops the read ([bug 067](067-subscription-price-read-stores-zero-when-apple-omits-the-price-point.md)).

## Regression test

`backend/tests/test_clone_price_source.py`: two countries at Apple and nothing stored locally, a country priced only later, a retry, and a source that cannot be read.
