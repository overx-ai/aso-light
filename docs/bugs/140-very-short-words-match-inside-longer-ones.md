---
id: 140
title: "Very short Korean, Thai, Hebrew and Arabic words count as present inside longer words"
status: open
priority: p3
created: 2026-12-23
updated: 2026-12-23
source: spec 035 review
repo: aso-light
files: backend/app/services/keyword_intel/tokenize.py, backend/tests/test_keyword_placement.py
release:
---

# BUG 140 - Very short words match inside unrelated longer ones

> **TL;DR** — In Korean, Thai, Hebrew and Arabic, a keyword of one or two letters counts as covered when a longer word happens to contain it. The coverage view, the audit and the packer may then say "already there" by mistake. Longer keywords are not affected.

## Symptom

Name "수면", tracked keyword "수" (water): the coverage view says "in the title". The same for Thai "ยา" (medicine) in "ยาว" (long).

## Root cause

`holds` looks for a term of these scripts anywhere inside a longer run of letters, because particles and articles are attached to words there. It sets no minimum length.

## Fix

Ask for a minimum length by script before looking inside a run: one character is a word in Chinese and Japanese, not in Korean, Thai, Hebrew or Arabic. Below it, only a whole word counts.

## Regression test

"수" is not in "수면", "명상" still is in "명상과", and "眠" still is in "睡眠".
