---
id: 136
title: "The keyword list mixes the values of several countries"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: story 001 review
repo: aso-light
files: backend/app/api/v1/keywords.py, backend/app/services/keyword_intel/free.py, backend/app/schemas/keyword.py, backend/tests/test_keyword_import.py, frontend/src/pages/KeywordsPage.tsx
release:
---

# BUG 136 - The keyword list mixes the values of several countries

> **TL;DR** — A keyword tracked for Germany and Austria is one line in the list. After an import for both, it can show Austria's rank next to Germany's popularity, without saying so. Until fixed, open the rank history of a line to see the countries.

## Symptom

Import "Schlaf" for `de` and `at` with ranks and popularity of the same day. Expected: values of one country, named. Actual: the rank of the row stored last, and the popularity of the home store. For a keyword imported only for Austria, the popularity is stored but never shown. This concerns every store whose main language belongs to another store: 137 of 175, most of them English.

## Root cause

Trackings are per language, ranks and popularity per store. `_build_tracking_response` takes the newest rank of any country, and `tracked_popularity` looks up only the home store of the language.

## Fix

- Choose one country per line: the home store if it has a rank or a popularity, else the store with the newest one. Take rank, change and popularity from it and return its code.
- Show the code next to the rank.
- [Spec 034](../specs/034-country-rank-tracking-with-rivals.md) adds a filter by country. If it comes first, do this there.

## Regression test

Two stores of one language: rank, change and popularity come from the same store, which is named. A keyword imported only for Austria shows its popularity.
