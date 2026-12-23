---
id: 116
title: "Suggested fields repeat words that a Japanese name already holds"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 097 review
repo: aso-light
files: backend/app/services/aso_check/audit.py, backend/app/services/listing/proposals.py, backend/app/services/keyword_intel/packer.py, backend/app/services/metadata/coloring.py, backend/tests/test_listing_audit.py
release:
---

# BUG 116 - Suggested fields repeat words that a Japanese name already holds

> **TL;DR** — For Japanese, Chinese, Thai, Korean, Arabic and Hebrew, the optimizer can suggest a keyword that is already inside the app name, and show that as a gain. Until fixed, remove such terms from a suggested field.

## Symptom

Name "やさしい瞑想アプリ", term "瞑想". The coverage view says it is in the name. At the same time:

- `covered_popularity` counts 0 for it, so a proposal that adds "瞑想" shows a gain.
- The audit gives no `kw-redundant` when the keyword field repeats it.
- The packer spends characters on it again (from reading the code).

"yoga" in "Yogaヨガ" behaves the same way.

## Root cause

These three compare plain `words()`, where a text without spaces is one long word. Only `classify_keyword` cuts scripts apart and looks inside them, since bug 097.

## Fix

- Move `_terms` and `_holds` from `metadata/coloring.py` to `keyword_intel/tokenize.py` and use them in all three.
- `kw-duplicate` stays as it is: `睡眠音,睡眠` is not a repeat.
- Do it before spec 035, which reuses `covered_popularity` and the packer. [Bug 099](099-packed-keywords-have-altered-spelling.md) touches two of the same files.

## Regression test

With the name above: the current listing covers "瞑想", the audit reports it as redundant in the field, and the packer leaves it out.
