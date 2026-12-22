---
id: 078
title: "Cloning a subscription brings back expired offers without an end date"
status: open
priority: p1
created: 2026-12-22
updated: 2026-12-22
source: bug 076 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/tests/test_clone_intro_offers.py
release:
---

# BUG 078 - Cloning a subscription brings back expired offers without an end date

> **TL;DR** — A clone or swap copies every introductory offer of the source. An offer that has already ended loses its past end date on the way, so the new subscription gets it as a live offer that never ends. Until fixed: check the offers of a cloned subscription in App Store Connect.

## Symptom

Found by reading the code, not reproduced yet. The source has a free trial with an `endDate` in the past. Clone it. Expected: the offer is not copied. Actual: it is created with no end date. An offer for the monthly plan is copied as a standard one in the same way, because the plan type is not passed on.

## Root cause

`_sanitize_offer_date` in `clone.py` turns any past date into `None`. That is right for a start date ("effective now") and wrong for an end date, where `None` means "never ends". Nothing filters offers that have ended.

## Fix

- Skip an offer whose end date is before Apple's Pacific day, and count it as skipped in the step detail.
- Keep a future start or end date as it is.
- Do not copy an offer for the monthly plan as a standard one. Name it in the result instead.
- Reuse the date and plan checks in `services/pricing/intro_offers.py` rather than a second copy.

## Regression test

`backend/tests/test_clone_intro_offers.py`: an ended offer is not created on the target; one ending today or later keeps its end date; a past start date still becomes "now"; a monthly-plan offer is reported, not copied.
