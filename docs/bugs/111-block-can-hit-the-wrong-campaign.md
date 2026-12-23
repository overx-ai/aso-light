---
id: 111
title: ""Block" on a search term can hit the wrong campaign"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 084 review
repo: aso-light
files: frontend/src/pages/PaidSearchPage.tsx, frontend/src/lib/hooks.ts, backend/app/services/asa/joins.py, backend/app/mcp/tools/asa.py, backend/tests/test_asa_joins.py
release:
---

# BUG 111 - "Block" on a search term can hit the wrong campaign

> **TL;DR** — "Block" on the Paid Search overview used the first enabled campaign, not the one where the money was spent. It now blocks the term in the ad group that paid for it and names that one in the question. If you blocked terms there before, check that they sit in the right campaign.

## Symptom

From reading the code, not reproduced:

- A search term cost money in campaign B. Expected: "Block" adds it to B. Actual: it is added to the first enabled campaign, and B keeps paying.
- With no enabled campaign it takes the first one, which can be archived.

## Root cause

The page picks a default campaign itself, although each candidate carries its `ad_group_id`.

## Fix

- Each candidate names the ad group and campaign that paid (`suggest_negative_candidates`), and "Block" adds the term to that ad group. A term that wastes money in two ad groups is listed twice, so each can be blocked.
- Archived ad groups and campaigns pay no more; their terms are no longer suggested. So a target always exists, and the page picks none itself.
- The most expensive terms come first; the page shows five.
- "Add negative" on the Keywords and Search terms tabs kept the ad group of campaign A after a switch to campaign B, and would have blocked there. Switching the campaign clears it now.
- The tool for AI agents returns the same names and says where to block.

## Regression test

`backend/tests/test_asa_joins.py`: a candidate names its ad group and campaign, and one from an archived ad group or campaign is left out; the most expensive comes first. The request and the question were checked in a browser with a fake backend.
