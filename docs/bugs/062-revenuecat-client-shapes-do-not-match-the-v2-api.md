---
id: 062
title: "RevenueCat client request and response shapes do not match the v2 API"
status: open
priority: p1
created: 2026-12-02
updated: 2026-12-02
source: bug 041 review
repo: aso-light
files: backend/app/services/revenuecat/client.py, backend/app/services/revenuecat/swap.py, backend/tests/test_revenuecat_client_shapes.py
---

# BUG 062 - RevenueCat client request and response shapes do not match the v2 API

> **TL;DR** — `attach_products_to_package` posts `{"product_ids": [...]}`; RevenueCat's v2 API wants `{"products": [{"product_id", "eligibility_criteria"}]}`, so the swap's package re-point is most likely rejected every time. The swap also reads expanded `products` as a plain list, which v2 probably returns as `{"items": [...]}`. Confirm both against a sandbox project first, then fix the client.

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

To confirm. The client was written without a recorded response fixture; `tests/test_revenuecat_swap.py` uses a fake that returns the shape the code expects.

## Fix

After confirming the shapes: send the association body from `attach_products_to_package` (`eligibility_criteria: "all"`), and normalise expanded `products` to a list of product dicts in one place in `client.py` so `swap.py` and the REST/MCP readers share it.

## Regression test

`backend/tests/test_revenuecat_client_shapes.py`: the attach request body, and `_carries` against a recorded v2 entitlement and package payload.
