---
id: 070
title: "Listing audit warns about well-filled fields and misses repeated words"
status: open
priority: p1
created: 2026-12-22
updated: 2026-12-22
source: audit
repo: aso-light
files: backend/app/services/aso_check/audit.py, backend/tests/test_aso_surface_fixes.py
release:
---

# BUG 070 - Listing audit warns about well-filled fields and misses repeated words

> **TL;DR** — `near-limit` raises a warning at 95% of the character limit, so a fully used keyword field looks like a problem. On Refresher all 21 warnings were this rule. Repeated words are missed when punctuation or a phrase is involved.

## Symptom

Run `aso_aso_check` on Refresher: 21 warnings, all `near-limit`, for fields at 95-100%. Separately, name "Refresher: Breathing & HRV" with keyword `refresher` gives no `kw-redundant`, because the name is split on spaces into `refresher:`.

## Root cause

`NEAR_LIMIT_FRACTION` treats good use as risk, though Apple only rejects above 100%. `_check_keyword_quality` uses `str.split()` and compares whole phrases.

## Fix

Delete the `near-limit` rule. Compare word by word with `words()` from `keyword_intel/tokenize.py`.

## Regression test

A 100/100 keyword field gives no issue; 101 still gives `over-limit`; "Refresher:" in the name flags keyword `refresher`; phrase `breathing timer` flags the word `breathing`.
