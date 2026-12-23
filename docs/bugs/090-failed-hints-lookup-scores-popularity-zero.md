---
id: 090
title: "A failed search-hints lookup scores a keyword as popularity 0"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 068 review
repo: aso-light
files: backend/app/services/keywords/suggestions.py, backend/app/services/keyword_intel/free.py, backend/app/services/keyword_intel/niche.py, backend/app/services/keyword_intel/base.py, backend/app/services/keyword_intel/service.py, backend/app/services/listing/service.py, backend/app/schemas/keyword_intel.py, backend/app/schemas/listing.py, backend/app/api/v1/keywords.py, backend/app/mcp/tools/keywords.py, backend/app/mcp/tools/listing.py, backend/tests/test_keyword_hardening.py, backend/tests/test_listing_optimizer.py, frontend/src/types/index.ts, frontend/src/pages/ListingOptimizer.tsx
release:
---

# BUG 090 - A failed search-hints lookup scores a keyword as popularity 0

> **TL;DR** — When Apple refused a search-hints request, the keyword got popularity 0 and looked worthless. It is "Unknown" now and is never saved. Zeros saved before stay until the next refresh: score such a keyword again before you drop it.

## Symptom

Reproduced with a fake Apple. Make the hints endpoint return 403 and score terms. Expected: unknown popularity, reported. Actual:

- popularity 0, `not_searched_here`, and in a localization the variant is left out;
- the free provider writes the 0 to the shared `Keyword.popularity`;
- a provider refresh does not say how many lookups failed, and it replaces a known difficulty with null.

## Root cause

`get_suggestions` catches the HTTP error, or an unreadable body, and returns `[]`, the same value as "Apple has no hints". Bug 068 fixed the same fault for `/search`.

## Fix

- `get_suggestions` raises `ITunesSearchError`, the error from bug 068, for a failed request and an unreadable body. The suggestions route answers 502, the tool with an error. A real empty answer stays `[]`.
- Popularity is null when a lookup failed. The walk stops there: going on could find the term at a longer prefix and score it too low. An Apple Ads popularity still counts.
- Such a term is left out of a pack, with a warning. A variant with a failed lookup loses to a scored one but beats a 0, is not called "not searched here", and does not replace a stored variant.
- A provider refresh keeps the last known popularity and difficulty and reports `failed_lookups`. If nothing was answered, the provider is also listed in `skipped_sources` with the reason. A text tracked in two locales of one storefront is scored once.
- The brainstorm shows "Unknown", never proposes such a term, and counts it in `unscored`. The niche scan and the digest count it as skipped, and stop asking after 5 failures in a row.

**Known limits.** An answer without a `hints` list and without an error field is read as empty; the shape of a real "no hints" answer was not checked live. Apple also throttles with an empty answer and status 200, which looks the same as "no hints". That still gives 0. It is not cached, so scoring again helps.

## Regression test

`backend/tests/test_keyword_hardening.py` (section "Bug 090") and `test_a_term_whose_hints_failed_is_unknown_and_keeps_its_stored_variant` in `backend/tests/test_listing_optimizer.py`.
