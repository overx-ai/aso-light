---
id: 091
title: "The paid and organic table mixes ranks from different countries"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 068 review
repo: aso-light
files: backend/app/services/asa/joins.py, backend/app/services/keywords/tracked.py, backend/app/schemas/asa.py, backend/app/mcp/tools/asa.py, backend/app/mcp/tools/aso.py, backend/app/mcp/tools/keywords.py, frontend/src/lib/hooks.ts, frontend/src/pages/AsoCheckPage.tsx, backend/tests/test_asa_paid_organic_country.py
release:
---

# BUG 091 - The paid and organic table mixes ranks from different countries

> **TL;DR** — The table that puts Search Ads results beside your organic rank showed the newest rank from any country, for example a German one for a US campaign. It now shows the rank of the campaign's country and names that country. Nothing to do.

## Symptom

Reproduced in tests; the duplicate rows were already gone since [spec 034](../specs/034-country-rank-tracking-with-rivals.md). Refresh one keyword in US and DE in the same run, then open the table. Expected: one row with the US rank. Actual: two rows, because both ranks have the same time. If the US search failed, only the DE rank is shown.

## Root cause

`_latest_rank_subquery` groups by tracking only and joins on the latest time, without the territory. The Keywords page has the same fault in `_build_tracking_response`; spec 033 already fixes that one.

## Fix

- Each row has a country (`territory_code`) and the rank measured there. It is the keyword's own country, as on the Keywords page. If the campaigns of the keyword run only elsewhere, it is the US if they run there, else the first by code. A rank never checked in that country is empty.
- A term tracked in several languages gives one row per country instead of repeated rows with the same spend. The paid columns stay the sum over all countries.
- Paid and tracked terms match regardless of upper case in every script. SQLite's `lower()` knows only ASCII, so "Таймер" and "таймер" did not match.
- The coverage list on the audit page names the country of each term. `aso_aso_check` lists a term once.

## Regression test

`backend/tests/test_asa_paid_organic_country.py`: campaigns in one and several countries, a rank missing there, a term in two languages, no campaign, upper case in Russian.
