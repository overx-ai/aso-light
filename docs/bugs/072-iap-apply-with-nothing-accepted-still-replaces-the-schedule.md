---
id: 072
title: "An IAP apply with nothing accepted still replaces the schedule"
status: fixed
priority: p2
created: 2026-12-22
updated: 2026-12-23
source: bug 044 review
repo: aso-light
files: backend/app/services/pricing/sync.py, backend/app/services/asc/pricing.py, backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/app/schemas/pricing.py, backend/tests/test_iap_apply_stale_cache.py
release:
---

# BUG 072 - An IAP apply with nothing accepted still replaces the schedule

> **TL;DR** — Applying in-app purchase prices sent the whole schedule to Apple even if every price was skipped, and made the US the base territory each time. Apple derives the prices you never set from that base. Both are fixed. If you had chosen another base territory in App Store Connect, check it there.

## Symptom

Apply one price that the ±50% band skips, on an IAP with other prices. Expected: no write to Apple. Actual: `set_iap_price` is called with the preserved prices. Also, the base territory sent is the request's `base_territory_code` (default `US`), never the one the IAP has at Apple.

## Root cause

Both apply flows test `if price_entries`, which includes the preserved entries, instead of the accepted ones. Apple's current base territory is never read.

## Fix

- Both apply flows write only if at least one requested price was accepted. The version is still saved, without a base territory.
- `iap_base_territory` (`services/pricing/sync.py`) reads the base territory from `GET /v1/inAppPurchasePriceSchedules/{id}/baseTerritory` right before the write and keeps it. If it cannot be read, nothing is written.
- `base_territory_code` of the apply request has no default any more. It changes the base only if it names a territory with a price. The Pricing page never sends it. A first apply gets the US, or else the first priced territory.
- A territory named twice in one apply request is refused, for subscriptions too.

Not tried against Apple: the endpoint comes from Apple's documentation.

## Regression test

`backend/tests/test_iap_apply_stale_cache.py`, REST and MCP: nothing accepted writes nothing, the base territory is kept, changed on request or kept when the requested one has no price, an unreadable one stops the write, a repeated territory is refused.
