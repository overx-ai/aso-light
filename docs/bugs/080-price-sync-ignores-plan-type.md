---
id: 080
title: "A subscription price sync does not tell the monthly plan from the upfront one"
status: open
priority: p1
created: 2026-12-22
updated: 2026-12-23
source: bug 076 review
repo: aso-light
files: backend/app/services/asc/pricing.py, backend/tests/test_subscription_price_sync_schedule.py
release:
---

# BUG 080 - A subscription price sync does not tell the monthly plan from the upfront one

> **TL;DR** — Apple now lists prices per plan (`planType`: MONTHLY or UPFRONT). The sync ignores it and keeps one price per territory, so a subscription sold with both plans can be stored, previewed and checked against the wrong plan's price.

## Symptom

Found in Apple's published docs and by reading the code, not reproduced. A subscription has an upfront and a monthly price in one territory. Expected: the upfront price is stored. Actual: whichever has the later start date, or comes last in the list, wins. Subscriptions without a monthly plan are not affected.

A second effect since [bug 102](102-swap-archives-a-product-whose-monthly-plan-is-not-copied.md): a first clone fails on some prices and tells the user to create the monthly plan on the new product. The retry then counts a country that has only the monthly price as priced, skips its upfront price, and takes the old product off sale. From reading the code, not reproduced.

## Root cause

`_subscription_price_schedule` neither requests nor filters `planType`, and `get_subscription_prices` keys its result by territory alone.

## Fix

Check a real response first. Then either send `filter[planType]=UPFRONT` or drop rows for the monthly plan; a row without a plan type counts as upfront. Apply the same rule in `get_subscription_price_territories`.

## Regression test

In `test_subscription_price_sync_schedule.py`: with both plans in one territory the upfront price wins in either order; rows without a plan type work as today.
