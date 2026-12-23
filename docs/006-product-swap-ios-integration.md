---
status: current
created: 2026-05-09
updated: 2026-12-24
---

# 006 — Product Swap & iOS Integration

> **TL;DR** — What the iOS app must change when a productId is swapped. Using RevenueCat
> offerings: usually nothing. Using hardcoded productIds or direct StoreKit: ship a new
> version. Either way, entitlement checks must accept old and new ids during the
> transition window.

What the iOS app must change when a subscription or IAP `productId` is swapped
in App Store Connect via this tool.

> **In one line:** if the iOS app uses RevenueCat **offerings** (recommended),
> usually nothing. If the iOS app uses RevenueCat **hardcoded productIds** or
> **direct StoreKit**, you must ship a new app version with the new productId.

This doc is the source of truth. The MCP tool `swap.subscription_product`
(and `swap.iap`) returns a *tailored subset* of this guidance computed from
the actual swap outcome.

---

## 1. What a "swap" is

`productId` and `subscriptionPeriod` are immutable in App Store Connect after
a product is created. The only path to change either is:

1. Create a new product with the new `productId` in the **same** subscription
   group (for subscriptions) or under the same app (for IAPs).
2. Copy localizations, price schedule, current and future intro offers, and the review screenshot
   from the old to the new product.
3. Archive the old product so new acquisitions stop while existing
   subscribers keep billing.
4. Add the new `productId` to the RevenueCat entitlements that hold the old
   one.
5. Once Apple has approved the new product, re-point offering packages from the
   old `productId` to the new one.

The clone subsystem (`POST /apps/{app_id}/subscriptions/{sub_id}/clone` with
`auto_archive=true`, `swap_revenuecat=true`, or the `swap_subscription_product`
MCP tool) does steps 1–4 in a single operation, and step 5 too if the new product
is already approved. `auto_archive` and `swap_revenuecat` both default to `false`
on the REST body and the MCP tools. In the web window, archiving is off by default
and "Update RevenueCat" is **on**.

**Packages wait for Apple's approval.** A new product cannot be bought until Apple
approves it, and submitting it is manual. The operation reads the new product's
state from Apple; anything but `APPROVED`, or a failed read, leaves every package
as it is. `attach_to_packages` and `detach_old_from_packages` are then `skipped`
with the number of waiting packages, and the operation is `partial`. Submit the
new product, and after the approval retry the operation: `clone_retry_operation`,
or reopen the clone window on the old product and open the unfinished operation.
A retry of an operation whose App Store Connect steps all completed writes nothing
at Apple. If only the archive failed, the retry runs just the archive, before and after
the approval. A retry after any other failed App Store Connect step runs the clone again, but
never onto a product that is approved by then: only the archive of the old
subscription can still run. Any other unfinished step gives a 409 that names it, and
has to be finished in App Store Connect. The exception is the price or screenshot step of
an IAP: Apple approves none without them, so they were added by hand. The retry marks the
step `skipped` and finishes RevenueCat. Compare the prices of both products yourself.

**One run at a time.** While a clone onto a `productId` runs, a second one, a retry included, is
refused (409). A clone that breaks off with an error, or whose request is cancelled, is `failed`
with the reason and can be retried at once. If the server died, its operation stays `running`:
retry it 2 hours later.

