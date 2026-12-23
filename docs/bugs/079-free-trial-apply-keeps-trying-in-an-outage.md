---
id: 079
title: "Applying a free trial keeps trying every territory during an Apple outage"
status: fixed
priority: p2
created: 2026-12-22
updated: 2026-12-23
source: bug 076 review
repo: aso-light
files: backend/app/services/pricing/intro_offers.py, backend/app/services/asc/errors.py, backend/app/services/asc/availability.py, backend/tests/test_intro_offer_apply_unsynced.py
release:
---

# BUG 079 - Applying a free trial keeps trying every territory during an Apple outage

> **TL;DR** — If Apple stopped answering while free trials were created or removed, every remaining country was still tried, which could take many minutes. It now stops and says which countries it did not try (five by name, then a count). Apply again later; trials that are already right are kept.

## Symptom

Fake a network failure on every offer create for a subscription priced in 175 territories. Expected: the apply stops soon and names the territories not tried. Actual: every territory runs through its retries, two at a time.

## Root cause

Only replacements stop early, in `_execute`. `create_new` and `remove` have no stop. `set_app_availability` in `services/asc/availability.py` stops after an outage since bug 045.

## Fix

- `is_outage` moved from `availability.py` to `services/asc/errors.py`. After a rate limit, no answer, or a 5xx on a delete, `_execute` starts no further create, replacement or removal and names the rest. A replacement that has already removed the old trial still tries to create the new one.
- One 5xx on a create does not stop the others: the client does not retry it, so it costs no time and says little about the next country.

The price writes of the same apply still try every country: [bug 154](154-price-writes-keep-trying-during-an-outage.md).

## Regression test

`backend/tests/test_intro_offer_apply_unsynced.py`: no answer and a rate limit stop creates and removals and name the rest, a 5xx stops removals, a replacement under way is finished while the others keep their old trial, a refusal or one 5xx does not stop creates.
