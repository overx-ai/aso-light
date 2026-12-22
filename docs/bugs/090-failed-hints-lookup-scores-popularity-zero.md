---
id: 090
title: "A failed search-hints lookup scores a keyword as popularity 0"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 068 review
repo: aso-light
files: backend/app/services/keywords/suggestions.py, backend/app/services/keyword_intel/free.py, backend/app/services/keyword_intel/niche.py, backend/app/services/listing/service.py, backend/app/schemas/keyword_intel.py, backend/app/schemas/listing.py, backend/app/api/v1/keywords.py, backend/app/mcp/tools/keywords.py, backend/tests/test_keyword_hardening.py
release:
---

# BUG 090 - A failed search-hints lookup scores a keyword as popularity 0

> **TL;DR** — When Apple refuses a search-hints request, the keyword gets popularity 0 and can be marked "not searched here", so a good keyword looks worthless. The 0 is also saved. Until fixed: score a keyword with popularity 0 again before you drop it.

## Symptom

From reading the code, not reproduced. Make the hints endpoint return 403 and score terms. Expected: unknown popularity, reported. Actual:

- popularity 0, `not_searched_here`, and in a localization the variant is left out;
- the free provider writes the 0 to the shared `Keyword.popularity`;
- a provider refresh does not say how many lookups failed, and it replaces a known difficulty with null.

## Root cause

`get_suggestions` catches the HTTP error, or an unreadable body, and returns `[]`, the same value as "Apple has no hints". Bug 068 fixed the same fault for `/search`.

## Fix

- Raise a dedicated error for a failed request and an unreadable body. A real empty answer stays `[]`.
- A term with a failed probe has popularity null, is left out of packing and variant picking, and is counted, as `difficulty` is since bug 068.
- The provider keeps the last known popularity and difficulty when a lookup failed, and reports the number of failures.
- The suggestions route answers 502, the tool with an error. The niche scan and the digest count the term as skipped.
- Spec 032 changes the popularity blend next; do this first.

## Regression test

In `backend/tests/test_keyword_hardening.py`: a refused hint gives null and never 0, writes nothing to `Keyword.popularity`, and leaves the term out of the pack; an empty 200 still gives 0.
