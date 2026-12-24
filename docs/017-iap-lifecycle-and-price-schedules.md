---
status: current
created: 2026-09-22
updated: 2026-12-23
---

# 017 - IAP Lifecycle + Price Schedule Semantics

> **TL;DR** — In-app purchases can now be created, renamed and deleted through REST and MCP, and a
> brand-new IAP is priceable immediately: create → preview → apply, no sync step. Two Apple quirks are
> load-bearing here — a never-priced IAP 404s its price schedule with a body identical to a deleted
> IAP's, and the attribute is spelled `familySharable`, not `familyShareable`.

**Prerequisites**: [002 - ASC Integration](002-asc-integration.md), [001 - Pricing System](001-pricing-system.md)
**Related**: [005 - Subscription Management](005-subscription-management.md) (the subscription-side twin of this doc), [004 - Localization Management](004-localization-management.md), [007 - MCP Integration](007-mcp-integration.md)

## Overview

Subscriptions had a full write lifecycle; IAPs did not. `ASCPricingService.create_iap` existed but was
reachable only from the clone path — there was no REST route, no MCP tool, and no update or delete at
all. The practical consequence: an agent asked to add six consumables had to fall back to typing them
into the App Store Connect web UI by hand.

This doc covers the write paths that closed that gap, and the two Apple behaviours that make the IAP
pricing path differ from the subscription one in ways that are not obvious from the API reference.

## Out of Scope

- Submit-for-review and state transitions — manual in ASC, same as subscriptions ([005](005-subscription-management.md))
- App-level (paid app) price schedules — see [spec 011](specs/011-app-price-schedules.md), deliberately `draft`
- Promotional offers / offer codes

## Write Paths

| Operation | REST | MCP tool | Notes |
|-----------|------|----------|-------|
| Create | `POST /apps/{id}/iaps` | `pricing_create_iap` | Returns a shell — needs a localization and a price before submission |
| Update | `PATCH /apps/{id}/iaps/{iap_id}` | `pricing_update_iap` | `name`, `review_note`, `family_sharable` only |
| Delete | `DELETE /apps/{id}/iaps/{iap_id}` | `pricing_delete_iap` | State-dependent at Apple; refusal surfaced verbatim |
| Delete localization | `DELETE /apps/{id}/iaps/{iap_id}/localizations/{loc_id}` | `pricing_delete_iap_localization` | Membership asserted first — see Ownership below |

**Files**: `backend/app/services/asc/pricing.py` (service), `backend/app/api/v1/pricing.py` (routes),
`backend/app/mcp/tools/pricing.py` (tools), `backend/app/schemas/pricing.py` (`IAPCreate` / `IAPUpdate`).

### Immutables

`productId` and `inAppPurchaseType` are fixed at Apple once the IAP exists. `IAPUpdate` simply has no
field for them — the same technique `SubscriptionUpdate` uses for `productId` / `subscriptionPeriod`,
so the contract is enforced by the schema rather than by a runtime check that can be forgotten.

IAP mutations are **v2-only** (`/v2/inAppPurchases/{id}`), but their localizations are still v1
(`/v1/inAppPurchaseLocalizations/{id}`). Mixing these up produces a confusing 404.

### Family sharing

Apple spells the attribute **`familySharable`** — one `e`. The codebase used `familyShareable` in four
places, so reads were rejected outright (`'familyShareable' is not a valid field name`) and writes were
silently ignored: IAP family sharing had never worked. Confirmed against the live API, where the IAP
resource returns `"familySharable": false`.

It is honoured only on `NON_CONSUMABLE`. Both paths reject it elsewhere rather than dropping it quietly:

- create — `IAPCreate`'s validator, which can see `iap_type` in the request
- update — `_assert_family_sharing_supported`, which reads the locally mirrored `iap_type`. That is
  authoritative precisely *because* the field is immutable, so no ASC round-trip is needed, and the
  check runs before the client is opened so a rejected request costs no `.p8` decrypt.

### Local mirror

`_upsert_iap_row(session, app, iap_data)` in `backend/app/api/v1/pricing.py` is the single copy of the
ASC→DB mirror. Three call sites share it — the REST list, the REST create, and the MCP list — so a
create can no longer leave the IAP invisible locally until the next list call happens to run.

## Price Schedule Semantics

### A never-priced IAP has no schedule at all

