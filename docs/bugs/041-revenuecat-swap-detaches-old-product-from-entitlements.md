---
id: 041
title: "RevenueCat swap detaches the old product from every entitlement"
status: open
priority: p0
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: backend/app/services/revenuecat/swap.py, backend/tests/test_revenuecat_swap.py
---

# BUG 041 - RevenueCat swap detaches the old product from every entitlement

> **TL;DR** — `RevenueCatProductSwap.swap` detaches the old product from all entitlements and archives it, even when attaching the new one failed. Subscribers still billing on the old productId lose the entitlement. Keep the old product attached to entitlements; detach it only from packages whose attach succeeded.

## Symptom

A swap with `swap_revenuecat=True` removes the old product from every entitlement (`swap.py:198-217`) and archives it (`:239-248`), with no check on the attach results at `:157-175`. The module docstring says "Existing subscribers keep their entitlement"; the consent text in `app/mcp/consent.py:194-196` says the call "cuts off entitlement access". Reproduce with a fake client whose `attach_products_to_entitlement` raises: the detach still runs.

## Root cause

Step 6 loops over `attached_entitlement_ids` unconditionally; nothing ties a detach to a successful attach, and the entitlement detach is wrong on its own because old-productId subscribers keep paying for months (docs/006).

## Fix

- Remove the detach-from-entitlements step: both products stay attached to the entitlement.
- Detach the old product from a package only when the attach to that package succeeded.
- Archive the old RevenueCat product only when no step recorded an error.
- Correct the module docstring and the `swap_*` consent text to match.

## Regression test

`backend/tests/test_revenuecat_swap.py` with a fake client: (1) happy path never calls `detach_products_from_entitlement`; (2) a failed package attach leaves the old product on that package and skips the archive.