**The new `productId` must be free.** If a product with that id already exists, the clone
continues on it only when an earlier run of the same clone made it (the operation stores
Apple's id as soon as the product exists). Any other product is left alone and the operation
is `failed`; choose another id.

**Packages also need an entitlement.** They move only if every entitlement that holds
the old product also holds the new one, and at least one holds the new one. Otherwise
buyers could pay without getting access. An app without entitlements (consumables, for
example) has to move its packages by hand, once it accepts the new `productId`.

With `auto_archive` the old product goes off sale at once, before the new one is
approved, so new customers can buy neither until the approval.

The archive runs only after a complete clone. If any earlier step failed
(availability, localizations, prices, intro offers, review screenshot), the
`archive_source` step is `skipped` with detail `earlier steps failed`, the
operation is `partial`, and the old product stays on sale. Fix the cause and
call `clone_retry_operation`; a retry that completes archives the source. The
prices are read from Apple, so no price sync is needed first. For a subscription, a
country whose first price starts later is named and not copied: add that price to
the new product in App Store Connect, then retry. A country where the new product already
has another price is named with both amounts and left alone ([bug 152](bugs/152-clone-retry-keeps-a-different-price.md)).
If that price is intended and no other price error is listed, clone to the same `productId`
again with prices off (`price_schedule=false`). Turn off every other part the new product
already has too: once Apple has approved it, a clone that copies anything is refused. Set the
archive and RevenueCat options as before; the web window starts with the archive off. The MCP
swap tools cannot leave prices out, so use the web window or REST. If the prices of either
product cannot be read, the step fails and no price is sent: retry later. If Apple stops answering while a subscription's
prices or introductory offers are copied, that step stops and names the countries not tried
([bug 154](bugs/154-price-writes-keep-trying-during-an-outage.md)): retry later. If every retry stops at the same country,
add its price or offer to the new product in App Store Connect, then retry. An IAP is copied with its planned
changes and base territory ([bug 087](bugs/087-iap-clone-without-prices-reports-success.md)). If the new
IAP already has prices and they differ, none is changed and the countries are named: correct them, or leave
intended ones, finish the other failed steps and retry after the approval ([bug 156](bugs/156-iap-clone-retry-replaces-prices-set-by-hand.md)).

An introductory offer whose country Apple does not name is reported and not copied. If a
retry says the same, add the offers the new product lacks in App Store Connect. Then clone
to the same `productId` again with introductory offers off (`intro_offers=false`); once Apple
has approved the new product, turn off everything else to copy too. Keep the archive and
RevenueCat options as they were. The MCP swap tools cannot leave offers out, so use the web
window or REST ([bug 103](bugs/103-clone-sends-free-trial-without-its-country.md)).

A subscription that also sells the monthly plan with a 12-month commitment is not
archived either, because a clone does not copy that plan. The result has a skipped
`monthly_plan` step and a warning, and the operation is `partial`. Create the plan and
its offers on the new product in App Store Connect, in every country where the old one
sells it, then call `clone_retry_operation`. It runs only the archive and the RevenueCat
part. If countries are still missing, the old product stays on sale and the result names
up to five of them ([bug 119](bugs/119-archive-checks-the-monthly-plan-by-price-only.md)).
If the old product still sells the plan after the archive, `archive_source` is `failed`:
take that plan off sale in App Store Connect, then retry. Create the plan before Apple approves the
new product, because the RevenueCat packages move after the approval with or without
the plan.

RevenueCat follows the same rule: after any failed App Store Connect step the
operation records one RevenueCat step, `swap` / `skipped`, and nothing changes in
RevenueCat. A retry that completes the clone runs the RevenueCat swap. If RevenueCat
was disconnected since, or its saved key cannot be read, the retry stays `partial` and
says so ([bug 089](bugs/089-swap-retry-hides-a-missing-revenuecat-key.md)).

The **subscription group is preserved** by the swap — that's the key invariant
the iOS-side guidance below depends on. Group identity is what RevenueCat's
offerings are pinned to, what Family Sharing eligibility is scoped to, and
what Apple uses to enforce "one intro offer per group lifetime."

---

## 2. What the backend has already done for you

After a finished swap (`status == "done"`; `partial` means a retry is still needed):

- New subscription/IAP exists in App Store Connect with the new `productId`,
  in the same subscription group, with localizations / prices / intro offers /
  review screenshot copied from the source.
- With `auto_archive`, the old subscription is archived. Existing subscribers keep
  billing on it until they cancel or their renewal lapses; new acquisitions are
  blocked. Apple has no API to archive an IAP, so an old IAP stays live.
- If RevenueCat was configured (`swap_revenuecat=true` and an RC credential
  exists on the app):
  - Every entitlement that referenced the old `productId` now references the
    new one **as well** — the old product is never detached from an entitlement,
    because subscribers keep billing on it.
  - Every offering package that referenced the old `productId` now references
    the new one instead. **Offering identifiers and package identifiers are unchanged.**
    A package whose attach failed keeps the old product.
  - The old RC product is left active: it is what maps existing subscribers'
    renewals to their entitlement. `archive_old_product` always reports `skipped`;
    archive it by hand (`revenuecat_archive_product`) once nobody bills on it.
  - A retry skips holders that already carry the new product, so
    `attach_to_entitlements` / `attach_to_packages` can report `0/0 done`.
  - Every entitlement and package is read before anything is written. If one cannot be
    read, or the old `productId` exists in several RevenueCat apps and the credential
    has no `rc_app_id`, or the new `productId` exists only as an archived RevenueCat
    product, the swap stops with nothing changed.
  - RevenueCat's document does not say whether one package may hold two App Store
    products at once, which the swap needs for a moment. If RevenueCat refuses, the
    package keeps the old product and the operation is `partial`.

There is no manual ASC step required — except the existing convention that
**submission for review is not automated** and remains a manual step in the
ASC UI.

---

## 3. Decision tree — does iOS need a code change?

Find the path that matches your iOS app's purchase code. **Most modern apps
are Path 1.** If your app spans multiple paths (e.g. subscriptions via RC,
IAPs via direct StoreKit), apply each path to its respective product type.

### Path 1 — RevenueCat + offerings (recommended)

You read products from the offering, not by hardcoded id:

```swift
// Swift / RevenueCat 5.x
let offerings = try await Purchases.shared.offerings()
guard let current = offerings.current else { return }
for package in current.availablePackages {
    // package.identifier is stable; package.storeProduct.productIdentifier is new after swap
    print(package.storeProduct.productIdentifier)
}
```

✅ **No iOS code change required.**

The package identifier (`$rc_monthly`, `pro_annual`, etc.) is unchanged. Only
the underlying `storeProduct.productIdentifier` changes — and your code
doesn't depend on it.

What to do:
- Confirm the next offerings fetch returns the new `productId` on the same
  package id. RC caches offerings client-side; force a refresh via
  `Purchases.shared.invalidateCustomerInfoCache()` and re-fetch in development
  to verify.
- Sandbox-test a purchase end-to-end with a fresh sandbox tester.

### Path 2 — RevenueCat + hardcoded productIds

You ask RC for products by store identifier directly:

```swift
let products = try await Purchases.shared.products(["com.app.pro_monthly"])
```

❌ **iOS code change + new app release required.**

What to do:
- Replace every hardcoded `productId` string with the new one.
- Ship a new app build through App Store review.
- The old build keeps showing the old product, which is archived: existing
  users can still purchase that product (Apple keeps archived subs purchasable
  for users who already have them in their purchase history) but new users
  cannot. That's typically acceptable, but plan a forced-update if you need
  to cut off the old productId entirely.
- **Strongly consider migrating to Path 1 in this same release.** Path 1
  immunizes you from future swaps.

### Path 3 — Direct StoreKit (no RevenueCat)

You use StoreKit 2 (or StoreKit 1) directly:

```swift
// StoreKit 2
let products = try await Product.products(for: ["com.app.pro_monthly"])
```

❌ **iOS code change + new app release required.**

What to do:
- Replace every hardcoded `productId` in `Product.products(for: [...])` /
  `SKProductsRequest.productIdentifiers`.
- Ship a new app build.
- **Server-side receipt validation** must accept BOTH old and new productIds
  as granting the same entitlement during the transition window — see §4.

---

## 4. The transition window (this is the part that bites)

> Archival ≠ revocation. Both productIds are alive in the wild, possibly for
> months.

Existing subscribers continue billing on the old `productId` until they
cancel or their renewal lapses. For an annual sub with low churn, that can be
a **multi-year tail**. For a monthly sub, expect weeks to months.

Concretely, that means:

- Apple `App Store Server Notifications` / receipt validation will keep
  emitting events with the **old** `productId` for existing subscribers until
  they churn. New subscriptions emit events with the **new** `productId`.
- Your entitlement check must treat old and new `productId` as
  *interchangeable* — both grant "Pro." Add the new id additively. **Do not
  remove the old id** until you can prove no live receipts reference it (a
  good signal: zero `RENEWAL` events for old id over a full billing cycle
  beyond the longest renewal period).

If you use **RevenueCat entitlements**, this is automatic — both productIds
are attached to the same entitlement after the swap, so RC resolves both to
the same `isActive` state on `customerInfo`.

If you **roll your own** receipt validation, change the productId set:

```python
# server-side, BEFORE the swap
PRO_PRODUCT_IDS = {"com.app.pro_monthly", "com.app.pro_annual"}

# AFTER the swap — additive only
PRO_PRODUCT_IDS = {
    "com.app.pro_monthly", "com.app.pro_monthly.v2",
    "com.app.pro_annual",  "com.app.pro_annual.v2",
}
```

Also update analytics / churn dashboards so they don't double-count or miss
either id.

---

## 5. What the swap preserves (so you don't have to re-test it)

Because the new product is in the **same subscription group**, all of these
group-level invariants continue to work without any iOS or backend change:

- **Upgrade / downgrade paths** within the group (e.g. monthly → annual).
- **Family Sharing** eligibility.
- **Free trial / intro-offer eligibility per Apple's rules**: an Apple ID is
  granted *one intro offer per subscription group, lifetime.* If a user
  consumed the intro on the old `productId`, they cannot consume another on
  the new `productId` in the same group. This is automatic; you do not need
  to track it.

---

## 6. Verification checklist (do all of these)

1. **App Store Connect UI**
   - New product is `READY_FOR_REVIEW` (or `APPROVED` once submitted).
   - Old product is `DEVELOPER_REMOVED_FROM_SALE` / archived.
   - Intro offers: ended ones are not copied, and offers for the monthly plan have to be
     created by hand (the `intro_offers` step names their territories)
   - Localizations, price schedule, and the other intro offers on the new product match
     the source. (The MCP `swap_*` tool's response `asc_steps` field shows
     each step's status.)
2. **RevenueCat dashboard** (if RC is wired)
   - Every entitlement that referenced the old product references both products.
   - Every offering package points at the new product (only after the approval and
     the retry).
   - The old product is still active in RC and attached to no package.
   - The MCP tool's `revenuecat_steps` field confirms each of these.
3. **Sandbox**
   - A fresh sandbox tester can buy through the offering / new productId.
   - The entitlement activates on device.
   - For Path 1, test that the *unchanged* iOS build picks up the new product
     on offerings refresh.
4. **Production analytics** (over the days following the swap)
   - Existing renewal events arrive against the **old** productId (expected).
   - New purchase events arrive against the **new** productId.
   - Total active-subscriber count is conserved across the transition.

---

## 7. Receipt-validation cheatsheet

Minimal server-side example (Python, your backend):

```python
PRO_IDS = {"com.app.pro_monthly", "com.app.pro_annual"}

def grants_pro(product_id: str) -> bool:
    return product_id in PRO_IDS

# After a swap, change ONLY this set, additively:
PRO_IDS = {
    "com.app.pro_monthly", "com.app.pro_monthly.v2",
    "com.app.pro_annual",  "com.app.pro_annual.v2",
}
```

Equivalent on iOS (StoreKit 2, when verifying transactions client-side):

```swift
private static let proIDs: Set<String> = [
    "com.app.pro_monthly", "com.app.pro_monthly.v2",
    "com.app.pro_annual",  "com.app.pro_annual.v2",
]

for await result in Transaction.currentEntitlements {
    guard case .verified(let tx) = result, Self.proIDs.contains(tx.productID) else {
        continue
    }
    // grant Pro
}
```

For RevenueCat, no equivalent change is needed — entitlement names are stable
across the swap.

---

## 8. Rollback

Once `auto_archive=true` has run, the old product is archived. ASC supports
un-archiving but it's disruptive (and the new product is now live). Prefer
**rolling forward**: swap again to a third `productId` if the second one was
wrong. The MCP tool `swap_suggest_new_product_id` produces the next versioned
id (`x.v2 → x.v3`).

If RC step failed (`revenuecat_steps` shows errors) but ASC step succeeded:
retry the operation (`POST /apps/{app_id}/clone-operations/{op_id}/retry` or
the `clone_retry_operation` tool) — it only finishes what is missing. To fix it
by hand instead, and only once Apple has approved the new product, attach the new
productId to the entitlements + packages that hold the old one, then detach the old one **from the packages only**. Never
detach the old productId from an entitlement: existing subscribers bill on it.

---

## See also

- [005-subscription-management.md](005-subscription-management.md) — the
  underlying subscription/group/intro-offer write paths
- [007-mcp-integration.md](007-mcp-integration.md) — the MCP server, tool
  reference, and PAT lifecycle
- `backend/app/services/asc/clone.py` — `SubscriptionCloner` / `IAPCloner`
- `backend/app/services/revenuecat/swap.py` — `RevenueCatProductSwap`
- `backend/app/mcp/tools/swap.py` — the MCP swap tools and the `_ios_checklist`
  function that produces the tailored subset of this doc at swap time