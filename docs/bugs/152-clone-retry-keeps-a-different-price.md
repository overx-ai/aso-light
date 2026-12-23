---
id: 152
title: "A clone retry keeps a different price on the new product and still reports success"
status: fixed
priority: p2
created: 2026-12-23
updated: 2026-12-23
source: bug 066 review
repo: aso-light
files: backend/app/services/asc/clone.py, backend/tests/test_clone_price_source.py
release:
---

# BUG 152 - A clone retry keeps a different price on the new product and still reports success

> **TL;DR** — A retry of a subscription clone skipped every country that already had a price on the new product, whatever the amount, and could take the old product off sale. A different amount is now named, and the old product stays on sale. If you changed prices on purpose, clone to the same product id again without prices, in the web window or by REST ([doc 006](../006-product-swap-ios-integration.md)).

## Symptom

Reproduced in the test. A clone made before [bug 066](066-clone-copies-prices-from-a-partial-or-stale-local-cache.md) copied an old price from the local copy and ended `partial` for another reason. Retry it with `auto_archive`. Expected: the different price is reported and the old product stays on sale. Actual: the country counts as copied, the step is `done`, and the old product goes off sale.

## Root cause

`SubscriptionCloner._copy_prices` asks only whether the target has a price in a country, not which one.

## Fix

- `_copy_prices` reads the new product's prices with their amounts and compares them with the old product's. A country with another amount does not count as copied, so the clone is `partial` and the archive waits. This includes a price that you added by hand because the old one starts later; its date is not compared.
- One error names up to five such countries with both amounts and counts the rest. Nothing is overwritten, because the new price can be intended.
- For intended prices the error names the way to finish: clone to the same `productId` again with `price_schedule=false`, by the web window or REST. The MCP swap tools cannot leave prices out. Parts the new product already has are turned off too, because a clone that copies anything is refused once Apple has approved the product.
- Not covered: a planned change on either product is not compared where a price is in effect today, nor is a later price on the new product where the old one has a price today.

If the prices of the new product cannot be read, the step fails and nothing is sent. Before, the copy went on and could have sent the old amounts over intended ones.

## Regression test

`backend/tests/test_clone_price_source.py`: another amount in one country ends `partial`, names the country and both amounts, sends only the missing price and leaves the source on sale. The same goes for another amount where the old price starts later. A price that only starts later on the new product does not count as today's. If the prices of either product cannot be read, no price is sent.
