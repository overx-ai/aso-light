---
id: 164
title: "Cached price lists are never loaded again"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-24
source: bug 120 review
repo: aso-light
files: backend/app/services/asc/price_point_cache.py, backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/tests/test_sync_failures.py, docs/001-pricing-system.md
release:
---

# BUG 164 - Cached price lists are never loaded again

> **TL;DR** — The lists of possible App Store prices were loaded once per country and then kept forever. "Sync Price Tiers" now loads a list again when it is empty or older than 30 days. Click it once: your lists are older, so the first time takes about as long as the very first sync.

## Symptom

- Apple adds or changes price points. "Sync Price Tiers" reports success and loads nothing for countries that have a file.
- Apple answers once with an empty list for a country. It is saved, and every price there is refused with "not found in cached tiers", for all subscriptions of all apps.

From reading the code; empty files exist in a real cache.

## Root cause

`fetch_and_cache_all` skips cached countries by default and no caller turns that off. An empty list is written like a full one. The files are shared by all products of a kind.

## Fix

- "Sync Price Tiers" and the two MCP sync tools load a country again when its list is missing, empty or older than 30 days (`_TIERS_MAX_AGE`). A country that fails keeps its old list, and the next sync tries it again. Loading on demand during an apply is unchanged.
- An empty answer never replaces a full list.
- A list is written to a second file with a name of its own, so two syncs do not mix, and then moved into place. Before, a list was only written when there was none; now an apply can read a list while it is replaced, and a reader deletes a half-written file as corrupt. A file that only cannot be read at that moment is no longer deleted.
- `skip_cached` is gone: nothing used it.
- The cache section of `docs/001-pricing-system.md` is corrected: path, methods, sizes.

Not changed: the 28 seeded countries without an App Store (for example Cuba and Bangladesh) always have an empty list, so every sync asks Apple for them again.

## Regression test

`backend/tests/test_sync_failures.py`: a sync loads an old and an empty country again and skips a recent one; an empty answer keeps the full list.
