---
id: 101
title: "Cloning an in-app purchase sends the old product's price points"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 071 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/app/services/asc/price_point_cache.py, backend/tests/test_clone_iap_price_points.py
release:
---

# BUG 101 - Cloning an in-app purchase sends the old product's price points

> **TL;DR** — A cloned or swapped in-app purchase was priced with ids that belong to the old product, which Apple may refuse. The ids now name the new product. For purchases you cloned before, check in App Store Connect that they have prices.

## Symptom

Reproduced with a fake Apple; whether the real one refuses the old ids is not known. Clone a priced in-app purchase. Expected: each price point id names the new product. Actual: the ids are copied from the source. If Apple refuses them, the `price_schedule` step ends as "failed" and the new product has no prices.

## Root cause

A price point id encodes the product (`compute_price_point_id`: `s` is the product id). The subscription clone looks up the matching id for its target (`_find_target_price_point_id`). The IAP step in `clone.py` passes `iap_price.price_point_id` of the source on unchanged.

## Fix

- Each id is rebuilt for the new product from its territory and the tier in the stored id, the same form that applying prices sends. The tiers are the same for all in-app purchases, so no extra Apple call is needed.
- A stored id that is missing or unreadable fails the step before anything is sent and names the territories. A row without an id was left out silently, and Apple would then have set that price itself.

## Regression test

`backend/tests/test_clone_iap_price_points.py`: the submitted ids decode to the new product with the source's territory and tier; a broken or missing stored id is reported and nothing is sent.
