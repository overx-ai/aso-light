---
id: 091
title: "The paid and organic table mixes ranks from different countries"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 068 review
repo: aso-light
files: backend/app/services/asa/joins.py, backend/tests/test_asa_paid_organic_country.py
release:
---

# BUG 091 - The paid and organic table mixes ranks from different countries

> **TL;DR** — The table that puts Search Ads results beside your organic rank takes the latest rank of a keyword from any country. After a refresh over several countries it can show duplicate rows, or a German rank for a US campaign.

## Symptom

From reading the code, not reproduced. Refresh one keyword in US and DE in the same run, then open the table. Expected: one row with the US rank. Actual: two rows, because both ranks have the same time. If the US search failed, only the DE rank is shown.

## Root cause

`_latest_rank_subquery` groups by tracking only and joins on the latest time, without the territory. The Keywords page has the same fault in `_build_tracking_response`; spec 033 already fixes that one.

## Fix

Group and join by territory too, and pick the country of the campaign, or US when a campaign covers several. Name the country in the output. Reuse the rule from spec 033 if it has landed.

## Regression test

`backend/tests/test_asa_paid_organic_country.py`: two countries in one refresh give one row with the right rank; a missing US rank is null, not another country's.
