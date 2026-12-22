---
id: 062
title: "RevenueCat client request and response shapes do not match the v2 API"
status: fixed
priority: p1
created: 2026-12-02
updated: 2026-12-23
source: bug 041 review
repo: aso-light
files: backend/app/services/revenuecat/client.py, backend/app/services/revenuecat/swap.py, backend/tests/test_revenuecat_client_shapes.py
---

# BUG 062 - RevenueCat client request and response shapes do not match the v2 API

> **TL;DR** — Most RevenueCat writes used an address, method or body that its v2 API does not have, so a swap never finished its RevenueCat half. The client now follows the published document, and live packages move only after Apple approves the new product. Not tested against a live project: watch the first swap in RevenueCat.

## Symptom

Not reproduced against RevenueCat — **reproduce first** (a sandbox project, or RevenueCat's v2 OpenAPI document).

1. `RevenueCatClient.attach_products_to_package` (`client.py`) sends `json={"product_ids": product_ids}`.
   RevenueCat's own MCP server declares the body of the same action as
   `{"products": [{"product_id": str, "eligibility_criteria": "all" | "google_sdk_lt_6" | "google_sdk_ge_6"}]}`,
   both fields required. Expected effect: a 4xx on every package attach, from the swap
   (`attach_to_packages` step → operation `partial`) and from the `revenuecat_attach_products_to_package` tool
   and its REST route.
2. `RevenueCatProductSwap._carries` iterates `holder.get("products") or []` as a list of product dicts.
   `list_entitlements` / `list_packages` ask for `expand=items.products`; v2 list fields are normally
   `{"object": "list", "items": [...]}`, and a package's items are associations (`{"product": {...}, "eligibility_criteria": ...}`),
   not bare products. If so, discovery raises `AttributeError` (a 500) before any mutation, or silently finds no holder.

Since bug 041 a failed package attach leaves the old product on the package, so nothing is lost — the swap just never completes its RevenueCat half.

## Root cause

The client was written without a recorded response, and the only swap test used a fake that returned the shape the code expected. Compared with RevenueCat's published v2 OpenAPI documents, these calls were wrong (full table in `docs/plans/bug-062.md`):

- Package attach, detach and delete went to a path under the offering; attach also sent the wrong body.
- Entitlement and offering updates used `PUT` instead of `POST`; creating an offering sent `is_current`, which only an update takes.
- Lists asked for `items.products` instead of `items.product`, and read the answer as a plain list instead of a list object.
- The next page of every list was requested from `/v2/v2/...`.
- The product search sent a `store_identifier` parameter that does not exist, so a swap could stop at its first call.
- Creating a product sent `non_renewable` instead of `non_renewing_subscription`, and a subscription duration, which is for test store products only.

## Fix

**Checked against the published document, not against a live project.** No call was made to RevenueCat.

- `backend/app/services/revenuecat/client.py`: paths, methods, bodies and `expand` values follow the document. Expanded products leave the client as a plain list with every nested page read, so the swap, the clone preview, the routes, the tools and the web page read what they always expected. Package products also carry `eligibility_criteria`. Lists carry `is_archived`, which the web page reads and the API calls `state`.
- A next page is followed only on RevenueCat's own host, with the original filters and `expand` added back.
- No answer, or one that cannot be read, is `RevenueCatResponseError`, a `RevenueCatAPIError`.
- `create_offering(is_current=True)` creates, then updates. If only the update fails, the result carries `make_current_error` and the web page says so.
- `backend/app/services/revenuecat/swap.py`: everything is read before the first write, and any failed read stops the swap. Holders match by product id only; before, a Google Play product with the same store id made the swap add the App Store product to its package. If several RevenueCat apps hold the old store id and the credential has no `rc_app_id`, the swap stops.

Not known from the document: whether one package may hold two App Store products at once. Attach still runs before detach (bug 041), so if RevenueCat refuses, the old product stays and the operation is `partial`.

**Packages wait for Apple's approval.** With working requests the swap would have moved live packages to a product Apple had not approved, which nobody can buy. `finalize_swap` now reads the new product's state from Apple. Unless it is `APPROVED`, the entitlements gain the new product but both package steps are `skipped`, and the operation is `partial` with a warning. A retry of an operation whose Apple steps all completed runs only the RevenueCat part, because a second clone run writes to the product again (availability, screenshot, an IAP's whole price schedule). The clone window finds the unfinished operation again and offers the retry. `rc_swap_ok` is false while packages wait, when no RevenueCat swap was requested, and when RevenueCat does not know the old product.

Added in review:

- **Access before sale:** packages also stay unless every entitlement with the old product carries the new one, and at least one entitlement carries the new one. Without any entitlement (consumables, for example) they never move by themselves; the operation says so.
- **An approved product is never cloned onto.** Both cloners refuse a target that is past review. A retry then runs only what is safe: the RevenueCat part, or the archive of the old subscription. Any other unfinished step is a 409 that names it.
- An IAP step skipped for missing prices or a missing screenshot file is repairable by a retry again.
- The Apple result is committed before any RevenueCat call. An answer without an `id` is a `RevenueCatResponseError`.
- An archived RevenueCat product with the new store id stops the swap before any write.

## Regression test

`backend/tests/test_revenuecat_client_shapes.py`: the real client against a fake server that answers 404 and 400 for whatever the document does not have. Covers pages and nested pages, the host check, package and entitlement writes, a new current offering, the product search, a non-renewing product, a full swap, and swaps that must write nothing because something could not be read.

`backend/tests/test_swap_waits_for_approval.py`: packages stay as they are while the product is in review, has no state or cannot be read; a retry after the approval moves them without a write at Apple, for a subscription and an IAP; an approved product moves them at once; the MCP checklist while packages wait and when no swap was requested.
