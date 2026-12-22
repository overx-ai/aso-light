---
id: 078
title: "Cloning a subscription brings back expired offers without an end date"
status: open
priority: p1
created: 2026-12-22
updated: 2026-12-22
source: bug 076 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/app/services/pricing/intro_offers.py, backend/app/api/v1/clone.py, backend/tests/test_clone_intro_offers.py
release:
---

# BUG 078 - Cloning a subscription brings back expired offers without an end date

> **TL;DR** — A clone or swap copies every introductory offer of the source. An offer that has already ended loses its past end date on the way, so the new subscription gets it as a live offer that never ends. Until fixed: check the offers of a cloned subscription in App Store Connect.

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

## Regression test

`backend/tests/test_clone_intro_offers.py`: an ended offer is not created on the target; one ending today or later keeps its end date; a past start date still becomes "now"; a monthly-plan offer is reported, not copied.
