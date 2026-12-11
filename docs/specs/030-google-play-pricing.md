---
id: 030
title: "Google Play pricing"
status: approved
priority: p1
created: 2026-12-11
updated: 2026-12-11
repo: aso-light
source: owner request 2026-12-11
release:
story:
depends_on: []
conflicts_with: []
tasks: []
---

# 030 - Google Play pricing

> **TL;DR** — Will preview and apply per-country Play prices with the existing PPP, Big Mac, FX and GDP modes. Existing subscribers keep their old price. Needs spec 029, and cannot ship until a real Play key settles three open API questions.

## Requirements

- List subscriptions (per base plan) and one-time products (per purchase option) live from Google, with every region's price.
- Preview with any existing pricing mode; apply only the chosen regions.
- MCP: `play_pricing_list_products`, `play_pricing_preview`, `play_pricing_apply` (in `DESTRUCTIVE`; the other two in `READ_ONLY`).
- Add the page to the sidebar under each Play app (deferred from 029).
- Never call `migratePrices`; never create products, offers or new regions.

## Google API facts (docs + discovery schema rev 20261210)

- Prices are `Money {currencyCode, units, nanos}`; there are no price points.
- `PATCH .../subscriptions/{id}` and `PATCH .../onetimeproducts/{id}` both require `updateMask` and `regionsVersion.version`. One-time reads use `oneTimeProducts`.
- `pricing:convertRegionPrices` returns each region's currency and the current regions version.
- After a base plan price change existing subscribers stay on the old price by default.

**Open until tested with a real key — price apply must not ship before this:**

1. Are regions omitted from a `basePlans` patch dropped? We always send the full list as read.
2. Does a patch fail when an untouched region still holds an old currency under the newest regions version?
3. Does `apps:search` work for a service account (029)?

## Architecture

- **No local price table.** One call returns all regions, so preview and apply read live. This avoids the stale-cache bug class (043, 044, 049, 066).
- **Preview** reuses `build_preview_items` (`services/pricing/preview.py`) unchanged: Google's currencies go in through `price_points_by_territory`, with a Play `build_item` that matches no price point.
- **Apply**: read live, change only the requested regions, write the `play_changes` row, send the full list, re-read, and fail loudly if any other region changed.
- `Money` to `Decimal` is exact both ways; no floats.
- `PlayPricingPage.tsx` has its own table and form and reuses `GDPBracketEditor` and `PriceDiffBadge`. `PriceGrid` and `PriceMultiplierPanel` are tied to price points and stay untouched.

## Edge Cases & Risks

| Case | Handling |
|------|----------|
| Live price differs from the previewed one | region skipped |
| Region's currency changed | region skipped; the ±50% band means nothing across currencies |
| Region not sold on Play yet | region skipped; applying prices never launches a country |
| Change outside ±50% | skipped via `safety_skip_item` unless `force` |
| Google rejects one region | the whole patch fails, nothing is applied, its message is shown |

## Tasks

| ID | Description | Agent | Depends On | Status | Files |
|----|-------------|-------|------------|--------|-------|
| T1 | Settle the open API questions on a test product | dev | - | pending | docs/specs/030-google-play-pricing.md |
| T2 | Product read, preview, apply | dev | T1 | pending | backend/app/services/play/pricing.py, backend/app/schemas/play_pricing.py |
| T3 | REST and MCP | dev | T2 | pending | backend/app/api/v1/play/pricing.py, backend/app/mcp/tools/play_pricing.py, backend/app/mcp/consent.py |
| T4 | Pricing page | dev | T3 | pending | frontend/src/pages/PlayPricingPage.tsx, frontend/src/lib/play-hooks.ts, frontend/src/App.tsx, frontend/src/components/Layout.tsx, frontend/src/components/AppNavItem.tsx |
| T5 | Tests | test-writer | T3 | pending | backend/tests/test_play_pricing.py |

## Acceptance Criteria

- [ ] `Money` round-trips exactly for USD, JPY and KWD
- [ ] Untouched regions, offer tags and other base plans are sent back unchanged
- [ ] Each skip guard has a test; old prices are logged even when Google fails
- [ ] On a real test product, applying two countries changes only those two
- [ ] All tests passing, code review clean
