---
id: 116
title: "Suggested fields repeat words that a Japanese name already holds"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 097 review
repo: aso-light
files: backend/app/services/aso_check/audit.py, backend/app/services/listing/proposals.py, backend/app/services/keyword_intel/packer.py, backend/app/services/metadata/coloring.py, backend/tests/test_listing_audit.py
release:
---

# BUG 116 - Suggested fields repeat words that a Japanese name already holds

> **TL;DR** — For Japanese, Chinese, Thai, Korean, Arabic and Hebrew, the optimizer could suggest a keyword that is already inside the app name, and show that as a gain. Now the audit, the proposal score and the packer look inside such names, like the coverage view.

## Symptom

Name "やさしい瞑想アプリ", term "瞑想". The coverage view says it is in the name. At the same time:

- `covered_popularity` counts 0 for it, so a proposal that adds "瞑想" shows a gain.
- The audit gives no `kw-redundant` when the keyword field repeats it.
- The packer spends characters on it again (from reading the code).

"yoga" in "Yogaヨガ" behaves the same way.

## Root cause

These three compare plain `words()`, where a text without spaces is one long word. Only `classify_keyword` cuts scripts apart and looks inside them, since bug 097.

## Fix

`terms` and `holds` moved from `metadata/coloring.py` to `keyword_intel/tokenize.py`. The audit (`kw-redundant`), `covered_popularity`
and the packer use them too. `kw-duplicate` stays as it was: `睡眠音,睡眠` is not a repeat.

## Regression test

`tests/test_listing_audit.py::test_a_term_inside_a_name_without_spaces_is_already_there`, for Japanese, Korean and "Yogaヨガ".
