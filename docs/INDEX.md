---
status: current
created: 2026-04-26
updated: 2026-12-11
---

# Documentation Index

> **TL;DR** — The map of this documentation tree: quick links, every feature doc with a
> one-line topic, the open spec queue, and a key-files reference. Start here when you do
> not know which doc you need.

## Quick Links

- [Architecture](000-architecture.md) — System overview, components, design decisions
- [Changelog](000-changelog.md) — Version history
- [Tasks](000-tasks.md) — Active, completed, and backlog tasks

## Feature Documentation

| Doc | Topic |
|-----|-------|
| [001 - Pricing System](001-pricing-system.md) | Price calculators, exchange rates, currency rounding, safety limits, price point cache, manual pins, IAP pricing, presets, export/import |
| [002 - ASC Integration](002-asc-integration.md) | App Store Connect API (v1+v2), JWT auth, rate limiter, screenshot upload, .p8 key handling |
| [003 - Keyword Analysis](003-keyword-analysis.md) | Ranking tracker, cross-localization, suggestions, listing optimizer |
| [004 - Localization Management](004-localization-management.md) | Subscription/IAP display names & descriptions, bulk sync, JSON import |
| [005 - Subscription Management](005-subscription-management.md) | Create / update groups, subscriptions, group localizations, introductory offers (CRUD via UI; submit-for-review manual) |
| [006 - Metadata Editor + Cross-Loc](006-metadata-editor.md) | Per-locale app metadata CRUD, bulk fan-out, Claude AI translation, color-coded keyword coverage, cross-localization grid |
| [006 - Product Swap iOS Integration](006-product-swap-ios-integration.md) | Clone+archive subscription/IAP swap flow + the iOS-side checklist |
| [007 - MCP Integration](007-mcp-integration.md) | MCP server mounted at `/mcp`, Personal Access Token auth, tool reference, client config |
| [009 - Reviews Theme Classifier + Reply Queue](009-reviews-theme-classifier.md) | LLM-tagged review themes + severity, priority-sorted reply queue, theme filter chips |
| [010 - Keyword Intelligence](010-keyword-intelligence.md) | Provider-abstracted volume + difficulty cache; ASA-derived + free Apple-hints providers, field packer |
| [011 - Apple Search Ads Analytics](011-apple-search-ads-analytics.md) | ASA ingest pipeline, KPI dashboard, REST + MCP tools, paid-organic join |
| [012 - Growth Recommendations Advisor](012-growth-recommendations.md) | Cross-domain recommendation engine powering the Growth page |
| [013 - Custom Product Pages + Visual Compare](013-custom-product-pages-and-visual-compare.md) | CPP CRUD + screenshot upload, Pillow before/after compositor, ASA→CPP ad-group wiring (`asa.assign_cpp` / `asa.unassign_cpp` / `asa.list_cpp_ads`) |
| [014 - Reviews Module Security Findings](014-reviews-module-security-findings.md) | `/code` review-pass findings for Review Responses (cross-app IDOR, uncapped AI drafts, cap-signal + cache-namespace bugs) — report only, fixes paused pending the C1 ASC review→app linkage decision |
| [015 - Product Page Optimization](015-product-page-optimization.md) | App Store Version Experiments (PPO): experiment CRUD + lifecycle, ≤3 treatments, treatment-localization screenshot upload; v1/v2 API split; results are ASC-Analytics-only (deep-link) |
| [017 - IAP Lifecycle + Price Schedules](017-iap-lifecycle-and-price-schedules.md) | IAP create/update/delete write paths, immutables, `familySharable` spelling, the never-priced 404 probe, the whole-schedule-replace apply guard, and the clone/growth MCP tools |
| [020 - Documentation Audit (2026-09-22)](020-documentation-audit.md) | Tree map, what was archived/deleted/merged, and the open judgment calls |
| [016 - Apple Ads Platform API (Research)](016-apple-ads-platform-api-research.md) | Research-only: Apple's new unified Ads API (v1.0, Aug 2026) supersedes the v5 Campaign Management API ASO-Light uses today, sunset Jan 26 2027 — comparison table + current-integration inventory, no migration work yet |
| [022 - Google Play](022-google-play.md) | Service-account keys, app sync, store listing editor, how Play apps are kept out of Apple code |

## Specs

| Spec | Topic | Status |
|------|-------|--------|
| [004 - Cache Apple Price Points](specs/004-cache-apple-price-points.md) | DB caching for ASC price data | approved |
| [005 - GDP-Bracket Pricing](specs/005-gdp-bracket-pricing.md) | Absolute-price tiers driven by World Bank GDP/capita PPP | done |
| [008 - Review Responses](specs/008-review-responses.md) | Read, AI-suggest, translate, post developer replies | done — see [014](014-reviews-module-security-findings.md) for unresolved C1 IDOR |
| [009 - Keyword Visibility Tracker](specs/009-asa-analytics.md) | Search Ads-style competitor intel / share-of-voice | draft |
| [010 - MCP Main-Listing Screenshots](specs/010-mcp-main-listing-screenshots.md) | `screenshots_list` / `_upload` / `_delete` for the main product page | done |
| [011 - App Price Schedules](specs/011-app-price-schedules.md) | Paid-app price schedules — read, preview, apply | draft |
| [012 - Bulk Locale Creation + Keyword Fixes](specs/012-bulk-locale-creation-and-keyword-research-fixes.md) | `create_missing` on bulk metadata, `keywords_suggestions` storefront header, real `keyword_intel` MCP tools, char-limit dedupe, ASA app scoping | approved |
| [013 - Screenshots Sync from a Directory](specs/013-screenshots-sync-from-directory.md) | `screenshots_sync` — a studio export dir becomes the version's screenshots; only its display types replaced, Watch untouched | done |
| [017 - CPP Keywords, Promo Text + Previews](specs/017-cpp-keywords-promo-text-and-previews.md) | `cpp_keywords_get` / `cpp_keywords_set`, `cpp_ensure_localization.promotional_text`, app preview sync (`previews_sync`, `cpp_previews_sync`, `experiment_previews_sync`) on the shared `asset_sync.py` engine | done |
| [022 - Consent Gate Covers Destructive Writes](specs/022-consent-gate-covers-destructive-writes.md) | Gate sync tools with `apply=True`, `asa_unassign_cpp`, pricing localization updates; confirm before Apply to all territories | approved |
| [029 - Google Play Base](specs/029-google-play-base.md) | Credentials, app sync, client | done |
| [030 - Google Play Pricing](specs/030-google-play-pricing.md) | Per-country Play prices; needs a real key first | approved |
| [031 - Google Play Store Listing](specs/031-google-play-store-listing.md) | Play listing text, images, translation | done |
| [023 - CI Gates and Local Postgres](specs/023-ci-gates-and-local-postgres.md) | Lint and Alembic check in CI, bump vulnerable frontend deps, loopback Postgres | approved |

