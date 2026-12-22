---
id: 101
title: "Cloning an in-app purchase sends the old product's price points"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 071 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/tests/test_clone_iap_price_points.py
release:
---

# BUG 101 - Cloning an in-app purchase sends the old product's price points

> **TL;DR** — When you clone or swap an in-app purchase, its prices are sent with ids that belong to the old product. Apple may refuse them, which would leave the new product without prices. After a clone, check in App Store Connect that the new purchase has prices.

## Symptom

From reading the code, not reproduced, and Apple's answer is not known. Clone a priced in-app purchase. Expected: each price point id names the new product. Actual: the ids are copied from the source. If Apple refuses them, the `price_schedule` step ends as "failed" and the new product has no prices.

## Root cause

A price point id encodes the product (`compute_price_point_id`: `s` is the product id). The subscription clone looks up the matching id for its target (`_find_target_price_point_id`). The IAP step in `clone.py` passes `iap_price.price_point_id` of the source on unchanged.

## Fix

Rebuild each id for the new product from its territory and tier (`compute_price_point_id` with the decoded `p`). The tiers are the same for all in-app purchases, so no extra Apple call is needed. An id that cannot be decoded fails the step and names the territory.

## Regression test

`backend/tests/test_clone_iap_price_points.py`: the submitted ids decode to the new product with the source's territory and tier; a broken stored id is reported and nothing is sent.
