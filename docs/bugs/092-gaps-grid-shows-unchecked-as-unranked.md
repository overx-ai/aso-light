---
id: 092
title: "The gaps grid shows a keyword that was never checked as "unranked""
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 068 review
repo: aso-light
files: backend/app/services/listing/service.py, backend/app/schemas/listing.py, frontend/src/pages/ListingOptimizer.tsx, frontend/src/types/index.ts, backend/tests/test_listing_optimizer.py
release:
---

# BUG 092 - The gaps grid shows a keyword that was never checked as "unranked"

> **TL;DR** — In the listing gaps grid a keyword without any rank check reads "unranked", the same as one that was checked and not found. It can then be marked as missing in a language. Refresh the rankings before you use the grid.

## Symptom

From reading the code, not reproduced. Track a keyword, do not refresh, and open the gaps grid. Expected: "not checked". Actual: "unranked", possibly with a `missing_localized` mark. After a first refresh whose searches failed it is the same.

## Root cause

The grid builds a cell from the latest `KeywordRanking` row, and "no row" and "`rank` is null" end in the same value.

## Fix

Give a cell without a row its own state, leave it out of the `missing_localized` rule, and show "Not checked" on the page.

## Regression test

In `test_listing_optimizer.py`: no row is "not checked" and never `missing_localized`; a row with a null rank stays "unranked".
