---
id: 093
title: "Saving product texts for a new language overwrites a related one"
status: open
priority: p0
created: 2026-12-23
updated: 2026-12-23
source: bug 069 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/tests/test_subscription_management.py
release:
---

# BUG 093 - Saving product texts for a new language overwrites a related one

> **TL;DR** — Adding, say, UK English texts to a subscription or purchase that has only US English replaces the US texts at Apple and never creates the UK ones. The same goes for the Chinese, Portuguese, Spanish and French pairs. Until fixed: do not add a second variant of a language here; add it in App Store Connect.

## Symptom

Reproduced with stub functions, not against Apple. A subscription has `zh-Hans`. Save `zh-Hans` and `zh-Hant`. Expected: `zh-Hans` updated, `zh-Hant` created. Actual: the `zh-Hans` record is updated twice and ends with the Traditional text, `created` is 0, and no error is shown.

Subscriptions and IAPs, the page and the MCP bulk tools are all affected.

## Root cause

`_bulk_sync_localizations` looks up a requested locale by exact code and then by primary subtag (`_normalize_locale`). That fallback was meant for `th` against `th-TH`, but it also matches `en-GB` to `en-US`. With several siblings the last one read is overwritten.

## Fix

- Fall back only when the two codes mean the same locale: one of them has no region or script (`th` and `th-TH`), and exactly one existing record matches. `zh`, `pt`, `en`, `es` and `fr` without a region are ambiguous, so they never match by prefix.
- Never update one existing record twice in a run: report the second as an error in `errors`.

## Regression test

In `test_subscription_management.py`: `zh-Hans` present, both scripts saved, gives one update and one create with the right texts; the same for `en-US` and `en-GB`; `th` against `th-TH` still updates.
