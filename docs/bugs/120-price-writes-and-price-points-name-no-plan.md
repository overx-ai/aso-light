---
id: 120
title: "Price writes and price points do not name the plan"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 080 review
repo: aso-light
files: backend/app/services/asc/pricing.py, backend/tests/test_price_names_its_plan.py
release:
---

# BUG 120 - Price writes and price points do not name the plan

> **TL;DR** — For a yearly subscription that also sells the monthly plan, a new price was sent without saying which plan it is for. It now names the upfront plan, for the price and for the list of possible prices. Subscriptions with one plan are sent as before. Built from Apple's documentation, not tried against the live API: after the first apply to such a subscription, check the price in App Store Connect.

## Symptom

From Apple's docs, not reproduced, and possibly no problem at all. Apply a price to a subscription with both plans. Expected: the upfront price changes. Possible: Apple decides which plan is meant, or the price that was picked belongs to the monthly plan.

In a country with only the monthly plan, an apply sends the upfront price as an opening price: undated, without the ±50% check, and without naming the plan.

## Root cause

- `create_subscription_price` sends no `planType`. It is optional, and Apple documents no default.
- `get_price_points` sends no `filter[planType]`. It is optional too, and a price point does not say which plan it belongs to.

## Fix

- The service reads from Apple's price list whether a subscription also has prices for the monthly plan. If so, `create_subscription_price` sends `planType: UPFRONT` and `get_price_points` asks with `filter[planType]=UPFRONT`.
- Without monthly prices nothing is added. Apple's guide says to include `planType` "to match the plan you made available", but not what applies to a subscription that never declared a plan.
- Not covered: a monthly plan that is available but has no price yet. Its subscription is still priced without naming a plan.
- If the price list cannot be read, no price is sent. The read is tried once per apply, not once per country.
- This costs one more read of the price list per apply. A clone has read it already.
- The price point lists in `backend/.cache/price_points/subscription/` are shared by all subscriptions of all apps. Lists cached before this fix, or loaded through a subscription without monthly prices, were asked for without the filter and may hold points of both plans. "Sync Price Tiers" skips lists younger than 30 days ([bug 164](164-cached-price-lists-are-never-loaded-again.md)): to load filtered lists, delete that folder and sync from the subscription with both plans. A point of the monthly plan sent as `UPFRONT` should be refused by Apple, not applied; that is an assumption.

Apple documents both parameters as optional and gives neither a default nor a request example with `UPFRONT`. A country where Apple refuses the price fails with Apple's reason and keeps its price; if the list is refused, it fails with "failed to fetch price tiers".

## Regression test

`backend/tests/test_price_names_its_plan.py`: with monthly prices the write and the list name the upfront plan, with one read for several prices; without them nothing changes; without a readable price list nothing is sent, and it is read only once.
