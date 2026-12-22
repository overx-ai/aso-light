---
id: 070
title: "Listing audit warns about well-filled fields and misses repeated words"
status: fixed
priority: p1
created: 2026-12-22
updated: 2026-12-23
source: audit
repo: aso-light
files: backend/app/services/aso_check/audit.py, backend/app/services/keyword_intel/tokenize.py, backend/tests/test_listing_audit.py
release:
---

# BUG 070 - Listing audit warns about well-filled fields and misses repeated words

> **TL;DR** — The listing audit warned about well-filled fields and missed repeated words next to punctuation or inside phrases. Both are fixed. The shared word splitter also cut Hindi, Thai and Tamil words into pieces: if you applied a suggested keyword field in those languages before 2026-12-23, check it for single letters.

## Symptom

Run `aso_aso_check` on Refresher: 21 warnings, all `near-limit`, for fields at 95-100%. Separately, name "Refresher: Breathing & HRV" with keyword `refresher` gives no `kw-redundant`, because the name is split on spaces into `refresher:`.

## Root cause

`NEAR_LIMIT_FRACTION` treats good use as risk, though Apple only rejects above 100%. `_check_keyword_quality` uses `str.split()` and compares whole phrases.

`words()` itself cut Hindi, Thai and Tamil words at their vowel signs (`\w` does not match combining marks): "ध्यान" became
three letters. The field packer writes what it returns, so it could fill a keyword field with single letters.

## Fix

Delete the `near-limit` rule. Compare word by word with `words()` from `keyword_intel/tokenize.py`, which now keeps a
word together with its combining marks. A word repeated across phrases (`sleep timer,sleep sounds`) is a duplicate. Two spellings of one word are equal: composed
and decomposed accents, `İstanbul` and `istanbul`.

## Regression test

A 100/100 keyword field gives no issue; 101 still gives `over-limit`; "Refresher:" in the name flags keyword `refresher`; phrase `breathing timer` flags the word `breathing`.
Hindi, Thai and Tamil words stay whole in the audit and in a packed field. In `backend/tests/test_listing_audit.py`.
