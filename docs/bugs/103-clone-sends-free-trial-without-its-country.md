---
id: 103
title: "A cloned free trial can lose its country"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 078 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/tests/test_clone_intro_offers.py
release:
---

# BUG 103 - A cloned free trial can lose its country

> **TL;DR** — When the country of a free trial cannot be read, the clone creates the trial without one. Apple may take that as "every country". Check the free trials of a cloned subscription in App Store Connect.

## Symptom

From reading the code; what Apple does with such a request is not known. A free trial whose id cannot be decoded, or names a country missing from our table, is sent with no territory. A paid offer in the same case is reported as an error.

## Root cause

The clone reads the country only from the encoded offer id and sends `territory_id=None` for a free trial. It ignores `relationships.territory`, which the listing requests since bug 076. Our docs disagree on what "no territory" means: doc 005 says worldwide, `intro_offers.py` says Apple has no worldwide offer.

## Fix

- Use `relationships.territory` first and the id second, as `apply_free_trial` does.
- An offer without either is an error that names the offer, for free trials too. If Apple really has worldwide offers, copy only those that Apple marks as such.
- Correct doc 005 or the module text once that is clear.

## Regression test

In `test_clone_intro_offers.py`: the relationship wins over the id; an offer without a readable country is reported and not created.
