---
status: current
created: 2026-04-26
updated: 2026-12-22
---

# 001 - Pricing System

> **TL;DR** — How a suggested price is computed and applied: index or FX rate to VAT to
> currency rounding to the nearest Apple price point, with a +/-50% safety band on
> apply. Covers presets, the filesystem tier cache, manual pins, and export/import. Read
> before touching any pricing path.

**Prerequisites**: [000 - Architecture](000-architecture.md)

## Overview

The pricing system is the core feature of ASO-Light. It reads current App Store prices via the ASC API, calculates suggested prices using economic indices or live exchange rates, and applies bulk price changes across all 175+ territories.

## Price Calculation Pipeline

```
User selects:                        Pipeline:
  - Index type (Exchange Rate,       → PriceCalculator.calculate()
    PPP, BigMac, Netflix…)              OR FX conversion via api.overx.ai
  - Base price ($9.99 USD)           → apply_vat() (optional)
  - Base territory (US)              → apply_currency_rounding() (smart)
  - VAT toggle (on/off)                OR apply_charming() (.99/.95)
  - Charming mode (Smart/None/.99)   → nearest Apple price point
                                     → Preview result
```

### PriceCalculator ABC

**File**: `backend/app/services/pricing/calculator.py`

All calculators implement:
```python
def calculate(self, base_price: Decimal, index_value: Decimal, base_index_value: Decimal) -> Decimal
```

| Calculator | File | Formula |
|-----------|------|---------|
| **Exchange Rate** | `exchange_rate.py` | `base_price × exchange_rate` (live FX from api.overx.ai) |
| PPP | `ppp.py` | `base_price × (territory_ppp / base_ppp)` |
| Big Mac | `bigmac.py` | `base_price × (territory_bigmac / base_bigmac)` |
| Netflix | `netflix.py` | `base_price × (territory_netflix / base_netflix)` |
| Spotify | `spotify.py` | `base_price × (territory_spotify / base_spotify)` |
| Fixed Payout | `fixed_payout.py` | `target_payout / (1 - commission_rate)` |

PPP, BigMac, Netflix, Spotify, and Exchange Rate all inherit `ProportionalCalculator` (DRY shared base).

**File**: `backend/app/services/pricing/engine.py`

### PriceEngine

The single entry point for price calculation:
1. Picks the appropriate `PriceCalculator`
2. Optionally applies VAT: `price × (1 + vat_rate)`
3. Applies rounding: Smart (currency-aware) or Charming (.99 / .95)

## Exchange Rate Mode

**File**: `backend/app/services/pricing/exchange_rate.py`
**File**: `backend/app/services/rates/client.py`

When `index_type == "exchange_rate"`, the preview endpoint:
1. Fetches live FX rates from `api.overx.ai` (`GET /api/v1/rates?base=USD`, 166 currencies, no auth)
2. Converts: `raw_price = base_price × exchange_rate`
3. Applies smart currency rounding (see below)
4. Finds nearest Apple price point

This mode bypasses the `EconomicIndex` table entirely — rates are fetched live each time.

## GDP-Bracket Pricing Mode

**File**: `backend/app/services/pricing/gdp_brackets.py`
**Spec**: [005 - GDP-Bracket Pricing](specs/005-gdp-bracket-pricing.md)

`index_type == "gdp_brackets"` is a third dispatch path (alongside `PriceCalculator` and Exchange Rate mode) that assigns each territory an **absolute** USD tier price instead of scaling proportionally from a base price. `assign_tier(territory_code, gdp_value, config)` resolves one of four tiers in priority order:

1. Territory in `special_territories` → `special`
2. Territory in `manual_overrides` → that tier
3. `gdp_value >= tier_thresholds_usd.top_min` → `top`; `>= mid_min` → `mid`
4. Otherwise (including missing GDP data) → `low`

Each tier maps to a fixed `tier_prices_usd` value from the request's `GDPBracketConfig` (`backend/app/schemas/pricing.py`). From there the tier price runs through the same FX conversion, smart currency rounding, Apple price-point matching, and `SAFETY_BAND_PCT` safety check (±50%) as every other strategy — see `_gdp_bracket_items()` in `backend/app/services/pricing/preview.py`.

