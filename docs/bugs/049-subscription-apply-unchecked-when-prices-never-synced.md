---
id: 049
title: "Subscription price apply skips the safety band when prices were never synced"
status: open
priority: p1
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/tests/test_subscription_apply_unsynced.py
---

# BUG 049 - Subscription price apply skips the safety band when prices were never synced

> **TL;DR** — Subscription apply builds current prices from the DB cache only; with an empty cache every territory has `current_price=None`, which the ±50% band treats as "apply". IAP has a guard for this case, subscriptions do not.

## Symptom

`api/v1/pricing.py:852-866` reads cached prices; `safety.py:70` returns None for a missing price. Apply to a subscription imported by app sync but never price-synced: nothing is skipped.

## Root cause

No subscription-side equivalent of `_assert_iap_schedule_replaceable`.

## Fix

When the local price cache for the subscription is empty, probe Apple once; if Apple holds prices, refuse with `IAPScheduleUnsyncedError`-style 409 "sync prices first" (dedicated exception, shared by REST and MCP). A subscription with no prices at Apple applies as today.

## Regression test

`backend/tests/test_subscription_apply_unsynced.py`: empty cache + Apple has prices → 409 and no price POST; empty cache + Apple has none → applies.
