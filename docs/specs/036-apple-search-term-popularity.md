---
id: 036
title: "Apple's official search-term popularity report"
status: approved
priority: p2
created: 2026-12-22
updated: 2026-12-22
repo: aso-light
release:
story:
depends_on: [032]
conflicts_with: []
tasks: []
---

# 036 - Apple's official search-term popularity report

> **TL;DR** — Will load Apple's own weekly top 500 search terms per category and country through the new Ads Platform API. Vendors report it works without running ads. You must create an Apple Ads account and an API user first.

## Requirements

- Weekly import for chosen countries and the app's category.
- Exact term match feeds the blend as Apple data, ahead of `audience`.
- "Trending" list: new and rising terms in the category, with add-to-tracking.
- Ask Apple for popularity of our own candidate terms through keyword suggestions.
- Without a credential, everything else keeps working and the UI says what is missing.

## Architecture

- Confirmed in Apple's preview guide (July 2026): `POST /v1/insights/apps/search-term-popularity/query`, filters `countryOrRegion` and `genre`, granularity `WEEKLY_SUN_SAT` or `MONTHLY`; returns `searchTerm`, `rankInGenre`, `searchPopularity1to100`. `POST /v1/suggestions/keywords/query` takes `terms` and an app id, returns `text` and `popularity`. Header: `X-AP-Context: adAccountId=…`.
- New small client in `services/asa/platform.py`. Reuse `asa/auth.py`: same OAuth flow and scope. **Do not extend the v5 client**; it stops working on 26 Jan 2027.
- Table `apple_search_terms`, unique on (country, genre, week, term). Public data, shared by all users.
- Suggestions are a `KeywordIntelProvider`, cached per app.

## Edge Cases & Risks

| Case | Impact | Mitigation | Source |
|---|---|---|---|
| Vendors disagree on the account header | 403 | Follow Apple's guide; T1 tests it live first | Apple PDF vs AppSigma |
| `sorting.order` may be rejected | 400 | Omit sorting; the default is by rank | AppSigma, unverified |
| Term outside the top 500 | No row | Means "unknown", never 0 | vendor posts |
| Suggestions may be empty with no campaigns | No data for own terms | Fall back to `audience` | unverified |
| About 5 requests per second | 429 | Reuse the existing pacing and retry | vendor posts |

## Tasks

| ID | Description | Agent | Depends On | Status | Files |
|---|---|---|---|---|---|
| T1 | Live probe of both endpoints; record real responses in docs/016. **Stop here if there is no credential** | dev | - | pending | docs/016-apple-ads-platform-api-research.md |
| T2 | Platform client, model, migration, weekly import | dev | T1 | pending | backend/app/services/asa/platform.py, backend/app/models/apple_search_term.py, backend/alembic/versions/ |
| T3 | Provider, blend, REST and MCP | dev | T2 | pending | backend/app/services/keyword_intel/apple_popularity.py, backend/app/services/keyword_intel/service.py, backend/app/mcp/tools/keywords.py |
| T4 | Trending tab | dev | T3 | pending | frontend/src/pages/KeywordsPage.tsx, frontend/src/lib/hooks.ts |
| T5 | Tests with recorded responses | test-writer | T3 | pending | backend/tests/test_apple_popularity.py |

## Acceptance Criteria

- [ ] Works with an account that has zero campaigns, or the limit is documented
- [ ] Re-running a week adds no duplicates
- [ ] A term outside the report keeps its `audience` score
- [ ] All tests passing
- [ ] Code review clean
