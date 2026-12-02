---
id: 041
title: "RevenueCat swap detaches the old product from every entitlement"
status: fixed
priority: p0
created: 2026-12-02
updated: 2026-12-02
source: review 2026-12-02
repo: aso-light
files: backend/app/services/revenuecat/swap.py, backend/app/mcp/consent.py, backend/app/mcp/tools/swap.py, backend/tests/test_revenuecat_swap.py, docs/006-product-swap-ios-integration.md
---

# BUG 041 - RevenueCat swap detaches the old product from every entitlement

> **TL;DR** — `RevenueCatProductSwap.swap` detached the old product from every entitlement and archived it, even when attaching the new one failed, so subscribers billing on the old productId lost access. The swap now keeps the old product on entitlements, detaches it only from packages that carry the new one, and never archives it in RevenueCat. Nothing to do.

## Symptom

A swap with `swap_revenuecat=True` removes the old product from every entitlement (`swap.py:198-217`) and archives it (`:239-248`), with no check on the attach results at `:157-175`. The module docstring says "Existing subscribers keep their entitlement"; the consent text in `app/mcp/consent.py:194-196` says the call "cuts off entitlement access". Reproduce with a fake client whose `attach_products_to_entitlement` raises: the detach still runs.

## Root cause

Step 6 loops over `attached_entitlement_ids` unconditionally; nothing ties a detach to a successful attach, and the entitlement detach is wrong on its own because old-productId subscribers keep paying for months (docs/006).

## Fix

`backend/app/services/revenuecat/swap.py`:

- The detach-from-entitlements step is gone (and so is `detach_old_from_entitlements` in `revenuecat_steps`):
  the new product is added to each entitlement, the old one stays.
- The old product is detached only from packages whose attach succeeded (`repointed_packages`).
- `archive_old_product` no longer calls RevenueCat; it always reports `skipped` with
  "left active: existing subscribers still bill on it; archive it by hand once none remain".
  Whether RevenueCat keeps granting an entitlement for an archived product could not be verified,
  and the old product is what maps renewals to the entitlement.
- A holder that already carries the new product is not attached again, so a retry after a partial run
  does not depend on RevenueCat accepting a repeated attach (step totals count only what is still missing).
- A failed `list_packages` for an offering is now recorded as an error instead of being swallowed.

Module docstring, both swap consent texts (`swap_iap` no longer claims an Apple-side archive), the tool
descriptions, the failed-RC checklist line and docs/006 + 007 say the same.

Out of scope, filed as bug 062: the RevenueCat client's package-attach request body and its
expanded-`products` response shape do not match RevenueCat's v2 API.

## Regression test

`backend/tests/test_revenuecat_swap.py`, fake client: (1) the happy path never calls
`detach_products_from_entitlement` or `archive_product` and re-points both packages; (2) a failed package
attach leaves the old product on that package; (3) a retry after a failed package detach finishes with
that one detach, against a fake that rejects a repeated attach.
