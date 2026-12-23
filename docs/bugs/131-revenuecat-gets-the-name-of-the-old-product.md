---
id: 131
title: "A clone gives RevenueCat the name of the old product"
status: fixed
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 122 review
repo: aso-light
files: backend/app/api/v1/clone.py, backend/app/mcp/tools/swap.py, backend/app/services/revenuecat/swap.py, backend/tests/test_clone_revenuecat_name.py, backend/tests/test_revenuecat_client_shapes.py
release:
---

# BUG 131 - A clone gives RevenueCat the name of the old product

> **TL;DR** — A clone without a name asked RevenueCat to create the new product under the name of the old one. RevenueCat documents that names must be unique within an app, so the step could fail after the product existed at Apple. The new product id is used now. Nothing to do.

## Symptom

Reproduced with a fake RevenueCat that refuses a repeated name, as its documentation says; not tried against the real one. Clone with an empty name and "Update RevenueCat" ticked. Expected: the new product in RevenueCat. Probably actual: the RevenueCat step fails, and "Retry" sends the same name again.

## Root cause

Five places use `new_name or <name of the source>`: `api/v1/clone.py` (three) and `mcp/tools/swap.py` (two). `services/revenuecat/swap.py` falls back to the display name of the old RevenueCat product too. For Apple the cloners use the new product id instead.

## Fix

- The RevenueCat swap uses the new product id when the operation has no name, as the cloners do for Apple. `finalize_swap` takes the name from the operation, so REST, MCP and every retry behave the same. A name of only spaces counts as none.
- No length check on the server: Apple refuses a name over 64 characters before anything is created, and the clone shows its reason. The dialog asks for a name in that case (bug 122).

## Regression test

`backend/tests/test_clone_revenuecat_name.py`: without a name RevenueCat gets the new product id, for both kinds through REST, through MCP and on a retry; a typed name is sent as typed. The fake in `test_revenuecat_client_shapes.py` refuses a repeated name.
