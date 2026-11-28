---
id: 026
title: "Translation cap is checked after the paid LLM call"
status: open
priority: p1
created: 2026-11-28
updated: 2026-11-28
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
To do. Suggested: a cheap `_count_recent_translations` pre-check before the provider call, keeping the locked re-check.

## Regression test
Over the cap, the provider client is never called.
