---
id: 100
title: "Cloning an in-app purchase drops its scheduled price changes"
status: open
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 071 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/tests/test_clone_iap_schedule.py
release:
---

# BUG 100 - Cloning an in-app purchase drops its scheduled price changes

> **TL;DR** — A clone or swap of an in-app purchase copies only today's prices. A price change planned for later is missing on the new product, and a temporary price becomes permanent there. The result still says "done". After a clone, check the prices in App Store Connect.

## Symptom

From reading the code, not reproduced. The source has Germany at A now and at B from next month. Clone it. Expected: the same schedule on the new product, or a message. Actual: Germany stays at A, and the step reports "done, N territories".

## Root cause

The `price_schedule` step in `clone.py` builds its entries from the local `IAPPrice` rows. Those hold only the price in effect today, without dates.

## Fix

- Read the source's schedule from Apple and build the entries as an apply does (`IAPApplyBase` in `services/pricing/sync.py`), so dates are kept.
- Fix bug 101 first: price point ids contain the product id, and the later entries need the same translation.
- Name the copied scheduled changes in the step detail, and use the read-back of `submit_iap_schedule`.

## Regression test

`backend/tests/test_clone_iap_schedule.py`: a later change and an end date reach the new product with that product's price point ids.
