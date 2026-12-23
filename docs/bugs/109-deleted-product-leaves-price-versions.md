---
id: 109
title: "A deleted product leaves its price versions and clone records behind"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 083 review
repo: aso-light
files: backend/app/services/pricing/versions.py, backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/app/api/v1/clone.py, backend/tests/test_price_versions.py, backend/tests/test_clone_retry_replays_flags.py, backend/tests/test_clone_operation_failure_state.py
release:
---

# BUG 109 - A deleted product leaves its price versions and clone records behind

> **TL;DR** — Deleting a subscription or an in-app purchase left its saved price versions behind, and a later product could get the same id and show them. They are deleted with the product now, and a clone whose old product is gone cannot be retried onto another one. Nothing to do.

## Symptom

Save a price version of the newest product, delete the product and create another. Expected: no versions. Actual on SQLite: the old ones can be listed for the new product, and a clone retry could pick the wrong source.

## Root cause

`price_versions.product_ref_id` and `clone_operations.source_local_id` hold a product id without a foreign key, so neither the ORM nor the database removes the rows.

## Fix

- `delete_product` in `services/pricing/versions.py` deletes a product with its price versions; the four delete paths (REST and tools for AI agents, both kinds) use it.
- Clone records stay as history. A retry first checks that the source product still has the Apple id the record holds, and is refused otherwise, before anything is sent to Apple or RevenueCat. This also fixes [bug 132](132-a-clone-retry-can-use-the-wrong-source.md).
- Versions left behind by earlier deletes stay in the database. They show up only if a new product gets the old id, which SQLite does only after the newest products were deleted.

## Regression test

- `backend/tests/test_price_versions.py`: a deleted product takes its own versions along; those of other products and of the other kind with the same id stay. All four paths.
- `backend/tests/test_clone_retry_replays_flags.py`: a retry whose source id now belongs to another product is refused, both for the whole clone and for the RevenueCat part.
