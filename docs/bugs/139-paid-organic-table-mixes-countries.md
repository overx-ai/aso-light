---
id: 139
title: "The paid and organic table shows the rank of any country"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: spec 034 review
repo: aso-light
files: backend/app/services/asa/joins.py, backend/tests/test_asa_joins.py
release:
---

# BUG 139 - The paid and organic table shows the rank of any country

> **TL;DR** — The table that compares Apple Search Ads with organic ranks takes the newest rank from any country. A keyword that is advertised in the US can show its rank from Austria. Nothing breaks today, because no Ads account is linked.

## Symptom

Check "calm" in the US (rank 5), then in Germany (rank 90). `GET /apps/7/asa/keywords/paid-organic-join` gives `organic_rank` 90. Expected: the rank of the country the campaign runs in, or at least one named country. Found by reading the code.

## Root cause

`paid_organic_join` uses `latest_rankings(app_id, KeywordRanking.tracking_id)`, the newest row per keyword without regard to the country. The metrics are summed over all campaigns as well.

## Fix

Take the ranks of the countries that the campaigns with this keyword target, and name the country. If that is too much for one row per term, use the home store of the keyword's language, as `services/keywords/tracked.py` does. `latest_rankings` then needs no grouping argument.

## Regression test

Ranks in two countries: the row shows the one of the campaign's country, whichever was checked last.
