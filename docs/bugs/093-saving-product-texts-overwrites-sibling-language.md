---
id: 093
title: "Saving product texts for a new language overwrites a related one"
status: fixed
priority: p0
created: 2026-12-23
updated: 2026-12-23
source: bug 069 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/tests/test_subscription_management.py
release:
---

# BUG 093 - Saving product texts for a new language overwrites a related one

> **TL;DR** — Adding, say, UK English texts to a subscription or purchase that had only US English replaced the US texts at Apple and never created the UK ones. The same went for the Chinese, Portuguese, Spanish and French pairs. Each now gets its own text. If you added such a second variant before 2026-12-23, check the first one in App Store Connect.

## Symptom

Reproduced with stub functions, not against Apple. A subscription has `zh-Hans`. Save `zh-Hans` and `zh-Hant`. Expected: `zh-Hans` updated, `zh-Hant` created. Actual: the `zh-Hans` record is updated twice and ends with the Traditional text, `created` is 0, and no error is shown.

Subscriptions and IAPs, the page and the MCP bulk tools are all affected.

## Root cause

`_bulk_sync_localizations` looks up a requested locale by exact code and then by primary subtag (`_normalize_locale`). That fallback was meant for `th` against `th-TH`, but it also matches `en-GB` to `en-US`. With several siblings the last one read is overwritten.

## Fix

- Two codes match only when they name the same App Store locale: equal after `canonical_locale`, or in a language for which Apple has a single locale (`th` and `th-TH`). Languages with several (en, es, fr, pt, zh, read from Apple's table) never match by language.
- One record is never written twice in a run: the second row is reported in `errors`.
- A language whose update Apple refused stays in the returned list, with its old text.

Texts already overwritten cannot be restored by the app.

## Regression test

In `test_subscription_management.py`: `zh-Hans` present, both scripts saved, gives one update and one create with the right texts; the same for `en-US` and `en-GB`; `th` against `th-TH` still updates.
