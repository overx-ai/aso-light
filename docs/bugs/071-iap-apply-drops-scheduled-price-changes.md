---
id: 071
title: "Applying IAP prices silently cancels scheduled price changes"
status: open
priority: p1
created: 2026-12-22
updated: 2026-12-22
source: bug 044 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/app/services/asc/pricing.py, backend/app/services/pricing/sync.py, backend/tests/test_iap_apply_scheduled_changes.py
release:
---

# BUG 071 - Applying IAP prices silently cancels scheduled price changes

> **TL;DR** — Each IAP apply replaces Apple's whole price schedule with undated prices. A future change set in App Store Connect disappears without a message, and a temporary price with an end date becomes permanent.

## Symptom

An IAP has Germany at A now and at B from next month, set in App Store Connect. Apply a new price to France. Expected: Germany still changes next month, or the apply says it would not. Actual: Germany stays at A for good, and the response reports success.

## Root cause

`set_iap_price` sends one undated entry per territory. Since bug 044, `get_iap_price_schedule` returns `start_date` and `end_date`, but the apply uses them only to find the price in effect today.

## Fix

Re-submit the dated entries of untouched territories with their dates. First confirm on a real IAP that Apple accepts them in `inAppPurchasePriceSchedules` and how it treats start dates in the past. If it does not, refuse the apply and name the territories and dates, with an explicit override.

## Regression test

`backend/tests/test_iap_apply_scheduled_changes.py`, REST and MCP: an apply to France keeps Germany's scheduled change (or is refused, naming it); an end date is not lost.
