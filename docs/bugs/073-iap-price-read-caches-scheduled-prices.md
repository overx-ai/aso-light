---
id: 073
title: "Reading IAP prices can store a future price as the current one"
status: fixed
priority: p2
created: 2026-12-22
updated: 2026-12-23
source: bug 044 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/app/services/pricing/sync.py, backend/tests/test_iap_price_read_failures.py
release:
---

# BUG 073 - Reading IAP prices can store a future price as the current one

> **TL;DR** — Opening the prices of an in-app purchase stored every entry of Apple's schedule, so a price planned for later could show as today's. The read now stores and shows only the prices in effect today, like a sync.

## Symptom

An IAP has Germany at A now and at B from next month. Open its prices. Expected: A. Actual: whichever entry comes last is stored and shown.

## Root cause

The two read paths kept their own upsert loop when bug 044 moved sync and apply to `services/pricing/sync.py`, which picks the price in effect today.

## Fix

`GET /iaps/{id}/prices` and `pricing_get_iap_prices` call `read_iap_prices`, which shares the reading with `sync_iap_prices`. A read
therefore also deletes the rows of territories that Apple no longer lists, and the MCP tool is no longer marked read-only.

## Regression test

`tests/test_iap_price_read.py::test_a_scheduled_price_is_neither_shown_nor_stored`, for REST and MCP.
