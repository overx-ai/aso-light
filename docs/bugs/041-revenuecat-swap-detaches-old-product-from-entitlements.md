---
id: 041
title: "RevenueCat swap detaches the old product from every entitlement"
status: open
priority: p0
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: backend/app/services/revenuecat/swap.py, backend/app/mcp/consent.py, backend/app/mcp/tools/swap.py, backend/tests/test_revenuecat_swap.py, docs/006-product-swap-ios-integration.md
---

# BUG 041 - RevenueCat swap detaches the old product from every entitlement

> **TL;DR** — `RevenueCatProductSwap.swap` detaches the old product from all entitlements and archives it, even when attaching the new one failed. Subscribers still billing on the old productId lose the entitlement. Keep the old product attached to entitlements; detach it only from packages whose attach succeeded.

## Symptom

A swap with `swap_revenuecat=True` removes the old product from every entitlement (`swap.py:198-217`) and archives it (`:239-248`), with no check on the attach results at `:157-175`. The module docstring says "Existing subscribers keep their entitlement"; the consent text in `app/mcp/consent.py:194-196` says the call "cuts off entitlement access". Reproduce with a fake client whose `attach_products_to_entitlement` raises: the detach still runs.

## Root cause

Step 6 loops over `attached_entitlement_ids` unconditionally; nothing ties a detach to a successful attach, and the entitlement detach is wrong on its own because old-productId subscribers keep paying for months (docs/006).

## Fix

`backend/app/services/revenuecat/swap.py`:

- The detach-from-entitlements step is gone (and so is `detach_old_from_entitlements` in `revenuecat_steps`):
  the new product is added to each entitlement, the old one stays.
- The old product is detached only from packages whose attach succeeded (`repointed_packages`).
- `archive_old_product` runs only when no earlier step recorded an error; otherwise it reports
  `skipped` / `earlier steps failed`.
- A failed `list_packages` for an offering is now recorded as an error instead of being swallowed, so an
  offering that could not be inspected also blocks the archive.

Module docstring, the `swap_subscription_product` consent text and tool description, and docs/006 say the same.

Not verified against RevenueCat: whether it accepts archiving a product that is still attached to an
entitlement. If it refuses, the step reports `failed` and the operation ends `partial`.

## Regression test

`backend/tests/test_revenuecat_swap.py`, fake client: (1) the happy path never calls
`detach_products_from_entitlement`, re-points both packages and archives; (2) a failed package attach
leaves the old product on that package and skips the archive.
