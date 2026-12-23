---
id: 109
title: "A deleted product leaves its price versions and clone records behind"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 083 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/app/models/price_version.py, backend/app/models/clone_operation.py, backend/tests/test_price_versions.py
release:
---

# BUG 109 - A deleted product leaves its price versions and clone records behind

> **TL;DR** — Deleting a subscription or an in-app purchase leaves its saved price versions and clone records. On SQLite a new product of the same app can get the same id and then show the old versions. Check the product name before you restore a price version.

## Symptom

From reading the code, not reproduced. Save a price version of the newest product, delete the product and create another. Expected: no versions. Actual on SQLite: the old ones can be listed for the new product, and a clone retry could pick the wrong source.

## Root cause

`price_versions.product_ref_id` and `clone_operations.source_local_id` hold a product id without a foreign key, so neither the ORM nor the database removes the rows.

## Fix

- Delete the price versions with the product, in the four delete paths (REST and MCP, both kinds), through one helper.
- Keep clone records as history, but let a retry check that the source product still has the recorded Apple id.

## Regression test

A deleted product has no versions left, versions of other products stay, and a retry with a changed source is refused.