## Documentation Tree

```
000-architecture.md (root)
├── 001-pricing-system.md
│   └── → 002-asc-integration.md (ASC API layer)
│       ├── → 004-localization-management.md
│       ├── → 005-subscription-management.md
│       ├── → 017-iap-lifecycle-and-price-schedules.md (IAP twin of 005; price-schedule semantics)
│       └── → 006-metadata-editor.md (app-level metadata; sibling of 004)
└── 003-keyword-analysis.md
    └── → 006-metadata-editor.md (keyword coverage classifier)
011-apple-search-ads-analytics.md
    └── → 013-custom-product-pages-and-visual-compare.md (CPP CRUD + visual compare + ASA→CPP wiring)
        └── → 015-product-page-optimization.md (PPO / App Store Version Experiments — CPP's A/B-testing sibling; shares the screenshot machinery)
020-documentation-audit.md (010 was taken by a feature doc)
```

## Key Files Reference

| Area | Key File |
|------|----------|
| FastAPI app entry | `backend/app/main.py` |
| ASC client | `backend/app/services/asc/client.py` |
| ASC pricing service | `backend/app/services/asc/pricing.py` |
| Price point cache | `backend/app/services/asc/price_point_cache.py` |
| Price engine | `backend/app/services/pricing/engine.py` |
| Currency rounding | `backend/app/services/pricing/currency_rounding.py` |
| Rate cache client | `backend/app/services/rates/client.py` |
| Territory data + alpha mapping | `backend/app/data/territories.py` |
| Pricing API endpoints | `backend/app/api/v1/pricing.py` |
| Price grid UI | `frontend/src/components/pricing/PriceGrid.tsx` |
| Localization editor | `frontend/src/components/pricing/LocalizationEditor.tsx` |
| Subscription / group / intro-offer modals | `frontend/src/components/pricing/{SubscriptionGroupFormModal,GroupLocalizationsModal,SubscriptionFormModal,IntroOffersModal}.tsx` |
| Screenshot upload | `frontend/src/components/pricing/ReviewScreenshotUpload.tsx` |
| Keyword page | `frontend/src/pages/KeywordsPage.tsx` |
| TanStack hooks | `frontend/src/lib/hooks.ts` |
| Metadata router | `backend/app/api/v1/metadata.py` |
| Metadata services | `backend/app/services/metadata/{client,snapshot,bulk,validation,coloring,translate}.py` |
| Shared API deps | `backend/app/api/v1/_deps.py` (ownership check + ASC client factory) |
| ASC error types | `backend/app/services/asc/errors.py` (local-guard exceptions — never a bare `ValueError`) |
| MCP request context | `backend/app/mcp/context.py` (`resolve_app`, `current_user_claims`, `http_to_tool_error`) |
| MCP clone / growth tools | `backend/app/mcp/tools/{clone,growth}.py` (swap-operation status + retry, growth advisor) |
| Metadata page | `frontend/src/pages/MetadataPage.tsx` |
| Cross-Localization page | `frontend/src/pages/CrossLocalizationPage.tsx` |
| Metadata components | `frontend/src/components/metadata/*` |
| CPP service | `backend/app/services/asc/cpp.py` (CRUD + screenshot upload + default/CPP screenshot fetch) |
| Screenshot helpers + main-listing service | `backend/app/services/asc/screenshots.py` (parent-agnostic set/asset helpers shared by CPP + PPO; `ASCVersionScreenshotService` for the main product page) |
| Asset-sync engine + app previews | `backend/app/services/asc/asset_sync.py` (`AssetKind`, scan, plan/apply shared by screenshots and previews), `backend/app/services/asc/previews.py` (ffprobe probe + preview services), `backend/app/mcp/tools/previews.py` |
| Main-listing screenshot MCP tools | `backend/app/mcp/tools/screenshots.py` (`screenshots_list` / `screenshots_upload` / `screenshots_delete` / `screenshots_compare`) |
| Visual compositor | `backend/app/services/visual/compare.py` (Pillow before/after montage) |
| ASA→CPP ad wiring | `backend/app/services/asa/cpp_ads.py` + `backend/app/mcp/tools/asa.py` (`asa.assign_cpp` / `asa.unassign_cpp` / `asa.list_cpp_ads`) |

---
*Last updated: 2026-09-22 — see [020](020-documentation-audit.md)*