GDP/capita PPP values are sourced from World Bank `NY.GDP.PCAP.PP.CD` via `GDPFetcher` (stored **raw**, not US-normalized — see Economic Indices below) and browsed via `GET /api/v1/indices/gdp`. `GDPBracketConfig` (tier prices, thresholds, overrides, special list) is persisted per preset in `PricePreset.config` (nullable JSON — see Price Presets below).

## Smart Currency Rounding

**File**: `backend/app/services/pricing/currency_rounding.py`

The `apply_currency_rounding()` function rounds prices to "nice" values appropriate for each currency, with **±10% flexibility** from the raw converted price.

### Currency Profiles (50+ currencies)

| Category | Currencies | Strategy | Examples |
|----------|-----------|----------|---------|
| Standard .99 | USD, EUR, GBP, AUD, CAD, CHF, etc. | `floor + 0.99` | 9.99, 14.99, 29.99 |
| ARS | ARS | Tiered steps + .99 | 49.99, 349.99, 4099.99 |
| JPY, TWD | JPY, TWD | Round to 10s | 990, 1490, 2540 |
| KRW, CLP, COP | KRW, CLP, COP | Round to 100s | 9900, 14900, 24000 |
| VND, IDR | VND, IDR | Round to 1000s | 249000, 418000 |
| INR, PKR | INR, PKR, BDT, LKR | Step 100, suffix -1 | 799, 899, 1499 |
| BRL | BRL | `floor + 0.90` | 9.90, 52.90 |
| RUB | RUB | `floor + 0.00` | 299.00, 884.00 |
| HUF, ISK | HUF, ISK | Round to 10s | 3990, 4050 |
| PHP, THB | PHP, THB | Round to 10s, suffix -1 | 469, 589 |

### ±10% Flexibility Algorithm

1. Generate candidate "nice" prices around the raw converted value
2. Filter to candidates within ±10% of the raw price
3. Pick the closest candidate to the raw price

This allows €14.71 to round UP to €14.99 (within 10%), or ¥1493 to land on ¥1490.

### Magnitude-Aware Tiers

Zero-decimal currencies adapt rounding step to price magnitude:
- JPY < 10000 → round to 10s; JPY >= 10000 → round to 100s
- KRW < 100000 → round to 100s; KRW >= 100000 → round to 1000s
- INR < 1000 → step 100; INR 1000-10000 → step 500

### Apple Price Points

Apple does not allow arbitrary prices — each territory has a fixed set of allowed price points ($0.99, $1.99, $2.99…). The price resolver finds the nearest available Apple price point for any calculated price.

Price points are **not** bulk-fetched (~140k records, 20+ minutes). Instead, they're looked up per-territory on demand during the apply operation. See [002 - ASC Integration](002-asc-integration.md) for the cache-first architecture.

### Pricing Data Flow

```
Page Load:
  GET .../prices         → Read from subscription_prices DB table (instant)
  
Preview:
  POST .../prices/preview → Exchange rates from api.overx.ai + DB cache (instant)

Sync (explicit user action):
  POST .../sync          → Fetch ~175 current prices from ASC API (~2.5s)
                           Store in subscription_prices table
```

## Economic Indices

### Data Sources

| Index | Fetcher | Source | Notes |
|-------|---------|--------|-------|
| PPP | `indices/ppp.py` | World Bank API | Annual update |
| Big Mac | `indices/bigmac.py` | Economist GitHub CSV | Semi-annual |
| Netflix | `indices/netflix.py` | Seed data | ~70 countries, manual quarterly update |
| Spotify | `indices/spotify.py` | Seed data | ~70 countries, manual quarterly update |
| GDP/capita PPP | `indices/gdp.py` | World Bank API (`NY.GDP.PCAP.PP.CD`) | Annual update; stores **raw** value (not US-normalized) — drives GDP-bracket pricing, not `ProportionalCalculator` |

### IndexFetcher ABC

**File**: `backend/app/services/indices/base.py`