`GET /v2/inAppPurchases/{id}/iapPriceSchedule` **404s** when the IAP has never been priced. The body is
byte-identical to the one returned for an IAP that does not exist — verified live:

```
FRESH IAP  404  "There is no resource of type 'inAppPurchasePriceSchedules' with id '6814641893'"
BOGUS ID   404  "There is no resource of type 'inAppPurchasePriceSchedules' with id '9999999999'"
```

So the error text **cannot** distinguish the two cases. `list_iap_schedule_entries` instead probes
`get_iap_detail`: if the IAP answers, there is simply no schedule yet and it returns `[]`; if that probe
404s too, the original error propagates. A stale local row pointing at a deleted IAP therefore still
fails loudly instead of silently reporting "no prices".

### Apply starts from Apple's schedule, not the cache

Apple replaces the **entire** `iapPriceSchedule` on every apply. The apply path therefore re-submits
untouched territories — drop one and a live product silently reverts to auto-equalization.

Every apply reads the schedule once (`refresh_iap_prices_for_apply` in
`backend/app/services/pricing/sync.py`, shared by REST and MCP) and makes the `IAPPrice` rows equal to it:
new and changed prices are stored, rows of territories Apple no longer lists are deleted. The ±50% band, the
preserved territories and the saved price version all use those rows, so a price changed in App Store Connect
since the last sync is kept. After Apple accepts, `store_applied_iap_prices` writes the applied points back.
The sync route and MCP tool use the same mirror (`sync_iap_prices`), and so does reading the prices
(`GET …/iaps/{iap_id}/prices`, `pricing_get_iap_prices`, through `read_iap_prices`). Opening the prices of an IAP is
therefore a sync: it also deletes rows, and two prices in effect for one territory are a 502.

