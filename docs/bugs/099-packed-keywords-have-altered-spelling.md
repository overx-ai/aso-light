---
id: 099
title: "Suggested keyword fields can hold single letters and altered spellings"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 070 review
repo: aso-light
files: backend/app/services/keyword_intel/packer.py, backend/app/services/listing/proposals.py, backend/tests/test_listing_audit.py
release:
---

# BUG 099 - Suggested keyword fields can hold single letters and altered spellings

> **TL;DR** — French and Italian terms such as "l'eau" put a lone "l" into a suggested keyword field, and valid proposals can be dropped because "l" repeats. Greek and German words are written in a changed spelling. Read a suggested field before you apply it.

## Symptom

Run with the current code:

- Packing "l'eau calme" gives `l,eau,calme`.
- A proposal with the keywords `l'eau,l'air` is rejected as repeating a word.
- "ύπνος" is written as "ύπνοσ" and "Fußball" as "fussball". Whether Apple treats these as equal is not known.

## Root cause

`words()` returns the form used for comparing, and the packer writes that form. Neither the packer nor `proposal_words` skips the one-letter leftovers that the audit skips.

## Fix

- Compare by the folded word but write the original lower-case spelling.
- Move the audit's one-letter rule next to `words()` and use it in all three places.

## Regression test

"l'eau calme" packs to `eau,calme`; "ύπνος" and "Fußball" keep their spelling in lower case; the proposal above is valid.
