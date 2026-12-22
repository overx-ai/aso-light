---
id: 071
title: "Applying IAP prices silently cancels scheduled price changes"
status: fixed
priority: p1
created: 2026-12-22
updated: 2026-12-23
source: bug 044 review
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/app/services/asc/pricing.py, backend/app/services/pricing/sync.py, backend/app/schemas/pricing.py, frontend/src/lib/resultToasts.ts, frontend/src/types/index.ts, backend/tests/test_iap_apply_scheduled_changes.py
release:
---

# BUG 071 - Applying IAP prices silently cancels scheduled price changes

> **TL;DR** — Applying in-app purchase prices cancelled every price change scheduled in App Store Connect, and a temporary price became permanent. An apply now changes only today's price and sends the rest back. It was not tried on a live purchase: after the first apply on one with a scheduled change, check it in App Store Connect.

## Symptom

An IAP has Germany at A now and at B from next month, set in App Store Connect. Apply a new price to France. Expected: Germany still changes next month, or the apply says it would not. Actual: Germany stays at A for good, and the response reports success.

## Root cause

`set_iap_price` sends one undated entry per territory. Since bug 044, `get_iap_price_schedule` returns `start_date` and `end_date`, but the apply uses them only to find the price in effect today.

## Fix

An apply changes only today's price. Entries that start later, and the end date of today's price, are sent back as Apple returned them, also in a territory whose price is changed; the response names those in `notices`.

- Apple documents `startDate` and `endDate` on this request ([InAppPurchasePriceInlineCreate](https://developer.apple.com/documentation/appstoreconnectapi/inapppurchasepriceinlinecreate)). A start date in the past is never sent, because its treatment is not documented.
- Not confirmed on a real IAP. Instead, a schedule with dates is read back once after the apply. Changes Apple does not list yet are named, and an outdated or unreadable answer is reported as "could not be checked". The apply itself still counts.
- Two prices for one territory with the same later start date refuse the apply, like two prices for today.
- A later price in a territory we do not know refuses the apply, as a current one already did.
- REST and MCP share the schedule building and the submit (`IAPApplyBase`, `submit_iap_schedule` in `services/pricing/sync.py`).

## Regression test

`backend/tests/test_iap_apply_scheduled_changes.py`, REST and MCP: an apply to France keeps Germany's scheduled change; an end date is not lost; a change Apple does not list afterwards is reported.
