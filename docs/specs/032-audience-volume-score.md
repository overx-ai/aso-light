---
id: 032
title: "Volume score from the ratings of matching apps"
status: approved
priority: p1
created: 2026-12-22
updated: 2026-12-22
repo: aso-light
release:
story: 001
depends_on: []
conflicts_with: []
tasks: []
---

# 032 - Volume score from the ratings of matching apps

> **TL;DR** — Will replace the autocomplete-based popularity with a volume estimated from the ratings of apps that match the term. On 70 terms it tracked Apple's popularity at 0.84 against 0.68 today, with no extra Apple calls. Nothing to do.

## Requirements

- `audience` (0-100): log-scaled sum of rating counts over the top 50 results whose title carries all of the term's core words. The user's own app is excluded.
- Popularity order: Apple (above its floor of 5) → `audience`. `popularity_source` gains `audience`.
- Hints stay as a second signal, still returned as `hints_popularity`.
- Terms with high hints and low audience are flagged `underserved`: people type them, few apps serve them.
- Brainstorm, proposals, packer and the free provider all use the new popularity.

## Architecture

- `FreeKeywordIntel.top_results` already searches each term. Raise its limit from 10 to 50; difficulty keeps using the first 10.
- Pure function `audience_score(results, term, exclude_app_id)` in `free.py`, reusing `core_words`, `covers_core` and `rating_count`. Ceiling is a named constant.
- `score_terms` takes an optional `exclude_app_id`; its callers in `listing/service.py` and the `keyword_intel_score_free` MCP tool pass the app. Update that tool's docstring.
- `pick_popularity(rows, now)` in `base.py` is the only place that orders cached sources: `asa_recommendations` above the floor, then `audience`. Specs 033 and 036 add their source there.
- `build_pack` takes popularity and difficulty from the same search result.
- **Niche finder and idea digest keep hints.** They look for searched terms with weak supply; an audience score would hide exactly those. `NicheFinder` cuts `top_results` to the first `DIFFICULTY_TOP_N` (10), so its supply counts do not change.
- Variant picking keeps hints, because it needs many cheap lookups.
- `Keyword.popularity` is shared by all apps, so it stores the score without own-app exclusion.

## Edge Cases & Risks

| Case | Impact | Mitigation | Source |
|---|---|---|---|
| One giant app matches a phrase | Volume inflated | Cap one app's share of the sum; test with "instagram post maker" | WOW changelog 1.29 |
| Subtitles are not in the iTunes API | Some matches missed | Title only; documented | code |
| Japanese and Chinese have no word breaks | No matches | Substring match for those scripts | tokenizer |
| Search fails | False 0 | Null score (bug 068) | bug 068 |
| Benchmark is narrow | Overfitting | Validate on a new niche before merge | benchmark 2026-12-22 |

## Tasks

| ID | Description | Agent | Depends On | Status | Files |
|---|---|---|---|---|---|
| T1 | `audience_score`, top-50 search, blend order, `underserved` flag, schemas | dev | - | pending | backend/app/services/keyword_intel/free.py, backend/app/services/keyword_intel/base.py, backend/app/schemas/keyword_intel.py, backend/app/schemas/listing.py |
| T2 | Use it in brainstorm, packing and the provider; keep niche on hints | dev | T1 | pending | backend/app/services/listing/service.py, backend/app/services/keyword_intel/niche.py, backend/app/mcp/tools/keywords.py |
| T3 | Source label and `underserved` badge | dev | T1 | pending | frontend/src/pages/ListingOptimizer.tsx, frontend/src/types/index.ts |
| T4 | Tests; update docs/010 and docs/003 with method and limits | test-writer | T1, T2 | pending | backend/tests/test_free_keyword_intel.py, docs/010-keyword-intelligence.md, docs/003-keyword-analysis.md |

## Acceptance Criteria

- [ ] On 40+ fresh terms from another niche (flights or lunar calendar in Astro), correlation is at least 0.75 and beats hints. Needs the Astro MCP; a run without it ships the change and records this check as open in docs/010
- [ ] Scoring a term makes no more `/search` calls than today
- [ ] Niche scan results do not change when a search returns 50 results instead of 10
- [ ] All tests passing
- [ ] Code review clean
