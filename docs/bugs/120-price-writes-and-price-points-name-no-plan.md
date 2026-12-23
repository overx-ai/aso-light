---
id: 120
title: "Price writes and price points do not name the plan"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 080 review
repo: aso-light
files: backend/app/services/asc/pricing.py, backend/app/services/asc/price_point_cache.py, backend/tests/test_subscription_price_start_date.py
release:
---

# BUG 120 - Price writes and price points do not name the plan

> **TL;DR** — For a yearly subscription that also sells the monthly plan, a new price is sent without saying which plan it is for, and the list of possible prices might mix both plans. After an apply to such a subscription, check the yearly price in App Store Connect.

## Symptom

From Apple's docs, not reproduced, and possibly no problem at all. Apply a price to a subscription with both plans. Expected: the upfront price changes. Possible: Apple decides which plan is meant, or the price that was picked belongs to the monthly plan.

In a country with only the monthly plan, an apply sends the upfront price as an opening price: undated, without the ±50% check, and without naming the plan.

## Root cause

- `create_subscription_price` sends no `planType`. It is optional, and Apple documents no default.
- `get_price_points` sends no `filter[planType]`. It is optional too, and a price point does not say which plan it belongs to.

## Fix

Check a real response for a subscription with both plans first. If the plans are mixed, send `planType: UPFRONT` and `filter[planType]=UPFRONT`. Make sure that Apple accepts both for subscriptions with one plan.

## Regression test

The write and the price point list name the upfront plan.
