---
item: docs/specs/034-country-rank-tracking-with-rivals.md
kind: spec
created: 2026-12-23
lane: go
---

## Approach
The tracker plans one search per (term, country), oldest check first, and stores our rank, the rivals' ranks and a `serp` row
from the same answer. A new read service picks one country per line and is the only source for the list, the visibility scores and
the competitor comparison, for REST and MCP alike. This also settles bug 136 (the list mixes countries) and B-071 (no limit for
agents). Rejected: a stored "current rank" per keyword and country; the newest rows are cheap to select and cannot go stale.

## Sequence
1. Table and models. 2. Constant move, tracker, `serp` source. 3. Read service, visibility score. 4. REST and MCP. 5. Page. 6. Docs.

## Files
| File | Change |
|---|---|
| backend/app/models/keyword.py, competitor.py, alembic/versions/ | `competitor_rankings` |
| backend/app/services/keywords/tracker.py, concurrency.py, itunes_search.py, `__init__`.py | one search per term and country; unused batch code removed |
| backend/app/services/keyword_intel/base.py, free.py, niche.py | `serp` source, constant import |
| backend/app/services/keywords/tracked.py, visibility_score.py | new |
| backend/app/services/listing/service.py, schemas/listing.py, mcp/tools/listing.py | `remaining`, limit for gaps |
| backend/app/api/v1/keywords.py, mcp/tools/keywords.py, mcp/consent.py, schemas/keyword.py | country, visibility, stored comparison |
| frontend/src/pages/KeywordsPage.tsx, lib/hooks.ts, lib/resultToasts.ts, types/index.ts, lib/rankMovement.ts | filter, movers, rival, score |

## Tests first
German keyword searched in Germany; one text in two languages of one store and three rivals cost one search; 300 keywords in two
runs; a failed search writes nothing; five failures in a row stop the run; a rival's removal removes its ranks; one country per
line with rank, change and popularity from it; entered and left; score formula; the comparison makes no search.

## Risks
- The keyword_intel and keywords packages import each other: `keywords/__init__.py` re-exports the tracker and must stop.
- SQLite ignores `ON DELETE`: the ORM cascades have to remove rival ranks.
- Terms that Apple always refuses stay the longest-unchecked; five of them at the head would stop every run.

## Deviations
- Also in this change: bug 136 and backlog B-071, as the alignment report proposed.
- `search_failed` in the competitor comparison became `checked_at`: it reads stored rows, so nothing can fail.
- The refresh returns `remaining`, so that a page or an agent knows when to go on.
- New MCP tool `keywords_visibility`; the page needs the endpoint anyway.
- In review: `remaining` leaves out what was checked in the last 12 hours, else it never reached 0; a refused term goes to the
  back of the queue; a refresh locks the app's keywords while it stores.
