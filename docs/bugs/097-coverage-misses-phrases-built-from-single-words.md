---
id: 097
title: "A tracked phrase counts as missing although its words are in the listing"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 070 review
repo: aso-light
files: backend/app/services/metadata/coloring.py, backend/app/api/v1/aso_check.py, backend/app/mcp/tools/aso.py, backend/app/api/v1/metadata.py, backend/app/mcp/tools/metadata.py, backend/tests/test_keyword_placement.py
release:
---

# BUG 097 - A tracked phrase counts as missing although its words are in the listing

> **TL;DR** — You tracked "sleep timer", the keyword field held `sleep,timer`, and the app still said the phrase was missing. It now compares words, as Apple does, and reports each phrase once per language. A few phrases can newly show as missing: "art" no longer counts as part of "Smart".

## Symptom

Run with the current code:

- Field `sleep,timer`, tracked "sleep timer": `none`. Expected: `keywords`, because Apple combines the words.
- Field `breathing timer,calm`, tracked "breathing": `none`. Following the advice then raises `kw-duplicate`.
- Name "Smart Timer", tracked "art": `title`. Expected: `none`.
- A keyword tracked in several locales gives the same `tracked-not-placed` warning once per tracking row, with duplicate row ids in the page table.

## Root cause

`_placement` looks for the phrase as a substring in the name and subtitle, and as a whole comma-separated entry in the keyword field. The audit compares single words since bug 070. The audit route and tool loop over tracking rows instead of distinct texts.

## Fix

- `_placement` compares words: `title` when the name holds all of them, `subtitle` likewise, `keywords` when name, subtitle and field together hold them all. The order does not matter.
- Chinese, Japanese, Korean, Thai, Lao, Burmese, Khmer, Arabic and Hebrew terms match inside longer text, also in the keyword field. A name like "Yogaヨガ" is cut into both parts first.
- The audit route and tool use `build_coverage_items`, which takes each text once. The rows-to-fields step existed four times and is now `fields_by_locale`.
- Spec 035 builds its rules on this.

**Limits.** Every word of the phrase counts, also "for" or "the". Word forms are not matched: "timers" does not cover "timer". Symbols are dropped, so "c++" matches a single "c". A Japanese phrase split over two entries (`睡眠,タイマー` for 睡眠タイマー) still counts as missing.

## Regression test

`backend/tests/test_keyword_placement.py`: the four cases above, terms in Japanese, Chinese, Thai, Korean, Arabic and Hebrew, and one warning per phrase from the route and the tool.
