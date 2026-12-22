---
id: 071
title: "Applying IAP prices silently cancels scheduled price changes"
status: open
priority: p1
created: 2026-12-22
updated: 2026-12-22
source: bug 044 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/app/services/asc/pricing.py, backend/app/services/pricing/sync.py, backend/app/schemas/pricing.py, frontend/src/lib/resultToasts.ts, frontend/src/types/index.ts, backend/tests/test_iap_apply_scheduled_changes.py
release:
---

# BUG 071 - Applying IAP prices silently cancels scheduled price changes

> **TL;DR** — Each IAP apply replaces Apple's whole price schedule with undated prices. A future change set in App Store Connect disappears without a message, and a temporary price with an end date becomes permanent.

## Symptom

An IAP has Germany at A now and at B from next month, set in App Store Connect. Apply a new price to France. Expected: Germany still changes next month, or the apply says it would not. Actual: Germany stays at A for good, and the response reports success.

## Root cause

`set_iap_price` sends one undated entry per territory. Since bug 044, `get_iap_price_schedule` returns `start_date` and `end_date`, but the apply uses them only to find the price in effect today.

## Fix

An apply changes only today's price. Entries that start later, and the end date of today's price, are sent back as Apple returned them, also in a territory whose price is changed; the response names those in `notices`.

- Apple documents `startDate` and `endDate` on this request ([InAppPurchasePriceInlineCreate](https://developer.apple.com/documentation/appstoreconnectapi/inapppurchasepriceinlinecreate)). A start date in the past is never sent, because its treatment is not documented.
- Not confirmed on a real IAP. Instead, a schedule with dates is read back after the apply, and changes Apple did not keep are reported.
- A later price in a territory we do not know refuses the apply, as a current one already did.
- REST and MCP share the schedule building and the submit (`IAPApplyBase`, `submit_iap_schedule` in `services/pricing/sync.py`).

## Regression test

`backend/tests/test_iap_apply_scheduled_changes.py`, REST and MCP: an apply to France keeps Germany's scheduled change; an end date is not lost; a change Apple dropped is reported.
