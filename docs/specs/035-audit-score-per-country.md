---
id: 035
title: "0-100 audit score per country with the top fixes"
status: done
priority: p1
created: 2026-12-22
updated: 2026-12-23
repo: aso-light
release:
story:
depends_on: [034]
conflicts_with: []
tasks: []
---

# 035 - 0-100 audit score per country with the top fixes

> **TL;DR** — The ASO Check page scores each country 0-100 from rankings, listing and competition, and names up to five fixes that gain most, most of them a complete new keyword field to copy. It reads stored data only. The market weights are rough tiers of our own.

## Requirements

- Score per live storefront: Rankings 40, Listing 40, Competition 20, plus an average weighted by market size. Weights are constants.
- A missing part (no ranks yet) is left out and labelled, never scored as 0.
- New listing rules, each with a concrete fix:
  - the same word in two locales that one storefront reads
  - unused characters in the keyword field, with the best missing terms that fit
  - spaces after commas, and filler words such as "app" or "free"
  - empty supplemental locales (for example `es-MX` for the US), as extra keyword space
  - tracked terms with volume that no field covers
- At most 5 top fixes per country, ordered by popularity × (1 − difficulty), and at most 3 per rule.

## Architecture

- `aso_check/audit.py` stays pure. Add `aso_check/score.py` for scores; the route loads the inputs.
- Reuse `pack_storefront`, `covered_popularity`, the locale map, and spec 034's `visibility_score`.
- Growth recommendations gain one evaluator that surfaces the top fixes. That page returned 0 items for Refresher.
- Popularity and difficulty come from `keyword_intel_cache` for that country (the `serp` rows from spec 034), through `pick_popularity`. A term without a row is left out and counted as "not checked yet".
- Competition = 100 minus the popularity-weighted mean difficulty of the tracked terms.
- No Apple or AI calls: opening the page must be instant and free.

## Edge Cases & Risks

| Case | Impact | Mitigation | Source |
|---|---|---|---|
| Users read the score as Apple's opinion | Bad decisions | Show the parts and "our estimate" | WOW hides its weights |
| A supplemental locale is also shown to its own speakers | Off-language text | Suggest keyword field only; never auto-apply | Apple page |
| Repeating a word on purpose | False alarm | Severity `info`, dismissible in the UI | ASO practice |
| Live version is locked | Fix cannot be applied now | Respect `editable_fields` | CLAUDE.md |

## Tasks

| ID | Description | Agent | Depends On | Status | Files |
|---|---|---|---|---|---|
| T1 | New rules and top fixes | dev | - | done | backend/app/services/aso_check/audit.py |
| T2 | Score module, REST and MCP output | dev | T1 | done | backend/app/services/aso_check/score.py, backend/app/schemas/aso_check.py, backend/app/api/v1/aso_check.py, backend/app/mcp/tools/aso.py |
| T3 | Growth evaluator for top fixes | dev | T2 | done | backend/app/services/growth/recommendations.py |
| T4 | Score cards and fixes on the audit page | dev | T2 | done | frontend/src/pages/AsoCheckPage.tsx, frontend/src/types/index.ts |
| T5 | Tests and docs | test-writer | T2 | done | backend/tests/test_aso_score.py, docs/012-growth-recommendations.md |

## Acceptance Criteria

- [x] An app with no ranks gets a score from the remaining parts, labelled partial
- [x] A word repeated in `en-US` and `es-MX` is reported once for the US
- [x] Suggested keywords always fit the 100-character limit
- [x] The page makes no outside calls
- [x] All tests passing
- [x] Code review clean
