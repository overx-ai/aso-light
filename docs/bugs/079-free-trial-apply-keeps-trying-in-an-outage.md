---
id: 079
title: "Applying a free trial keeps trying every territory during an Apple outage"
status: open
priority: p2
created: 2026-12-22
updated: 2026-12-22
source: bug 076 review
repo: aso-light
files: backend/app/services/pricing/intro_offers.py, backend/tests/test_intro_offer_apply_unsynced.py
release:
---

# BUG 079 - Applying a free trial keeps trying every territory during an Apple outage

> **TL;DR** — When Apple stops answering while trials are being created or removed, each remaining territory is still tried with all its retries. With many territories the request can hang for many minutes.

## Symptom

Fake a network failure on every offer create for a subscription priced in 175 territories. Expected: the apply stops soon and names the territories not tried. Actual: every territory runs through its retries, two at a time.

## Root cause

Only replacements stop early, in `_execute`. `create_new` and `remove` have no stop. `set_app_availability` in `services/asc/availability.py` stops after an outage since bug 045.

## Fix

Stop new creates and removals after a failure that `_is_outage` in `availability.py` recognises, and name the territories not tried. Share that check instead of copying it.

## Regression test

In `test_intro_offer_apply_unsynced.py`: an outage on the first create stops the rest and names them; a refusal in one territory does not.
