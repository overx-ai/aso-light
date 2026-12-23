---
id: 154
title: "Applying or cloning subscription prices keeps trying every country during an Apple outage"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 079
repo: aso-light
files: backend/app/api/v1/pricing.py, backend/app/mcp/tools/pricing.py, backend/app/services/asc/clone.py, backend/tests/test_price_apply_outage.py
release:
---

# BUG 154 - Applying or cloning subscription prices keeps trying every country during an Apple outage

> **TL;DR** — If Apple cannot be reached while subscription prices are applied, each remaining country is tried with all its retries, about half a minute each. With 175 countries the page can hang for over an hour. Until fixed: reload the page, sync the prices and check which ones arrived.

## Symptom

From reading the code, not reproduced. Apply prices for 175 countries while connections to Apple fail. Expected: the apply stops soon and names the countries not tried. Actual: one country after the other goes through six attempts.

## Root cause

The loops around `create_subscription_price` in `api/v1/pricing.py`, `mcp/tools/pricing.py` and `SubscriptionCloner._copy_prices` have no stop. Each loop can also read price points from Apple first: REST and MCP when the tiers are not cached (`fetch_and_cache`, whose error a broad `except Exception` hides), the clone for every country. The clone's introductory offer loop has no stop either. The free trials got one with [bug 079](079-free-trial-apply-keeps-trying-in-an-outage.md).

## Fix

Stop after a failure that `is_outage` (`services/asc/errors.py`) recognises, except a single 5xx on the POST, which the client does not retry (the clone sends it once more after a second). Cover the price point reads and the clone's introductory offers too. Report the remaining countries as failed with a "not tried" text, and save the version as today. The same decision exists in `pricing/intro_offers.py`; share it.

## Regression test

REST and MCP: no answer on the second country stops the apply, the rest are named, the first stays applied. One 5xx does not stop it. The clone ends `partial`.
