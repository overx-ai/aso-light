---
item: docs/stories/001-trusted-keyword-popularity-and-import.md
kind: story
created: 2026-12-23
lane: go
---

## Approach
Every place that needs a popularity asks one function, `pick_popularity(rows, now)`, which orders the sources: Apple's own value
above its floor, a fresh import, then the new `audience` score. `audience` comes from the search that difficulty already makes,
so a term costs no extra call. Rejected: a new source column or table for imports; the cache and the rank table hold them.

The formula is chosen on the 70 old benchmark terms and checked once on 50 new ones, which were picked before any result was seen.

## Sequence
1. Spec 032: `audience_score`, order of sources, callers, niche finder unchanged, badge, docs. One commit.
2. Spec 033: importer with REST and MCP, rank fixes, dialog, docs. One commit.

## Files
| File | Change |
|---|---|
| backend/app/services/keyword_intel/base.py | `pick_popularity`, `fetched_at` |
| backend/app/services/keyword_intel/free.py, tokenize.py, niche.py | `audience_score`, top 50, title match for scripts without spaces |
| backend/app/services/listing/service.py | callers, latest rank by date |
| backend/app/services/keywords/importer.py | new |
| backend/app/api/v1/keywords.py, backend/app/mcp/tools/keywords.py, consent.py, schemas | import, popularity per app with its source |
| frontend/src/pages/KeywordsPage.tsx, ListingOptimizer.tsx, components/keywords/ | dialog, source, badge |

## Tests first
032: the score grows with ratings, one giant cannot carry it, the own app does not count, Japanese titles match, a failed search
gives null; one search per term; the niche scan is the same with 50 results.
033: the acceptance list of the spec, one test each.

## Risks
- One rank per country and day needs a mark that a row was imported, and there is no column for it. An imported rank gets the
  start of its UTC day as its time, so a live check of the same day is always newer and is never overwritten.
- `Keyword.popularity` is shared by all users. An import must not write there; the page gets its value per app instead.

## Deviations
- 032: a searched term without a matching app still goes into a pack, last, instead of being dropped with value 0.
- 032: a brainstorm no longer fails when only the hints are down, because the score does not need them.
- 032: underserved terms are always listed as missing; their low value would have hidden them.
- 033: the tracked list shows the app's own popularity with its source, or an import would not be visible anywhere.
- 033: the keyword table has pages and the chips above it are capped, because 1,760 rows took one to two seconds per click.
- 033: the stylesheet of the table library was never loaded. It is now, for all ten pages and dialogs that use it.
- 033: `asa/joins.py` uses the same "newest rank" query; it returned a keyword twice when two countries shared a time.
- 033, in review: imports of one app take turns, because two at once stored a rank twice. Dates must start with YYYY-MM-DD.
