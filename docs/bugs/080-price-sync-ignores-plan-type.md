---
id: 080
title: "A subscription price sync does not tell the monthly plan from the upfront one"
status: fixed
priority: p1
created: 2026-12-22
updated: 2026-12-23
source: bug 076 review
repo: aso-light
files: backend/app/services/asc/pricing.py, backend/app/services/asc/clone.py, backend/app/services/pricing/intro_offers.py, backend/tests/test_subscription_price_sync_schedule.py
release:
---

# BUG 080 - A subscription price sync does not tell the monthly plan from the upfront one

> **TL;DR** — For a yearly subscription that also sells the monthly plan, the sync could store the monthly price as the yearly one. Only the upfront price is stored and compared now. If you have such a subscription, sync its prices once before you apply new ones or clone it.

## Symptom

Reproduced with a fake Apple that answers as Apple's docs describe. A subscription has an upfront and a monthly price in one territory. Expected: the upfront price is stored. Actual: whichever has the later start date, or comes last in the list, wins. Subscriptions without a monthly plan are not affected.

A second effect since [bug 102](102-swap-archives-a-product-whose-monthly-plan-is-not-copied.md): a first clone fails on some prices and tells the user to create the monthly plan on the new product. The retry then counts a country that has only the monthly price as priced, skips its upfront price, and takes the old product off sale. From reading the code, not reproduced.

## Root cause

`_subscription_price_schedule` neither requests nor filters `planType`, and `get_subscription_prices` keys its result by territory alone.

## Fix

- `get_subscription_prices` leaves out rows of the monthly plan. A row without a plan type counts as upfront. Sync, the check before an apply and the clone all use it, so a retry of a clone no longer takes a monthly price for the upfront one.
- The free-trial apply deletes offers in countries without a price. A country with only a monthly price is therefore still reported to it, but as "not in effect": no trial is created or deleted there.
- `filter[planType]=UPFRONT` was not used: it is not known whether Apple then also returns rows without a plan type.

**Limits.** The monthly plan itself cannot be seen or changed here. A sync replaces a wrongly stored price only where an upfront price is in effect today. A country with only a monthly price, or whose upfront price starts later, keeps the wrong one until [bug 077](077-subscription-sync-keeps-prices-apple-dropped.md) is fixed, because a sync does not delete rows. Until then an apply there measures the ±50% band against the monthly price, and a clone copies it as the upfront price of the new product.

## Regression test

`backend/tests/test_subscription_price_sync_schedule.py`: with both plans in one country the upfront price wins in either order and for either start date; a monthly-only country is left out. `test_intro_offer_apply_unsynced.py`: such a country gets and loses no trial, and does not prove that a price was written. `get_subscription_price_territories` finds the upfront date beside a monthly price in either order.