Returns `list[IndexRecord]` — territory_code, value (multiplier relative to US=1.0), reference_date.

### IndexRefreshService

**File**: `backend/app/services/indices/refresh.py`

Orchestrates all fetchers, upserts `EconomicIndex` records by (territory_id, index_type).

## Price Presets

Users can save pricing configurations (index type, base price, territory, VAT, charming) as named presets for quick reuse.

**File**: `backend/app/api/v1/presets.py`

**Model**: `backend/app/models/preset.py` — `PricePreset`, with a nullable `config: dict | None` JSON column for strategies needing extra state beyond the base fields (currently just `GDPBracketConfig` for `gdp_brackets`; older rows have `config=NULL` and are unaffected).

## Export / Import

**File**: `backend/app/services/export/excel.py` — `ExcelExportService`
**File**: `backend/app/services/export/csv.py` — `CSVExportService`

Both implement `export_prices(subscription_name, prices) → bytes`. `read_price_file(filename, data)` in `price_file.py` reads both
formats back and names the rows without a usable price; a missing price is never read as 0. A file with other columns, or larger
than 1 MB, is refused. Left out as ambiguous: a written `1.200` (1.2 or 1200), a percent cell, a territory listed twice.

On the Pricing page, imported and typed prices share `useManualPrices`: each gets Apple's nearest price, waits in the table and is sent
only after "Apply to App Store". Selecting another product drops them.

## Price Point Filesystem Cache

**File**: `backend/app/services/asc/price_point_cache.py`

Apple price points are discrete, about 800 per territory, and the same for every product of a kind. Bulk-fetching all ~140k records takes 20+ minutes, so we cache per-territory JSON files on the filesystem. All apps share them.

### Storage

```
backend/.cache/price_points/{subscription|iap}/{alpha2}.json
```

Each file (~100 KB) holds the time it was loaded and the full list of price points for one territory. The `price_point_id` of a product is computed from the tier number.

### Cache Operations

| Method | Purpose |
|--------|---------|
| `fetch_and_cache_all(codes, product_asc_id, pricing_service)` | "Sync Price Tiers": loads the territories whose list is missing, empty or older than 30 days |
| `fetch_and_cache(alpha2, product_asc_id, pricing_service)` | Load one territory; an apply does this when the file is missing |
| `get(alpha2)`, `get_with_price_point_ids(alpha2, product_asc_id)` | Read the cached price points, or `None` |
| `status()` | Return `{cached_territories, synced_at}`; `synced_at` is the oldest file |
| `clear()` | Delete all files of this kind |

If Apple answers with an empty list, a list that is already stored stays. The 28 seeded countries without an App Store always
have an empty list, so every sync asks for them again.

### Security

Path segments are validated with `^[A-Za-z0-9_-]+$` regex to prevent directory traversal.

## Price Safety Limits

When applying prices, each territory is checked against current prices:

| Direction | Threshold | Behavior |
|-----------|-----------|----------|
| Price increase | > +50% | Territory skipped, unless the item has `force` |
| Price decrease | > -50% | Territory skipped, unless the item has `force` |

The safety check uses `nearest_apple_price` (or `suggested_price` as fallback when no Apple price tier is cached). Skipped territories are reported in the apply response with reason, current price, new price, and diff percent. The Pricing page then lists them and offers to send them again with `force`.

**File**: `backend/app/api/v1/pricing.py` — `apply_subscription_prices()`, `apply_iap_prices()`

### Prices that were never synced

The check needs a stored current price. When a subscription apply requests a territory with no local price
row, `assert_subscription_prices_synced` (`backend/app/services/pricing/sync.py`, shared by REST and MCP) reads
Apple's current prices once, before any write:

- Apple holds a price for such a territory: the whole apply is refused (409 / `ToolError`), `force` or not. The
  message names up to five territories. Sync prices, check them, then apply again.
- Apple holds only a price that starts later: the ±50% band compares with that price, and a skipped territory names
  its start date ([bug 121](bugs/121-no-price-band-where-the-price-starts-later.md)). No sync needed.
- Apple holds none: the territory gets its opening price, with no sync needed. This includes a territory with only the
  monthly plan: the ±50% band is not checked there.
