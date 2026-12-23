---
id: 121
title: "No ±50% check where a subscription's price starts later"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 077 review
repo: aso-light
files: backend/app/services/pricing/sync.py, backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/tests/test_subscription_apply_unsynced.py
release:
---

# BUG 121 - No ±50% check where a subscription's price starts later

> **TL;DR** — In a country whose only yearly price at Apple starts on a later date, an apply sends any new price at once and without the ±50% check. Until fixed, check the amounts for such countries yourself before you apply.

## Symptom

Reproduced with a fake Apple, by REST and MCP. The only price for Germany starts in the future. Apply 99.99 there. Expected: a comparison with the upcoming price, or a refusal. Actual: 99.99 is sent undated, so it can take effect at once, without `force`.

## Root cause

`assert_subscription_prices_synced` reads only prices in effect today. A country with a later price looks like one without any price, and the new price counts as its first.

## Fix

A refusal that says "sync first" does not help, because the sync stores no row before the start date. So:

- Read the schedule once and return the upcoming price for such a country.
- Use it as the current price for the ±50% check, with a reason that names the date.
- `force` still applies it.

## Regression test

In `test_subscription_apply_unsynced.py`: a price far from the upcoming one is skipped with the date in the reason, one near it is applied, and a country without any price works as today.