- A failed or incomplete read raises `ASCAPIError`: no row changes and nothing is sent to Apple.
- Only the price in effect today (Apple's Pacific day) is mirrored. A change scheduled for later is not
  stored, but the apply sends it back with its dates, and today's price keeps its end date
  ([bug 071](bugs/071-iap-apply-drops-scheduled-price-changes.md)). This includes the territories being changed: an
  apply changes only today's price. A start date in the past is never sent. Two prices for one territory that apply
  today, or start on the same later day, are refused.
- A schedule with dates is read back once (`submit_iap_schedule`). `notices` in the response names the changes that
  still apply in a changed territory and those Apple does not list yet. A failed read-back is a notice, not an error,
  because Apple has already changed. That Apple honours the dates is documented but not confirmed on a live IAP.
- The base territory stays the one the IAP has at Apple, unless the request names another that has a price
  (`iap_base_territory`). Apple derives the price of every territory without one of its own from it ([bug 072](bugs/072-iap-apply-with-nothing-accepted-still-replaces-the-schedule.md)).
- An apply in which every price is skipped or fails writes nothing. It is still saved as a version.
- A price in a territory missing from our `territories` table cannot be re-submitted, so the apply is refused
  with a 502 that names the code. An explicit sync logs a warning and continues.
- Territories and price points always come from Apple, but the amount of a price point already stored locally
  is reused. With an unchanged cache the read is two calls (175 manual prices); each price point we do not
  know, or hold as 0, adds at least one. An explicit sync reuses nothing, so it is the way to correct a wrong
  local amount, and it still costs at least one throttled call per manual price.

When only one side holds prices, the apply stops:

| Cache | Apple | Meaning | Behaviour |
|-------|-------|---------|-----------|
| empty | has prices | never synced — the user has not seen the prices being replaced | **409 / ToolError**, "Sync IAP prices before applying" |
| empty | no schedule | nothing exists to preserve | **proceed** |
| warm  | has prices | cache refreshed from Apple | proceed |
| warm  | no current price | Apple's answer would drop every stored price | **409 / ToolError**; an explicit sync or a price read accepts it and clears the rows |

The guard uses the same single read. Consulting the DB alone is what produced
the false positive: a freshly created IAP was refused, and the sync it recommended 404'd, so a product
created through the API could never be priced through it.

### No sync needed for a new IAP

The tier ladder is a **global** filesystem cache — `backend/.cache/price_points/{iap,subscription}/{alpha2}.json`,
no app or product in the path — and `compute_price_point_id()` derives any product's price-point ids
from it locally. So `preview` and `apply` work on a brand-new IAP with **no sync of any kind**:

```
pricing_create_iap  →  pricing_preview_iap_prices  →  pricing_apply_iap_prices
```

The `/apps/{id}/iaps/{iap_id}/price-points/sync` URL is misleading: the app and IAP appear only because
Apple's endpoint requires *some* product to quote tiers for, and `fetch_and_cache` strips the product
out before writing. `fetch_and_cache_all` skips territories whose list is younger than 30 days, so
re-running it asks only for the rest and for the 28 countries without an App Store.

`pricing_sync_iap_prices` is the only genuinely per-product sync — it reads *this* product's current
prices, which no sibling can supply.

## Error Signalling

Local guard failures use dedicated exception types in `backend/app/services/asc/errors.py`, never a bare
`ValueError`:

| Exception | Raised by | REST | MCP |
|-----------|-----------|------|-----|
| `ASCRequestInvalidError` | `update_iap` with no fields | 400 | `ToolError` |
| `IAPScheduleUnsyncedError` | `refresh_iap_prices_for_apply` | 409 | `ToolError` |
| `SubscriptionPricesUnsyncedError` | `assert_subscription_prices_synced` ([001](001-pricing-system.md#prices-that-were-never-synced)) | 409 | `ToolError` |
| `ChildResourceNotFoundError` | `assert_iap_localization` | 404 | `ToolError` |

The reason is specific: `json.JSONDecodeError` **is** a `ValueError`, and these service methods parse
Apple's JSON. A caller catching `ValueError` around them would turn a malformed upstream body into a
confident 409 whose detail is a raw Python message — both mislabelled and a violation of the
no-raw-errors rule. `test_local_guards_are_not_valueerror_subclasses` is the tripwire.

Relatedly, `ASCClient` turns a body that is not JSON (a gateway's HTML page) into an `ASCAPIError`, on a
success `ASCAnswerUnreadableError`, so no `JSONDecodeError` gets *past* every `except ASCAPIError`
([002](002-asc-integration.md#error-handling)).

## Ownership

Every route and tool goes through the same chain as the rest of the pricing surface —
`_get_verified_app` → `_get_verified_iap`, and `resolve_app` for MCP. The delete-localization path
additionally calls `assert_iap_localization` before deleting by bare child id: without it, a caller who
owns app A could remove a localization belonging to app B. That is the shape of the cross-app IDOR in
[014](014-reviews-module-security-findings.md).

`test_every_route_using_a_membership_guard_maps_it_to_404` asserts that every pricing route calling a
membership guard also translates it, so a fired guard can never escape as a 500.

## MCP Coverage

This work also closed the last gaps between the REST surface and the tool surface (187 tools total —
see [007](007-mcp-integration.md)):

| Tool | Why it matters |
|------|----------------|
| `pricing_create_iap` / `_update_iap` / `_delete_iap` / `_delete_iap_localization` | The lifecycle above |
| `clone_list_operations` / `clone_get_operation` / `clone_retry_operation` | `swap_iap` and `swap_subscription_product` start long multi-step operations; without these an agent starts a swap and goes blind, with no way to read per-step status or resume a partial failure |
| `growth_recommendations` | Exposes the Growth advisor ([012](012-growth-recommendations.md)) |

The two deletes are in `DESTRUCTIVE` (consent-gated); the three status reads are `READ_ONLY` so plan
mode does not prompt. `clone_retry_operation` is deliberately ungated — it resumes an operation the
user already consented to.

## Testing

| File | Covers |
|------|--------|
| `backend/tests/test_iap_lifecycle.py` | Immutability contract, empty-PATCH refusal, `familySharable` spelling, the 404 probe's three branches, IDOR guard, guard-to-404 mapping |
| `backend/tests/test_pricing_fixes.py` | Apply refuses when Apple holds unsynced prices; apply proceeds on a never-priced IAP; preserve loop keeps untouched territories |
| `backend/tests/test_iap_apply_stale_cache.py` | Apply keeps live prices over cached ones, sync deletes dropped territories, write-back, failed and incomplete reads (REST and MCP), apply looks up only unknown amounts |
| `backend/tests/test_iap_price_read.py` | A price read shows and stores only today's prices, a failed read changes no row (REST and MCP), both syncs run without a request |
| `backend/tests/test_consent.py` | The two deletes are gated; the three status reads are annotated read-only |

Verified end to end against the live account: create → sync (0 prices) → preview (204 territories) →
apply 3 → apply 1 with the other 2 preserved → wipe local cache → 409 → sync → apply → delete.
