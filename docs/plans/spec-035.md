---
item: docs/specs/035-audit-score-per-country.md
kind: spec
created: 2026-12-23
lane: go
---

## Approach
`score.py` is pure: it gets one market (the texts a store reads and what is stored about its keywords) and returns the parts of the
score and the fixes. `service.py` loads the inputs once and serves REST, MCP and the growth page, which today each load for
themselves. The keyword-field fixes hand over a complete new field, cleaned first and filled with whole terms, so that every
suggestion can be pasted and is proven to fit.

## Sequence
1. Stored difficulty next to popularity, terms per country. 2. Rules and score. 3. Loader, REST, MCP. 4. Growth rule. 5. Page. 6. Docs.

## Files
| File | Change |
|---|---|
| backend/app/services/keyword_intel/free.py, keywords/tracked.py | difficulty, `country_terms` |
| backend/app/services/aso_check/audit.py | spaces, filler words, repeats between locales; the per-locale "not placed" rule goes |
| backend/app/services/aso_check/score.py, service.py | new |
| backend/app/data/market_weights.py | new, rough size tiers |
| backend/app/schemas/aso_check.py, api/v1/aso_check.py, mcp/tools/aso.py | country scores |
| backend/app/services/growth/recommendations.py | top fixes |
| frontend/src/pages/AsoCheckPage.tsx, types/index.ts | score cards, fixes, dismiss |

## Tests first
No ranks give a partial score; a word repeated in two locales is reported once per country; a suggested field fits 100 characters
and covers the terms it names; fixes ordered by gain, at most 5 and 3 per rule; unchecked terms are counted, not scored; REST and
MCP answer the same without a request to Apple.

## Risks
- A new extra locale replaces the text that other stores fall back to. Only locales that few stores have as main language are
  suggested, never `en-GB`.
- There is no published market size per country. The weights are rough tiers and say so.

## Deviations
- Bug 116 is fixed first, in its own commit, as its document asks.
- `pack_storefront` and `covered_popularity` are not reused: the packer adds single words, so it cannot say which tracked keywords a
  field covers then. The fixes add whole keywords and use the shared `terms`, `holds` and `classify_keyword`.
- The old rule "tracked keyword not placed" is gone. It compared every keyword with every locale: 1,760 keywords in 39 languages
  would give about 68,000 warnings.
- `en-GB` is never suggested as an extra locale. Repeats between locales are in the issue list, not among the top fixes: they gain
  nothing by themselves.
- docs/012 described rules that never existed in the code; it is rewritten from the code.
- In review: the language of a larger market is never suggested as an extra locale (`en-US` for Japan), and repeats between locales
  are reported only for the locales that could be suggested.
