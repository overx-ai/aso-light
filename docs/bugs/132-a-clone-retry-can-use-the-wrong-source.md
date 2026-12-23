---
id: 132
title: "A clone retry can use the wrong source"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 123 review
repo: aso-light
files: backend/app/api/v1/clone.py, backend/tests/test_clone_retry_replays_flags.py
release:
---

# BUG 132 - A clone retry can use the wrong source

> **TL;DR** — On SQLite, a retry of an old clone can copy from another product, and take that one off sale, if the original source was deleted here in the meantime. Rare: it needs a deleted product whose number was given to a new one.

## Symptom

From reading the code, not reproduced. A clone fails before Apple makes the product. The source is deleted, a new product gets its local id, and the clone is retried. Expected: a refusal. Actual: the new product is cloned under the old clone's id, and with `auto_archive` it goes off sale.

## Root cause

The retry finds the source by `source_local_id`, a row id that SQLite uses again. `source_asc_id` is stored but not compared.

## Fix

Fixed with [bug 109](109-deleted-product-leaves-price-versions.md): both retry paths compare `source_asc_id` with the product that now has the local id. Another product gives a 409 that names the old one, a missing product the 404 from before. Nothing is sent to Apple or RevenueCat.

## Regression test

`backend/tests/test_clone_retry_replays_flags.py`: a retry whose local id now belongs to another product is refused and nothing is sent; normal retries still work.
