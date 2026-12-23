---
id: 119
title: "The archive check takes one monthly price for the whole plan"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 102 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/app/services/asc/pricing.py, backend/app/services/asc/availability.py, backend/tests/test_clone_monthly_plan.py
release:
---

# BUG 119 - The archive check takes one monthly price for the whole plan

> **TL;DR** — After you create the monthly plan on a new product for only some countries, a retry still takes the old product off sale everywhere. Set the plan up for all countries of the old product before you retry.

## Symptom

From reading the code and Apple's docs, not reproduced.

- The new product has a monthly price in one country, or a price without availability. A retry archives the old product, which sold the plan in more countries.
- The archive posts an empty country list to `POST /v1/subscriptionAvailabilities`, which Apple marks deprecated in favour of `subscriptionPlanAvailabilities`. Whether that also takes the monthly plan off sale is not known, but the step says "source removed from sale".

## Root cause

`has_monthly_plan` asks for one price. Apple controls where a plan is sold with `GET /v1/subscriptions/{id}/planAvailabilities`.

## Fix

- Check a real response first.
- Compare the countries of the monthly plan of both products. Archive only when the new product covers the old one's; otherwise name the missing countries.
- Archive through the plan availabilities, and read them back before the step says "removed from sale".

## Regression test

In `test_clone_monthly_plan.py`: a plan in fewer countries keeps the old product on sale and names them; an archive that leaves a plan available is reported as failed.
