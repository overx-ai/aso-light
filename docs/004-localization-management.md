---
status: current
created: 2026-04-26
updated: 2026-12-23
---

# 004 - Localization Management

> **TL;DR** — Subscription and IAP display names and descriptions, pushed straight to
> ASC with no local storage. Apple caps name at 30 chars and description at 55; the
> frontend enforces both before save. For app-level metadata see 006 instead.

**Prerequisites**: [002 - ASC Integration](002-asc-integration.md)
**Related**: [001 - Pricing System](001-pricing-system.md)

## Overview

Manage subscription and IAP display names and descriptions across multiple locales via the App Store Connect API. Localizations are pushed directly to ASC — no local DB storage.

## Apple's Limits

| Field | Max Length |
|-------|-----------|
| Name | 30 characters |
| Description | 55 characters |

The frontend validates these limits before allowing save.

## ASC API Endpoints

### Subscription Localizations (v1)

```
GET  /v1/subscriptions/{id}/subscriptionLocalizations
POST /v1/subscriptionLocalizations
PATCH /v1/subscriptionLocalizations/{id}
```

Standard nested relationship — works on the v1 resource.

### IAP Localizations (v2 only)

```
GET /v2/inAppPurchases/{id}/inAppPurchaseLocalizations?limit=200
POST /v1/inAppPurchaseLocalizations
PATCH /v1/inAppPurchaseLocalizations/{id}
```

**Important**: IAP localizations can only be **listed** via the v2 API, as the paged list above. Do not use `?include=inAppPurchaseLocalizations`: Apple caps included records ([bug 096](bugs/096-iap-texts-beyond-the-first-page-are-missed.md)). The same path under `/v1` does **not** exist. Create and update still use v1 top-level resources.

**File**: `backend/app/services/asc/pricing.py` — `ASCPricingService`

## Backend Architecture

### Service Methods

**File**: `backend/app/services/asc/pricing.py`

| Method | Purpose |
|--------|---------|
| `list_subscription_localizations(sub_id)` | GET v1 nested relationship |
| `create_subscription_localization(sub_id, locale, name, desc)` | POST v1 |
| `update_subscription_localization(loc_id, name, desc)` | PATCH v1 |
| `list_iap_localizations(iap_id)` | GET v2 paged list (see above) |
| `create_iap_localization(iap_id, locale, name, desc)` | POST v1 |
| `update_iap_localization(loc_id, name, desc)` | PATCH v1 |

### API Endpoints

**File**: `backend/app/api/v1/pricing.py`

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/{app_id}/subscriptions/{sub_id}/localizations` | List |
| POST | `/{app_id}/subscriptions/{sub_id}/localizations` | Create single |
| PUT | `/{app_id}/subscriptions/{sub_id}/localizations/{id}` | Update single |
| DELETE | `/{app_id}/subscriptions/{sub_id}/localizations/{id}` | Delete single |
| POST | `/{app_id}/subscriptions/{sub_id}/localizations/bulk` | Bulk sync |
| GET | `/{app_id}/iaps/{iap_id}/localizations` | List |
| POST | `/{app_id}/iaps/{iap_id}/localizations` | Create single |
| PUT | `/{app_id}/iaps/{iap_id}/localizations/{id}` | Update single |
| DELETE | `/{app_id}/iaps/{iap_id}/localizations/{id}` | Delete single |
| POST | `/{app_id}/iaps/{iap_id}/localizations/bulk` | Bulk sync |

### Bulk Sync Logic

**File**: `backend/app/api/v1/pricing.py` — `_bulk_sync_localizations()`

The bulk endpoint compares requested locales against existing ones:
- If locale already exists → PATCH (update name/description)
- If locale is new → POST (create)
- A locale that is not in the request keeps its text; only the single DELETE removes one

Two codes count as one locale only when Apple has a single locale for the language (`th` and `th-TH`). `en-US` and `en-GB`
are separate texts ([bug 093](bugs/093-saving-product-texts-overwrites-sibling-language.md)). A second row for the same
locale is refused, and refusals are listed in `errors`.

Returns `{ created, updated, failed, errors, localizations }`.

### Schemas

**File**: `backend/app/schemas/pricing.py`

| Schema | Fields |
|--------|--------|
| `LocalizationCreate` | locale, name, description |
| `LocalizationUpdate` | name, description |
| `LocalizationResponse` | id, locale, name, description |
| `BulkLocalizationRequest` | localizations: list[LocalizationCreate] |
| `BulkLocalizationResponse` | created, updated, localizations |

## Frontend

### Localizations Tab

**File**: `frontend/src/pages/PricingPage.tsx` — `LocalizationsTab`

Third tab in the Pricing page. Uses a `SegmentedControl` to toggle between subscriptions and IAPs. Same dropdown pattern for selecting subscription group → subscription or IAP.

### LocalizationEditor Component

**File**: `frontend/src/components/pricing/LocalizationEditor.tsx`

Reusable editor for both subscriptions and IAPs:
- Table with locale badge, name input (max 30), description textarea (max 55)
- Validation errors shown inline when limits exceeded
- "Save All" disabled when validation fails
- "Add locale" searchable dropdown (Apple's 50 App Store locales)
- Remove button per row. "Save All" asks first, naming the languages, saves the texts and then deletes each removed one by its id. A language Apple does not delete shows up again, with the reason ([bug 106](bugs/106-removed-product-text-is-not-deleted.md))
- Holds only unsaved edits, over the current server data; a refetch or a refused save keeps them
- **JSON import**: paste array or object format to bulk-fill the table

### JSON Import Formats

Array format:
```json
[
  {"locale": "en-US", "name": "Monthly Premium", "description": "All features, billed monthly."}
]
```

Object format:
```json
{
  "en-US": {"name": "Monthly Premium", "description": "All features, billed monthly."}
}
```

### Hooks

**File**: `frontend/src/lib/hooks.ts`

| Hook | Purpose |
|------|---------|
| `useSubscriptionLocalizations(appId, subId)` | GET list |
| `useIAPLocalizations(appId, iapId)` | GET list |
| `useSaveProductTexts("subscriptions" \| "iaps")` | POST bulk sync, then DELETE per removed language (`lib/productTexts.ts`) |

### Types

**File**: `frontend/src/types/index.ts`

`Localization`, `LocalizationCreate`, `BulkLocalizationResponse`