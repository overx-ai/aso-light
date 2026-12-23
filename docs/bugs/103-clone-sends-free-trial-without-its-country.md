---
id: 103
title: "A cloned free trial can lose its country"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 078 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/app/services/asc/pricing.py, backend/app/services/pricing/intro_offers.py, backend/tests/test_clone_intro_offers.py
release:
---

# BUG 103 - A cloned free trial can lose its country

> **TL;DR** — When the country of a free trial could not be read, a clone created the trial without one, and Apple may take that as "every country". The country now comes from Apple's own field first, and an offer without a readable one is reported instead of created. Check the free trials of subscriptions you cloned before.

## Symptom

Reproduced with a fake Apple; what Apple does with such a request is not known. A free trial whose id cannot be decoded, or names a country missing from our table, is sent with no territory. A paid offer in the same case is reported as an error.

## Root cause

The clone reads the country only from the encoded offer id and sends `territory_id=None` for a free trial. It ignores `relationships.territory`, which the listing requests since bug 076. Our docs disagree on what "no territory" means: doc 005 says worldwide, `intro_offers.py` says Apple has no worldwide offer.

## Fix

- `offer_territory` in `clone.py` reads `relationships.territory` first and the offer id second. The clone, its retry check, its notes and `apply_free_trial` share it.
- An offer without either is an error that names its kind and length, for free trials too. The clone stays unfinished and the old product on sale. If a retry says the same, add the missing offers in App Store Connect and clone to the same product ID again without introductory offers ([doc 006](../006-product-swap-ios-integration.md)).
- `create_subscription_introductory_offer` needs a territory. Apple's schema marks it as optional without saying what leaving it out means, so nothing here does that any more. Doc 005 no longer speaks of worldwide offers.

## Regression test

`backend/tests/test_clone_intro_offers.py`: the relationship wins over the id, also for an unreadable id; an offer without a readable country is reported and not created; a retry knows the target's offers by the relationship; a paid offer gets the price point of the country in the relationship.
