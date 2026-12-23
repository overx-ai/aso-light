---
id: 139
title: "The paid and organic table shows the rank of any country"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: spec 034 review
repo: aso-light
files: backend/app/services/asa/joins.py, backend/tests/test_asa_joins.py
release:
---

# BUG 139 - The paid and organic table shows the rank of any country

> **TL;DR** — The table that compares Apple Search Ads with organic ranks took the newest rank from any country. The same fault as [bug 091](091-paid-organic-join-mixes-countries.md), fixed there. Nothing to do.

## Symptom

Check "calm" in the US (rank 5), then in Germany (rank 90). `GET /apps/7/asa/keywords/paid-organic-join` gives `organic_rank` 90. Expected: the rank of the country the campaign runs in, or at least one named country. Found by reading the code.

## Root cause

`paid_organic_join` uses `latest_rankings(app_id, KeywordRanking.tracking_id)`, the newest row per keyword without regard to the country. The metrics are summed over all campaigns as well.

## Fix

See [bug 091](091-paid-organic-join-mixes-countries.md): the rank is the one of the campaign's country, or of the keyword's own country, and the row names it.

## Regression test

`backend/tests/test_asa_paid_organic_country.py`.
