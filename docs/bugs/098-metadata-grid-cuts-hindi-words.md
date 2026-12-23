---
id: 098
title: "The metadata grid cuts the last sign off Hindi, Thai and Tamil words"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 070 review
repo: aso-light
files: frontend/src/components/metadata/MetadataGrid.tsx, frontend/src/components/metadata/MetadataGrid.test.ts
release:
---

# BUG 098 - The metadata grid cuts the last sign off Hindi, Thai and Tamil words

> **TL;DR** — When you clicked a word in the metadata grid to track it, a Hindi, Thai or Tamil word could lose its last vowel sign, so a misspelled word was tracked. Words stay whole now. Check words in these languages that you tracked from the grid.

## Symptom

Run with the current code: `parseWords` turns "हिंदी" into "हिंद", "தியானம்" into "தியானம" and "ทำสมาธิ" into "ทำสมาธ".

## Root cause

It strips everything that is not a letter or a digit from the ends of a word, and vowel signs are combining marks (`\p{M}`).

## Fix

A word runs from its first to its last letter or digit and keeps the combining marks (`\p{M}`) right after that last one. The signs of an emoji are marks too and are still cut ("yoga❤️", "1️⃣"). "é" written as "e" plus an accent counts as one letter, and a keyword tracked in either spelling shows as tracked.

## Regression test

`frontend/src/components/metadata/MetadataGrid.test.ts`: the three words and "café" stay whole; emoji at the ends are cut; both spellings of "é" match a tracked keyword.
