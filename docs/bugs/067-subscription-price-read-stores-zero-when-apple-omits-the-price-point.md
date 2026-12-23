---
id: 067
title: "A subscription price read stores 0.00 when Apple omits the included price point"
status: fixed
priority: p2
created: 2026-12-02
updated: 2026-12-23
source: bug 043 review
repo: aso-light
files: backend/app/services/asc/pricing.py, backend/tests/test_subscription_price_read_failures.py
---

# BUG 067 - A subscription price read stores 0.00 when Apple omits the included price point

> **TL;DR** — If Apple named a price without its amount, a sync stored 0.00 in place of the good price. The sync now fails and keeps what is stored. No stored price here was 0.00 when this was fixed. Nothing to do.

## Symptom

`backend/app/services/asc/pricing.py` `get_subscription_prices` (~line 247): a price whose `subscriptionPricePoint` is not in `included` gets `customer_price = 0`; `sync_subscription_prices` persists it.

The sync since [bug 077](077-subscription-sync-keeps-prices-apple-dropped.md) still does this: it keeps the row but replaces a good amount with 0.00, and an apply then skips the country even with `force`.

## Root cause

Same as bug 043 on the IAP side: a missing read is indistinguishable from a resolved price.

## Fix

`get_subscription_prices` raises `ASCAPIError` with `SUBSCRIPTION_PRICE_POINT_MISSING_DETAIL`, which names the country. A sync, an apply that checks for unsynced countries and a clone all stop there. A real price of 0 is kept.

## Regression test

`backend/tests/test_subscription_price_read_failures.py`: no price point, another one, or one without an amount raises; a real 0 does not.
