---
id: 111
title: ""Block" on a search term can hit the wrong campaign"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 084 review
repo: aso-light
files: frontend/src/pages/PaidSearchPage.tsx, frontend/src/lib/hooks.ts, backend/app/services/asa/joins.py, backend/app/api/v1/asa_app.py, backend/tests/test_asa_joins.py
release:
---

# BUG 111 - "Block" on a search term can hit the wrong campaign

> **TL;DR** — "Block" on the Paid Search overview always uses the first enabled campaign, not the one where the money was spent. The question names the campaign now, so check it before you confirm. Affects only accounts with an Apple Ads key.

## Symptom

From reading the code, not reproduced:

- A search term cost money in campaign B. Expected: "Block" adds it to B. Actual: it is added to the first enabled campaign, and B keeps paying.
- With no enabled campaign it takes the first one, which can be archived.
- Removing a negative keyword that Apple refuses shows no error.

## Root cause

The page picks a default campaign itself, although each candidate carries its `ad_group_id`. `useRemoveNegativeKeyword` has no `onError`.

## Fix

- Block in the ad group, or the campaign, that the candidate came from, and name it in the question.
- Never pick an archived campaign; without a target the button is off.
- Show the server's reason when a removal fails (`errorToast`).

## Regression test

A pure function picks the target: the origin of the candidate, never an archived campaign, none if unknown.
