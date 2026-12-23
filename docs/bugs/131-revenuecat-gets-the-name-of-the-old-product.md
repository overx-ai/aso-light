---
id: 131
title: "A clone gives RevenueCat the name of the old product"
status: open
priority: p1
created: 2026-12-23
updated: 2026-12-23
source: bug 122 review
repo: aso-light
files: backend/app/api/v1/clone.py, backend/app/mcp/tools/swap.py, backend/app/services/revenuecat/swap.py, backend/app/schemas/clone.py, backend/tests/test_clone_revenuecat_name.py
release:
---

# BUG 131 - A clone gives RevenueCat the name of the old product

> **TL;DR** — If you clone without typing a name, RevenueCat is asked to create the new product with the name of the old one. RevenueCat documents that names must be unique within an app, so this step may fail after the product exists at Apple. Until fixed, type a name in the clone dialog.

## Symptom

From reading the code and RevenueCat's documentation, not tried. Clone with an empty name and "Update RevenueCat" ticked. Expected: the new product in RevenueCat. Probably actual: the RevenueCat step fails, and "Retry" sends the same name again.

## Root cause

Five places use `new_name or <name of the source>`: `api/v1/clone.py` (three) and `mcp/tools/swap.py` (two). `services/revenuecat/swap.py` falls back to the display name of the old RevenueCat product too. For Apple the cloners use the new product id instead.

## Fix

- Use the new product id when no name is given, in all these places, also for a retry of an older clone without a name.
- Refuse an empty name with a product id over 64 characters, and a product id over 100, in `CloneRequest` and the MCP tools: Apple allows no more. The dialog checks only the first.

## Regression test

With fake clients, through REST, MCP and a retry: without a name RevenueCat gets the new product id; a typed name is sent as typed.
