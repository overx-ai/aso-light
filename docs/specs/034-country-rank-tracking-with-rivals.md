---
id: 034
title: "Rank tracking in each keyword's own country, with rivals and movers"
status: done
priority: p1
created: 2026-12-22
updated: 2026-12-23
repo: aso-light
release:
story:
depends_on: [032]
conflicts_with: []
tasks: []
---

# 034 - Rank tracking in each keyword's own country, with rivals and movers

> **TL;DR** — Each keyword is checked in its own country instead of only the US, and one search also stores the competitors' ranks, popularity and difficulty. The Keywords page has a country filter, movers and a visibility score. Nothing runs by itself yet: spec 027 adds the daily job.

## Requirements

- By default, refresh each keyword in its locale's home storefront. Explicit territories still work.
- One search gives our rank, every registered competitor's rank, difficulty and audience.
- When there are more jobs than the cap, check the longest-unchecked first. Today the same tail is always dropped.
- Show rank, change, entered/left top 200, best rival, and filters by country.
- Visibility score per country (0-100): popularity-weighted share of rank positions.
- Rank and change are shown for the selected country. Spec 033 already stops cross-country comparison.

## Architecture

- `KeywordRankingTracker` groups jobs by (term, country), so duplicates cost one search.
- New table `competitor_rankings (tracking_id, competitor_id, territory_id, rank, recorded_at)` with cascade deletes and an Alembic migration.
- Popularity and difficulty per country are stored through `upsert_intel` in `keyword_intel_cache`, with source `serp` and the country as `locale`, for every checked keyword. `FreeIntelProvider` covers only the newest 25. `pick_popularity` treats `serp` as `audience`.
- Move `REFRESH_CONCURRENCY` from `tracker.py` to `keywords/concurrency.py`. `free.py` and `niche.py` import it from the tracker today, so the tracker could not import `audience_score` without a circular import.
- Pure `visibility_score()`; rank weight falls logarithmically to 0 beyond 200.
- The competitor comparison reads stored rows instead of 50 live US searches.
- Spec 027's job calls this same method. No scheduler here.
- Keep existing pacing. The 2026-12-22 benchmark ran 70 searches 3.5 s apart without a refusal.

## Edge Cases & Risks

| Case | Impact | Mitigation | Source |
|---|---|---|---|
| Apple blocks bursts by IP | Missing ranks | Paced, sequential for large runs; stop after 5 failures in a row | spec 021 |
| Search API order differs from the device | Rank off by a few places | State it in the UI; compare trends, not absolutes | live check: positions 2 and 3 swapped against Astro |
| App not released yet | All ranks null | Show "not on the store yet" | your apps |
| Old US rows for foreign terms | Confusing history | Keep them; filter by country | tracker.py |

## Tasks

| ID | Description | Agent | Depends On | Status | Files |
|---|---|---|---|---|---|
| T1 | Model and migration for `competitor_rankings` | dev | - | done | backend/app/models/keyword.py, backend/app/models/competitor.py, backend/alembic/versions/ |
| T2 | Move the constant; tracker: home storefront, rotation, rivals and `serp` rows from one search | dev | T1 | done | backend/app/services/keywords/tracker.py, backend/app/services/keywords/concurrency.py, backend/app/services/keyword_intel/free.py, backend/app/services/keyword_intel/base.py, backend/app/services/keyword_intel/niche.py, backend/app/services/listing/service.py |
| T3 | Visibility score, per-territory change, REST and MCP | dev | T2 | done | backend/app/services/keywords/visibility_score.py, backend/app/api/v1/keywords.py, backend/app/mcp/tools/keywords.py, backend/app/schemas/keyword.py |
| T4 | Country filter, movers, rival column, score card | dev | T3 | done | frontend/src/pages/KeywordsPage.tsx, frontend/src/lib/hooks.ts, frontend/src/types/index.ts |
| T5 | Tests and docs/003 | test-writer | T3 | done | backend/tests/test_rank_tracking.py, docs/003-keyword-analysis.md |

## Acceptance Criteria

- [x] A `de-DE` keyword is searched in Germany by default
- [x] Three competitors add no extra searches
- [x] With 300 keywords and a cap of 250, two runs cover all 300
- [x] A failed search writes no rank row and no `serp` row
- [x] After a refresh, every checked keyword has popularity and difficulty for its country
- [x] All tests passing
- [x] Code review clean
