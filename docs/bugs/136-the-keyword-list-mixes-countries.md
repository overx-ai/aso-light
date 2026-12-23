---
id: 136
title: "The keyword list mixes the values of several countries"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: story 001 review
repo: aso-light
files: backend/app/api/v1/keywords.py, backend/app/services/keyword_intel/free.py, backend/app/schemas/keyword.py, backend/tests/test_keyword_import.py, frontend/src/pages/KeywordsPage.tsx
release:
---

# BUG 136 - The keyword list mixes the values of several countries

> **TL;DR** — A keyword tracked for Germany and Austria could show Austria's rank next to Germany's popularity. Each line now shows the values of one country and names it. Fixed with spec 034.

## Symptom

Import "Schlaf" for `de` and `at` with ranks and popularity of the same day. Expected: values of one country, named. Actual: the rank of the row stored last, and the popularity of the home store. For a keyword imported only for Austria, the popularity is stored but never shown. This concerns every store whose main language belongs to another store: 137 of 175, most of them English.

## Root cause

Trackings are per language, ranks and popularity per store. `_build_tracking_response` takes the newest rank of any country, and `tracked_popularity` looks up only the home store of the language.

## Fix

`services/keywords/tracked.py` picks one country per line: the home store if it has a rank or a popularity, else the store measured
last. Rank, change, popularity and best rival come from it, and `territory_code` names it. The page has a filter by country.

## Regression test

`tests/test_rank_tracking.py::test_a_line_shows_the_values_of_one_country`.