- The read fails: nothing is written, and the Apple error is returned.
- A territory code we do not know: the whole apply is refused (400 / `ToolError`) before any call.

An apply also needs that price list before its first price, and reads it if the check above did not, to see whether the subscription has monthly-plan prices. If so,
each price names the upfront plan ([bug 120](bugs/120-price-writes-and-price-points-name-no-plan.md)). If that
read fails, no price is sent and every territory is reported as failed.

The same list shows planned changes. In every territory where a price was applied, synced or not, `notices` names the
first upfront price that starts after the new one, with its date
([bug 166](bugs/166-subscription-apply-is-silent-about-a-planned-change.md)).

If Apple does not answer, or still limits the rate or fails to list price tiers (5xx) after all retries, a subscription
apply stops there. The countries not tried count as failed; up to five are named
([bug 154](bugs/154-price-writes-keep-trying-during-an-outage.md)). The price of the country that got no answer may have
arrived: check it in App Store Connect, because a sync shows a changed price only from its start date. Then apply the rest.

An apply does not write subscription prices back to the local rows. A second apply to the same new territories
therefore needs a sync first, and so does the first apply to a subscription created by a clone or swap.

## Manual Price Pins

Users can pin specific territories for manual price management. Pinned territories are excluded from bulk price calculations and instead use a per-territory price entered by the user.

### Flow

1. User toggles pin on a territory row in the PriceGrid
2. User enters a custom price for that territory
3. Frontend calls `POST .../prices/resolve` with `{territory_code, customer_price}`
4. Backend finds the nearest Apple price point matching the requested price
5. Manual items are merged into the apply request alongside calculated prices

**File**: `backend/app/api/v1/pricing.py` — `resolve_manual_price()`, `resolve_iap_manual_price()`
**File**: `frontend/src/components/pricing/PriceGrid.tsx` — pin toggle column, editable `NumberInput`

## IAP Pricing Workflow

IAPs share the same pricing workflow as subscriptions: sync, preview, apply, manual pins. The price engine, safety limits, and frontend components (`PriceGrid`, `PriceMultiplierPanel`, `ExportImportButtons`) are reused.

### Key Differences

| Aspect | Subscriptions | IAPs |
|--------|--------------|------|
| Price write API | `POST /v1/subscriptionPrices` (per-territory) | `POST /v1/inAppPurchasePriceSchedules` (batch) |
| Price read API | v1 nested relationship | v2 with base64 ID decoding |
| Price points API | v1 | v2 |
| ASC resource type | `subscriptionPricePoints` | `inAppPurchasePricePoints` |

### IAP Price Schedule Decoding

IAP price IDs are base64-encoded and contain `{s: iap_id, t: territory_alpha3, p: price_point_num}`. The service decodes these, matches against paginated v2 price points to resolve actual `customer_price` and `proceeds`.

A failed price-point page, or a price point found on no page, fails the whole read with `ASCAPIError` and nothing is stored; a 0.00 price is never written for an unresolved row. The subscription read does the same when Apple names a price without its amount. On apply, a stored current price `<= 0` is skipped with `current price unknown — sync first` (a territory with no stored price stays unchecked; for subscriptions, only if Apple has no price there either).

**File**: `backend/app/services/asc/pricing.py` — `get_iap_price_schedule()`, on top of `list_iap_schedule_entries()`, which leaves out the amounts

An IAP that has never been priced has **no schedule at all** and Apple 404s, with a body identical to
the one for a nonexistent IAP. `list_iap_schedule_entries()` probes `get_iap_detail()` to tell them apart
and returns `[]` for the former. The IAP apply guard is stricter than the subscription one: it reads
Apple on every apply, because Apple replaces the whole schedule each time. Full detail:
[017 - IAP Lifecycle + Price Schedule Semantics](017-iap-lifecycle-and-price-schedules.md).

## API Endpoints

