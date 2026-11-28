---
id: 026
title: "Translation cap is checked after the paid LLM call"
status: fixed
priority: p1
created: 2026-11-28
updated: 2026-11-29
source: audit
repo: aso-light
files: backend/app/services/metadata/translate.py
release:
---

# BUG 026 - Translation cap is checked after the paid LLM call

> **TL;DR** — `translate_with_cache` calls the paid provider first (translate.py:546) and checks the 500-per-30-days cap only afterwards (:566). Once an app is over the cap every call still bills the provider, then discards the result and raises QuotaExceeded. Different from bug 002.

## Symptom
An app over the monthly translation cap: each translate request still produces a provider charge, then fails with QuotaExceeded.

## Root cause
No pre-check before the provider call; only the locked re-check after it.

## Fix
`translate_with_cache` (backend/app/services/metadata/translate.py) now runs a cheap, unlocked cap check right after the cache lookup and before the provider call, so an app already over the cap raises `TranslationQuotaExceededError` without billing. The locked re-check (advisory lock on Postgres) stays in place before the insert to catch concurrent races. Both checks go through one helper, `_assert_under_cap`. Cache hits are still free and skip both checks.

## Regression test
backend/tests/test_metadata_field_lock.py: `test_translation_cap_raises_at_cap` now also asserts the stub translator recorded no calls. Before the fix it recorded one call (the paid request) and then raised QuotaExceeded.
