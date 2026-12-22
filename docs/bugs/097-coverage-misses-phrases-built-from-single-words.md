---
id: 097
title: "A tracked phrase counts as missing although its words are in the listing"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 070 review
repo: aso-light
files: backend/app/services/metadata/coloring.py, backend/app/api/v1/aso_check.py, backend/app/mcp/tools/aso.py, backend/tests/test_keyword_placement.py
release:
---

# BUG 097 - A tracked phrase counts as missing although its words are in the listing

> **TL;DR** — You track "sleep timer" and the keyword field holds `sleep,timer`, which is how the app itself builds it. The audit and the coverage view still say the phrase is missing. Do not add the phrase again because of that warning.

## Symptom

Run with the current code:

- Field `sleep,timer`, tracked "sleep timer": `none`. Expected: `keywords`, because Apple combines the words.
- Field `breathing timer,calm`, tracked "breathing": `none`. Following the advice then raises `kw-duplicate`.
- Name "Smart Timer", tracked "art": `title`. Expected: `none`.
- A keyword tracked in several locales gives the same `tracked-not-placed` warning once per tracking row, with duplicate row ids in the page table.

## Root cause

`_placement` looks for the phrase as a substring in the name and subtitle, and as a whole comma-separated entry in the keyword field. The audit compares single words since bug 070. The audit route and tool loop over tracking rows instead of distinct texts.

## Fix

- Compare word sets from `words()`: `title` when the name holds all words, `subtitle` likewise, `keywords` when name, subtitle and field together hold them all.
- Chinese, Japanese and Thai have no spaces: keep the substring match for terms in those scripts.
- Loop over distinct keyword texts in the route and the tool.
- Spec 035 builds its rules on this; do this first.

## Regression test

In `backend/tests/test_keyword_placement.py`: the four cases above, and a Japanese term inside a longer name is still found.
