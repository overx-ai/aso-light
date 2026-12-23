---
status: current
created: 2026-04-26
updated: 2026-12-23
---

# 003 - Keyword Analysis

> **TL;DR** — Keyword tracking built on unofficial iTunes endpoints: autocomplete for
> suggestions, search position for rank, static data for cross-localization. Apple
> Search Ads popularity is not wired in here — see 010 and 011. Ranks are best-effort,
> not guaranteed.

**Prerequisites**: [000 - Architecture](000-architecture.md)

## Overview

The keyword analysis feature lets users track app rankings for search terms, discover new keywords via autocomplete, understand cross-localization (which locales Apple lists for which territories), and monitor competitor keyword strategies.

## Data Sources

| Feature | Source | API | Notes |
|---------|--------|-----|-------|
| Keyword suggestions | iTunes Search Hints | `search.itunes.apple.com/WebObjects/MZSearchHints.woa/wa/hints` | Unofficial but stable |
| Keyword ranking | iTunes Search API | `itunes.apple.com/search` | Position in results = rank |
| Cross-localization | Static data | None | Apple's table of supported languages, hardcoded |
| Keyword popularity (0-100), estimated | iTunes Search | `itunes.apple.com/search` | Ratings of matching apps, see [010](010-keyword-intelligence.md#how-good-the-audience-score-is) |
| Keyword popularity (0-100), Apple's own | Apple Search Ads API | OAuth2 required | Needs separate account — **not yet implemented** |

## iTunes Search Hints (Autocomplete)

**File**: `backend/app/services/keywords/suggestions.py` — `ITunesSuggestionsService`

```
GET https://search.itunes.apple.com/WebObjects/MZSearchHints.woa/wa/hints
    ?clientApplication=Software&media=software&term=<term>
X-Apple-Store-Front: <storefront_id>-1,29
```

Returns suggested keyword completions. Used for the Search tab's autocomplete input.

**The `X-Apple-Store-Front` header is mandatory.** Without it Apple answers HTTP 200
with an empty `<array/>` — no error, nothing logged — so the endpoint returns `[]`
for every term. The `l=` query param does *not* select a storefront and is no
longer sent; the header alone picks both the store and the language of the hints.

Storefront ids live in `backend/app/data/storefronts.py`, keyed by ISO alpha-2
country code (`us → 143441`, `de → 143443`). These are the **classic iTunes**
storefront numbers, unrelated to `Territory.apple_territory_id` (an ASC id).
`get_suggestions(term, country="us")` matches `ITunesSearchService.search_apps`;
the old `locale=` kwarg is still accepted for one release (`en_us → us`). An empty
result logs a warning with term + country, so a silent `[]` can never hide again.

A refused request or an unreadable body raises `ITunesSearchError`, as for `/search` below; `[]` means that Apple has no
hints ([bug 090](bugs/090-failed-hints-lookup-scores-popularity-zero.md)). Apple also throttles with an empty answer and
status 200, which cannot be told apart from that.

## iTunes Search API (Ranking)

**File**: `backend/app/services/keywords/itunes_search.py` — `ITunesSearchService`

```
GET https://itunes.apple.com/search
    ?term=<keyword>&country=<code>&media=software&limit=200
```

Returns up to 200 app results in ranked order. The rank of the user's app = its position in results (1-indexed). If the app doesn't appear in top 200, rank is `null`.

A refusal, a timeout or an unusable body (not JSON, an `errorMessage`, no proper `results` list) raises `ITunesSearchError` for `/search` and
`/lookup` alike, so a failure is never read as "no results" ([bug 068](bugs/068-failed-itunes-search-saved-as-unranked.md)).
REST answers 502, MCP a `ToolError`, both with the same fixed text. Exceptions: app icons are optional, so a failed icon
lookup is skipped.

## Keyword Ranking Tracker

**File**: `backend/app/services/keywords/tracker.py` — `KeywordRankingTracker`

Each keyword is checked in the home store of its language (`storefront_for_locale`: `de-DE` in Germany), or in every
territory passed to the refresh (at most 10). One search per term and country gives everything ([spec 034](specs/034-country-rank-tracking-with-rivals.md)):

| From the 200 results | Stored as |
|---|---|
| Our rank | `keyword_ranking`, one row per tracking of the term |
| The rank of every registered competitor | `competitor_ranking` |
| Popularity estimate and difficulty | `keyword_intel_cache`, source `serp`, the country as `locale` ([010](010-keyword-intelligence.md)) |

- One refresh makes at most 250 searches, the longest unchecked first. `remaining` says how many of the
  others are due, which means not checked for 12 hours; refresh again until it is 0.
- A failed search writes no row, so the last known rank stays. After five failures in a row the rest is left for later: Apple
  blocks by IP address. A failed search queues as if it had been checked, so a term that Apple always refuses cannot stop every run. The refresh is an error when every search failed.
- The search API orders a few places differently from the App Store on a device. Compare trends, not single places.

**One country per line.** `services/keywords/tracked.py` builds the list, the visibility scores and the competitor comparison from
stored rows, for REST and MCP. All values of a line belong to one country: the home store if a rank or a popularity is known
there, else the store measured last. With `?country=AT` only the keywords of that country are listed, with its values.

- Rank change = `previous_rank - latest_rank` in that country (positive = improved). `movement` is `entered` or `left` when only
  one of the two checks found the app.
- An empty rank with a `checked_at` means "not in the top 200", without one "never checked".

**Visibility score** (`visibility_score.py`), 0-100 per country: the share of the searches for the tracked keywords that lead to the
app's places. A rank weighs `1 - ln(rank) / ln(201)`: first place 1, tenth 0.57, 200th 0. Each keyword counts by its popularity.
Keywords without a check or a popularity are left out. This is our own estimate.

## Cross-Localization

**File**: `backend/app/services/keywords/cross_localization.py`

Apple's own table, taken on 2026-12-23: 175 storefronts, 50 locales, 311 pairs, the default language first
([languages per storefront](https://developer.apple.com/help/app-store-connect/reference/app-information/app-store-localizations/),
[locale codes](https://developer.apple.com/documentation/appstoreconnectapi/managing-metadata-in-your-app-by-using-locale-shortcodes)).
`STOREFRONT_LOCALES` holds it; the REST and MCP list is derived from it.

```
US: en-US, ar-SA, zh-Hans, zh-Hant, fr-FR, ko, pt-BR, ru, es-MX, vi
DE: de-DE, en-GB        GB: en-GB        JP: ja, en-US
```

**Known limit.** Apple calls these "supported languages". It does not say that the keyword field is indexed for each
one. That a storefront also reads the keywords of its additional languages is ASO practice, not an Apple statement.

`en-US` is listed only for the US and Japan. An app with `en-US` but no `en-GB` has no listed English text in Germany.

| Lookup | Rule |
|---|---|
| `storefront_for_locale` | Home storefront: `HOME_STOREFRONT` (`vi → VN`, `uk → UA`, `bn-BD → IN`), else the region in the code |
| `main_locale` | The language a storefront is about: `tr` for Turkey, although Apple's default there is `en-GB` |
| `canonical_locale` | Our old codes `nl`, `ar`, `nb` mean `nl-NL`, `ar-SA`, `no`, and the Search tab's `jp-JP`, `gb-GB` and so on mean the real ones; case and `_` do not matter. New keywords are stored with Apple's code; old rows stay, and count as duplicates |
| `same_language` | Whether text serves both locales untranslated: yes for `pt-BR` and `pt-PT`, no for `zh-Hans` and `zh-Hant` |

The matrix UI shows storefront × locale. Columns come from the API, the most widely listed locale first. A search
narrows rows and columns.

## Data Model

```
keyword (text, locale, popularity, popularity_updated_at)
    ↑ unique on (text, locale)

keyword_tracking (app_id FK, keyword_id FK)
    ↑ unique on (app_id, keyword_id) — tracks which keywords a user monitors for an app

keyword_ranking (tracking_id FK, territory_id FK, rank, recorded_at)
    ↑ historical rank records (one per tracking check, one per imported day); the newest recorded_at is current

competitor_ranking (tracking_id FK, competitor_id FK, territory_id FK, rank, recorded_at)
    ↑ a competitor's rank from the same search; deleted with the keyword or the competitor

keyword_locale_index (locale, territory_code, is_indexed)
    ↑ the cross-localization map

competitor_app (app_id FK, asc_app_id, name, bundle_id)
    ↑ competitor apps tracked relative to user's app
```

## API Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/api/v1/keywords/suggestions?term=...` | Autocomplete suggestions |
| `GET` | `/api/v1/keywords/cross-localization` | Full cross-locale matrix (public) |
| `GET` | `/api/v1/apps/{id}/keywords?country=DE` | List tracked keywords, each with the values of one country |
| `GET` | `/api/v1/apps/{id}/keywords/visibility` | Visibility score and keyword counts per country |
| `POST` | `/api/v1/apps/{id}/keywords` | Add keyword to track |
| `POST` | `/api/v1/apps/{id}/keywords/import` | Add up to 500 keywords with popularity, difficulty and ranks, see [010](010-keyword-intelligence.md#import-from-astro-and-other-tools-spec-033) |
| `DELETE` | `/api/v1/apps/{id}/keywords/{tracking_id}` | Stop tracking |
| `GET` | `/api/v1/apps/{id}/keywords/{tracking_id}/rankings` | Rank history |
| `POST` | `/api/v1/apps/{id}/keywords/refresh` | Check ranks; `?territories=AT` for other countries than the home stores |
| `GET` | `/api/v1/apps/{id}/competitors` | List competitor apps |
| `POST` | `/api/v1/apps/{id}/competitors` | Add competitor |
| `DELETE` | `/api/v1/apps/{id}/competitors/{id}` | Remove competitor |
| `POST` | `/api/v1/apps/{id}/competitors/{id}/keywords` | Our rank and the competitor's per keyword, from the last refresh (no search) |

## Frontend Components

**File**: `frontend/src/pages/KeywordsPage.tsx` — 4 tabs (Tracked with score cards, country filter and movers, Search, Cross-Localization, Competitors)
**File**: `frontend/src/components/keywords/RankHistoryChart.tsx` — Mantine Charts line chart, Y-axis inverted (rank 1 at top)
**File**: `frontend/src/components/keywords/CrossLocalizationMatrix.tsx` — Territory × locale grid

## Listing Optimizer (spec 019)

The workflow on top of keyword data and [010](010-keyword-intelligence.md)'s free hints provider.
Nothing here writes to App Store Connect: localize returns a bulk-preview payload, applied through
the existing `bulk/apply`.

| Step | REST (`/api/v1/apps/{id}/…`) | What it does |
|---|---|---|
| Brainstorm | `GET`/`POST listing/brainstorm` | `using` (own listing n-grams) vs `missing` (scored, not in listing), per-locale native variants. A term with a failed lookup has `null` popularity or difficulty and `null` value, is never `missing` or proposed, and counts in `unscored`; if no term could be scored, the run is an error and the stored result stays. Runs in the background after apps sync for apps without one |
| Gaps | `GET listing/gaps`, `POST listing/rankings/refresh` | Keyword × market grid; `missing_localized` when the term ranks poorly and its variant is absent, never for a rank that was not checked (`checked`). Refresh covers live storefronts, capped by `MAX_TRACKED_TERRITORIES` |
| Propose | `POST listing/proposals` | LLM → 3 name/subtitle/keyword sets, invalid ones dropped, Σ popularity vs current; counts against the monthly AI cap |
| Localize | `POST listing/localize` | Chosen set → live locales in batches of 4 (`remaining_locales`); respects `editable_fields`; saves a `listing_drafts` row |
| Export | `GET metadata/export?source=current\|proposal` | Per-locale JSON download |

Candidates and variants are `keyword_intel_cache` rows with sources `listing_brainstorm` / `listing_variant`.
UI: `frontend/src/pages/ListingOptimizer.tsx`. Service: `backend/app/services/listing/service.py`.

## Future: Apple Search Ads Integration

Apple Search Ads API provides keyword popularity scores (0-100) — the same data visible in App Store Connect's "Search Ads" keyword planner. This requires:
1. A separate Apple Search Ads account (free to create)
2. OAuth2 credentials (different from ASC API keys)
3. `GET /v5/keywords/targeting/search?searchTerm=<term>` endpoint

Tracked in task T-006.