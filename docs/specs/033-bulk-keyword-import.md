---
id: 033
title: "Bulk keyword add and import, with Astro popularity and ranks"
status: approved
priority: p1
created: 2026-12-22
updated: 2026-12-23
repo: aso-light
release:
story: 001
depends_on: [032]
conflicts_with: []
tasks: []
---

# 033 - Bulk keyword add and import, with Astro popularity and ranks

> **TL;DR** — Will add one bulk import for keywords with optional popularity, difficulty and rank. Your Astro holds about 1,760 terms for Refresher; ASO-Light tracks none. Afterwards, ask Claude to copy them across.

## Requirements

- Import up to 500 rows per call: `keyword`, `store`, optional `popularity`, `difficulty`, `rank`, `recorded_at`.
- Idempotent: one imported rank per keyword, country and day. A repeat updates that row. Without `recorded_at`, the day is today. Returns `added`, `updated`, `skipped` with reasons.
- UI: paste comma- or line-separated keywords, or a CSV, on the Keywords page.
- MCP tool `keywords_import`, so Claude can read the Astro MCP and write here.
- Imported popularity counts as Apple data while it is under 30 days old, measured from `recorded_at`.
- Importing old history never changes the current rank.

## Architecture

- One service `services/keywords/importer.py`, shared by REST `POST /apps/{id}/keywords/import` and MCP.
- `store` maps to a locale through `main_locale()` (bug 069), not Apple's default: that is `en-GB` for Turkey or Poland, whose home is the UK. The rank row keeps the imported country, because AT, BE or AE have no locale of their own.
- Popularity goes to `keyword_intel_cache` with source `import`; ranks go to `keyword_rankings`. No new table.
- `pick_popularity` (spec 032) gains `import`, after `asa_recommendations` and before `audience`; the floor of 5 applies.
- `KeywordIntel` gains an optional `fetched_at`, and `upsert_intel` writes it on update too. Today an updated row keeps its first date, so freshness cannot be judged.
- `_latest_ranks` in `listing/service.py` picks the highest row id. Change it to the newest `recorded_at`, with id as tie-break.
- `_build_tracking_response` computes rank change only between rows of the same country as the newest row.
- Astro's `1000` means "not ranked" and becomes `null`.
- We do not read Astro's database file: private format, and the server may be on another machine.

## Edge Cases & Risks

| Case | Impact | Mitigation | Source |
|---|---|---|---|
| Popularity 5 | Looks like real data | Existing floor rule: fall back to `audience` | doc 010 |
| `uk` as a store | Ukraine or the UK | Accept `gb`; map `uk` to `GB`; `ua` is Ukraine | Astro API |
| Thousands of tracked terms | Refresh exceeds its cap | Rotation in spec 034 | tracker.py |
| CSV formula or oversized text | Bad data | Trim, 255-character limit, row cap | model |

## Tasks

| ID | Description | Agent | Depends On | Status | Files |
|---|---|---|---|---|---|
| T1 | Import service, schema, REST route, latest-rank and rank-change fixes | dev | - | pending | backend/app/services/keywords/importer.py, backend/app/schemas/keyword.py, backend/app/api/v1/keywords.py, backend/app/services/listing/service.py |
| T2 | MCP tool with its consent classification | dev | T1 | pending | backend/app/mcp/tools/keywords.py, backend/app/mcp/consent.py |
| T3 | Import dialog on the Keywords page | dev | T1 | pending | frontend/src/pages/KeywordsPage.tsx, frontend/src/components/keywords/KeywordImportModal.tsx, frontend/src/lib/hooks.ts |
| T4 | `import` in `pick_popularity`, `fetched_at` on update; tests; docs/007 and docs/010 | dev | T1 | pending | backend/app/services/keyword_intel/free.py, backend/app/services/keyword_intel/base.py, backend/tests/test_keyword_import.py, docs/007-mcp-integration.md, docs/010-keyword-intelligence.md |

## Acceptance Criteria

- [ ] Importing the same file twice changes nothing the second time
- [ ] The same import without `recorded_at`, run twice in a day, adds no row
- [ ] Importing last month's rank after a live check leaves the live rank current
- [ ] Another user's app is refused
- [ ] An Astro row with rank 1000 is stored as not ranked
- [ ] All tests passing
- [ ] Code review clean