### Subscription Pricing

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `.../subscriptions` | List groups + subscriptions (syncs from ASC) |
| `GET` | `.../subscriptions/{sub_id}/prices` | Read current prices from DB |
| `POST` | `.../subscriptions/{sub_id}/sync` | Make the stored prices equal to Apple's upfront prices in effect; rows of other territories are deleted |
| `POST` | `.../subscriptions/{sub_id}/price-points/sync` | Cache Apple price tiers to filesystem |
| `GET` | `.../subscriptions/{sub_id}/price-points/status` | Cache status (territory count, sync date) |
| `POST` | `.../subscriptions/{sub_id}/prices/preview` | Calculate suggested prices |
| `POST` | `.../subscriptions/{sub_id}/prices/resolve` | Find nearest Apple tier for manual price |
| `POST` | `.../subscriptions/{sub_id}/prices/apply` | Apply price changes to ASC |

### IAP Pricing

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `.../iaps` | List IAPs (syncs from ASC) |
| `POST` | `.../iaps` | Create an IAP (see [017](017-iap-lifecycle-and-price-schedules.md)) |
| `PATCH` | `.../iaps/{iap_id}` | Update name / review note / family sharing |
| `DELETE` | `.../iaps/{iap_id}` | Delete an IAP (state-dependent at Apple) |
| `DELETE` | `.../iaps/{iap_id}/localizations/{loc_id}` | Delete an IAP localization |
| `GET` | `.../iaps/{iap_id}/prices` | Read the IAP prices in effect today from ASC and store them like a sync |
| `POST` | `.../iaps/{iap_id}/sync` | Sync IAP prices from ASC |
| `POST` | `.../iaps/{iap_id}/price-points/sync` | Cache IAP price tiers |
| `GET` | `.../iaps/{iap_id}/price-points/status` | Cache status |
| `POST` | `.../iaps/{iap_id}/prices/preview` | Calculate suggested IAP prices |
| `POST` | `.../iaps/{iap_id}/prices/resolve` | Find nearest tier for manual IAP price |
| `POST` | `.../iaps/{iap_id}/prices/apply` | Apply IAP price changes to ASC |

### Other

| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/api/v1/prices/export` | Download prices as Excel/CSV |
| `POST` | `/api/v1/prices/import` | Upload and parse Excel/CSV prices |
| `CRUD` | `/api/v1/presets` | Manage saved pricing presets |
| `GET` | `/api/v1/territories` | All 202 territories |
| `GET` | `/api/v1/indices/status` | Last refresh timestamps per index |
| `POST` | `/api/v1/indices/refresh` | Trigger economic index refresh |

## Frontend Components

**File**: `frontend/src/pages/PricingPage.tsx` — Main page with tabs (Subscriptions / IAPs / Localizations)
**File**: `frontend/src/components/pricing/PriceGrid.tsx` — mantine-datatable, 175 rows, filterable/sortable, manual pin toggle
**File**: `frontend/src/components/pricing/PriceMultiplierPanel.tsx` — Controls (index, base price, VAT, charming), skipped territory alerts
**File**: `frontend/src/components/pricing/PriceDiffBadge.tsx` — Color-coded diff badge
**File**: `frontend/src/components/pricing/PresetManager.tsx` — Save/load presets inline
**File**: `frontend/src/components/pricing/ExportImportButtons.tsx` — Download/upload buttons
**File**: `frontend/src/components/pricing/LocalizationEditor.tsx` — Inline localization editor with JSON import
**File**: `frontend/src/components/pricing/ReviewScreenshotUpload.tsx` — Screenshot upload/preview for subs and IAPs

### PriceGrid Row States

| Color | Meaning |
|-------|---------|
| Blue highlight | Manual (pinned) territory |
| Orange | Skipped (exceeds safety limits) |
| Yellow | Changed (new price differs from current) |

## Important: Apple Price Point Constraint

Apple prices are **not arbitrary** — each territory has about 800 discrete price points. The preview endpoint reads from the filesystem cache and returns:
- `suggested_price`: the calculated ideal price
- `nearest_apple_price`: the closest available Apple price point
- `price_point_id`: the ID to use when applying
- `would_be_skipped`: whether safety limits would exclude this territory

Always use `price_point_id` (not `suggested_price`) when calling the apply endpoint.