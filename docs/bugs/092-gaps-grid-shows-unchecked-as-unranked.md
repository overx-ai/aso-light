---
id: 092
title: "The gaps grid shows a keyword that was never checked as "unranked""
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 068 review
repo: aso-light
files: backend/app/services/listing/service.py, backend/app/services/metadata/coloring.py, backend/app/schemas/listing.py, backend/app/mcp/tools/listing.py, frontend/src/pages/ListingOptimizer.tsx, frontend/src/lib/gapRank.ts, frontend/src/types/index.ts, backend/tests/test_listing_optimizer.py
release:
---

# BUG 092 - The gaps grid shows a keyword that was never checked as "unranked"

> **TL;DR** — In the listing gaps grid a keyword whose rank was never checked in a country read "unranked" and could be marked as missing there. It now says "not checked" and gets no such mark. The grid also has pages, because a thousand keywords made it slow. Nothing to do.

## Symptom

Reproduced in a test. Track a keyword, do not refresh, and open the gaps grid. Expected: "not checked". Actual: "unranked", possibly with a `missing_localized` mark. After a first refresh whose searches failed it is the same.

## Root cause

The grid builds a cell from the latest `KeywordRanking` row, and "no row" and "`rank` is null" end in the same value.

## Fix

- A cell says whether the rank was ever looked up in that country (`checked`). Without a check it is never `missing_localized`; the listing's own words still count, so "Title" or "Keywords" stay.
- The page shows "not checked" in the cell and in its tooltip, and "unranked" only after a check.
- The page shows 50 keywords at a time. With 1,159 keywords in 16 languages it drew 18,544 cells at once; in a test it now appears in 0.6 instead of 3.6 seconds.

## Regression test

- `backend/tests/test_listing_optimizer.py`: no check is not `missing_localized`, a check without a rank is.
- `frontend/src/lib/gapRank.test.ts`: the three texts.
