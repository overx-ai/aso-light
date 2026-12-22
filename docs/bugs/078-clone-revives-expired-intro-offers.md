---
id: 078
title: "Cloning a subscription brings back expired offers without an end date"
status: fixed
priority: p1
created: 2026-12-22
updated: 2026-12-23
source: bug 076 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/app/services/pricing/intro_offers.py, backend/app/api/v1/clone.py, backend/tests/test_clone_intro_offers.py
release:
---

# BUG 078 - Cloning a subscription brings back expired offers without an end date

> **TL;DR** — Cloning or swapping a subscription brought back introductory offers that had already ended, with no end date. Ended offers are left out now, and end dates are kept. Check the offers of every subscription you cloned or swapped before 2026-12-23 in App Store Connect, and delete any that should have ended.

## Symptom

Reproduced with a fake Apple. The source has a free trial with an `endDate` in the past. Clone it. Expected: the offer is not copied. Actual: it is created with no end date. An offer for the monthly plan is copied as a standard one in the same way, because the plan type is not passed on.

## Root cause

`_sanitize_offer_date` in `clone.py` turns any past date into `None`. That is right for a start date ("effective now") and wrong for an end date, where `None` means "never ends". Nothing filters offers that have ended. The check also used the computer's
date instead of Apple's Pacific day, so an offer ending today could lose its end date too.

## Fix

- An offer whose end date is before Apple's Pacific day is not copied. The step detail counts it.
- An end date is sent as it is, never dropped. A past start date still becomes "now"; a future one stays.
- An offer for the monthly plan is not copied. The step detail names its territories, to be created in App Store Connect.
- Neither is an error: an error would keep the operation `partial` and the old product on sale, and no retry could clear it.
- The date and plan checks moved from `services/pricing/intro_offers.py` to `clone.py`, which it already imports. The clone preview counts only the offers that are copied.
- A retry compares the end date too, and ignores ended and monthly-plan offers on the new product. Before, one offer on the target could hide another that was still missing, and the old product was then taken off sale.

## Regression test

`backend/tests/test_clone_intro_offers.py`: an ended offer is not created on the target; one ending today or later keeps its end date; a past start date still becomes "now"; a monthly-plan offer is reported, not copied; a retry copies an offer the target still lacks and repeats none.
