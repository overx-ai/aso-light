---
id: 073
title: "Reading IAP prices can store a future price as the current one"
status: open
priority: p2
created: 2026-12-22
updated: 2026-12-22
source: bug 044 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/app/services/pricing/sync.py, backend/tests/test_iap_price_read_failures.py
release:
---

# BUG 073 - Reading IAP prices can store a future price as the current one

> **TL;DR** — `GET /iaps/{id}/prices` and its MCP twin store every entry of Apple's schedule, dated or not, so a scheduled future price can show as current in the UI and preview until the next sync or apply.

## Symptom

An IAP has Germany at A now and at B from next month. Open its prices. Expected: A. Actual: whichever entry comes last is stored and shown.

## Root cause

The two read paths kept their own upsert loop when bug 044 moved sync and apply to `services/pricing/sync.py`, which picks the price in effect today.

## Fix

Have both call `sync_iap_prices`. Spec 037 touches the same code; whichever lands first does it.

## Regression test

`backend/tests/test_iap_price_read_failures.py`: a schedule with a current and a future entry returns and stores the current one, in REST and MCP.
