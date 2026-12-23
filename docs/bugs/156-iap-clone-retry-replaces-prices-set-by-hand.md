---
id: 156
title: "Retrying an in-app purchase clone replaces prices set by hand on the new product"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-24
source: bug 087 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/tests/test_clone_iap_price_points.py
release:
---

# BUG 156 - Retrying an in-app purchase clone replaces prices set by hand on the new product

> **TL;DR** — If you changed prices of a cloned in-app purchase and then retried the clone, the old product's prices replaced yours without a notice. A retry now leaves existing prices alone and names the countries that differ. If your prices are intended, submit the new product and retry after Apple approves it.

## Symptom

Reproduced in the test. A clone ends `partial`, for example because of its screenshot. Set other prices on the new product in App Store Connect and retry before Apple approves it. Expected: your prices stay, or the retry says that they differ. Actual: they are replaced and the step is `done`.

## Root cause

`IAPCloner._copy_price_schedule` always writes the whole schedule. It does not read what the new product already has. For subscriptions the opposite happens, see [bug 152](152-clone-retry-keeps-a-different-price.md).

## Fix

- `_copy_price_schedule` reads the new product's schedule first. None: copy. The same prices, planned changes and base country: done without a write. Anything else: nothing is written, the step is `failed` and up to five countries are named.
- Prices are compared by price tier, start and end date, because a price point id also contains the product. An end date on which the country's next price starts is ignored, because Apple may leave it out. A country that only the new product has counts as a difference too: a write replaces the whole schedule and would remove it.
- If the new product's prices cannot be read, nothing is sent.
- Amounts are not named, because Apple's schedule holds none and each would need further requests.

The way out for intended prices existed already: after Apple's approval a retry does not run the price step of an in-app purchase and finishes RevenueCat. Other failed steps, such as localizations, have to be finished before the approval; the error says so.

## Regression test

`backend/tests/test_clone_iap_price_points.py`: the same prices are done without a write; another price, a missing one, an added one, another end date and another base country are named and not written; an unreadable schedule sends nothing.
