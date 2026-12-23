---
id: 067
title: "A subscription price read stores 0.00 when Apple omits the included price point"
status: open
priority: p2
created: 2026-12-02
updated: 2026-12-23
source: bug 043 review
repo: aso-light
files: backend/app/services/asc/pricing.py, backend/tests/test_subscription_price_read_failures.py
---

# BUG 067 - A subscription price read stores 0.00 when Apple omits the included price point

> **TL;DR** — `get_subscription_prices` yields `customer_price = 0` when the included price point is missing from Apple's response, and the subscription sync stores it. Since bug 043 apply skips such territories (`current price unknown — sync first`), but a re-sync may store 0 again. Raise like the IAP read does.

## Symptom

`backend/app/services/asc/pricing.py` `get_subscription_prices` (~line 247): a price whose `subscriptionPricePoint` is not in `included` gets `customer_price = 0`; `sync_subscription_prices` persists it.

The sync since [bug 077](077-subscription-sync-keeps-prices-apple-dropped.md) still does this: it keeps the row but replaces a good amount with 0.00, and an apply then skips the country even with `force`.

## Root cause

Same as bug 043 on the IAP side: a missing read is indistinguishable from a resolved price.

## Fix

Raise `ASCAPIError` with the fixed detail used by the IAP read (`IAP_PRICE_POINT_MISSING_DETAIL`, renamed to a shared constant) instead of yielding 0.

## Regression test

`backend/tests/test_subscription_price_read_failures.py`: a price whose price point is absent from `included` raises and nothing is stored.
