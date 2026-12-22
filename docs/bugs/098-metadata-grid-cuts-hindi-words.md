---
id: 098
title: "The metadata grid cuts the last sign off Hindi, Thai and Tamil words"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 070 review
repo: aso-light
files: frontend/src/components/metadata/MetadataGrid.tsx, frontend/src/components/metadata/parseWords.test.ts
release:
---

# BUG 098 - The metadata grid cuts the last sign off Hindi, Thai and Tamil words

> **TL;DR** — When you click a word in the metadata grid to track it, a Hindi, Thai or Tamil word can lose its last vowel sign, so a misspelled word is tracked. Type such words by hand until this is fixed.

## Symptom

Run with the current code: `parseWords` turns "हिंदी" into "हिंद", "தியானம்" into "தியானம" and "ทำสมาธิ" into "ทำสมาธ".

## Root cause

It strips everything that is not a letter or a digit from the ends of a word, and vowel signs are combining marks (`\p{M}`).

## Fix

Allow `\p{M}` at the end of a word. A mark cannot start a word.

## Regression test

In `parseWords.test.ts`: the three words stay whole; "Refresher:" still loses its colon.
