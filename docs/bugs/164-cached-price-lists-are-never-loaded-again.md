---
id: 164
title: "Cached price lists are never loaded again"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 120 review
repo: aso-light
files: backend/app/services/asc/price_point_cache.py, backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, docs/001-pricing-system.md
release:
---

# BUG 164 - Cached price lists are never loaded again

> **TL;DR** — The lists of possible App Store prices are loaded once per country and then kept forever, also when Apple's answer was empty. "Sync Price Tiers" skips countries it has. Until fixed: delete `backend/.cache/price_points/` and sync again when a price is missing.

## Symptom

- Apple adds or changes price points. "Sync Price Tiers" reports success and loads nothing for countries that have a file.
- Apple answers once with an empty list for a country. It is saved, and every price there is refused with "not found in cached tiers", for all subscriptions of all apps.

From reading the code; empty files exist in a real cache.

## Root cause

`fetch_and_cache_all` skips cached countries by default and no caller turns that off. An empty list is written like a full one. The files are shared by all products of a kind.

## Fix

- An explicit "Sync Price Tiers" loads a country again when its file is empty or older than some weeks. Loading on demand stays as it is.
- Do not write an empty list over a full one.
- Correct the cache section of `docs/001-pricing-system.md`: path and method names are out of date.

## Regression test

A sync loads an old and an empty country again and skips a fresh one; an empty answer keeps the full list.
