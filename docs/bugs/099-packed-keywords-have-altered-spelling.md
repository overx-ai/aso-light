---
id: 099
title: "Suggested keyword fields can hold single letters and altered spellings"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 070 review
repo: aso-light
files: backend/app/services/keyword_intel/tokenize.py, backend/app/services/keyword_intel/packer.py, backend/app/services/listing/proposals.py, backend/app/services/aso_check/audit.py, backend/tests/test_listing_audit.py
release:
---

# BUG 099 - Suggested keyword fields can hold single letters and altered spellings

> **TL;DR** — French and Italian terms such as "l'eau" put a lone "l" into a suggested keyword field, good proposals were dropped because "l" repeated, and Greek and German words were written in a changed spelling. All three are fixed. Look at fields you applied from a suggestion before.

## Symptom

Run with the current code:

- Packing "l'eau calme" gives `l,eau,calme`.
- A proposal with the keywords `l'eau,l'air` is rejected as repeating a word.
- "ύπνος" is written as "ύπνοσ" and "Fußball" as "fussball". Whether Apple treats these as equal is not known.

## Root cause

`words()` returns the form used for comparing, and the packer writes that form. Neither the packer nor `proposal_words` skips the one-letter leftovers that the audit skips.

## Fix

- The packer compares words in their folded form but writes the lower-case spelling of the best candidate. "Fußball" and "Fussball" still count as one word.
- `keyword_words` in `keyword_intel/tokenize.py` leaves out single Latin letters. The packer, the check of proposals and the listing audit share it. A single digit now counts as a word: "7 minute workout" keeps its "7", and the audit reports a repeated one.

Known limit: "vitamin c" loses its "c" in a packed field and Vietnamese "y tế" its "y", and a proposal that repeats such a letter is accepted. Words that the brainstorm finds in competitors' titles are still shown in the folded form (backlog B-090).

## Regression test

`backend/tests/test_listing_audit.py`: elision, German, Greek and Turkish spellings, a digit, two spellings of one word, a word of the name in another spelling, and proposals with "l'eau,l'air".
