---
id: 033
title: "Bulk keyword add and import, with Astro popularity and ranks"
status: approved
priority: p1
created: 2026-12-22
updated: 2026-12-22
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
- Idempotent: a repeat import adds no duplicate keywords or ranks. Returns `added`, `updated`, `skipped` with reasons.
- UI: paste comma- or line-separated keywords, or a CSV, on the Keywords page.
- MCP tool `keywords_import`, so Claude can read the Astro MCP and write here.
- Imported popularity counts as Apple data in the blend while it is under 30 days old.

## Architecture

- One service `services/keywords/importer.py`, shared by REST `POST /apps/{id}/keywords/import` and MCP.
- `store` maps to the storefront's default locale through the map fixed in bug 069.
- Popularity goes to `keyword_intel_cache` with source `import`; ranks go to `keyword_rankings`. No new table.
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
| T1 | Import service, schema, REST route | dev | - | pending | backend/app/services/keywords/importer.py, backend/app/schemas/keyword.py, backend/app/api/v1/keywords.py |
| T2 | MCP tool with its consent classification | dev | T1 | pending | backend/app/mcp/tools/keywords.py, backend/app/mcp/consent.py |
| T3 | Import dialog on the Keywords page | dev | T1 | pending | frontend/src/pages/KeywordsPage.tsx, frontend/src/components/keywords/KeywordImportModal.tsx, frontend/src/lib/hooks.ts |
| T4 | Blend reads fresh `import` rows; tests; docs/007 and docs/010 | dev | T1 | pending | backend/app/services/keyword_intel/free.py, backend/tests/test_keyword_import.py, docs/007-mcp-integration.md, docs/010-keyword-intelligence.md |

## Acceptance Criteria

- [ ] Importing the same file twice changes nothing the second time
- [ ] Another user's app is refused
- [ ] An Astro row with rank 1000 is stored as not ranked
- [ ] All tests passing
- [ ] Code review clean
