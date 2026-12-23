"""Free keyword intel from Apple's public search hints (spec 014) and iTunes search (spec 032).

Scores are a relative ranking, not search volume — Apple publishes volume only via ASA.
"""

from __future__ import annotations

import logging
import math
import statistics
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Container, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.stopwords import stopwords_for_locales
from app.data.storefronts import DEFAULT_COUNTRY
from app.models.app import App
from app.models.keyword import Keyword, KeywordTracking
from app.models.keyword_intel import KeywordIntelCache
from app.models.metadata import AppMetadataLocalization
from app.schemas.keyword_intel import (
    FreeScoreOut,
    FreeTermScore,
    MinedCandidate,
    PackFieldsOut,
    VariantPickOut,
)
from app.services.keyword_intel.base import (
    ASA_RECOMMENDATIONS_SOURCE,
    AUDIENCE_SOURCE,
    IMPORT_SOURCE,
    SERP_SOURCE,
    KeywordIntel,
    KeywordIntelProvider,
    PopularityRow,
    pick_popularity,
    pick_popularity_row,
)
from app.services.keyword_intel.packer import (
    PackCandidate,
    bulk_preview_payload,
    pack_storefront,
)
from app.services.keyword_intel.tokenize import core_words, covers_core, mentions_core, ngrams, words
from app.services.keywords.concurrency import REFRESH_CONCURRENCY, gather_bounded
from app.services.keywords.cross_localization import (
    get_indexed_locales_for_territory,
    same_language,
    storefront_for_locale,
)
from app.services.keywords.itunes_search import ITunesSearchError, ITunesSearchService
from app.services.keywords.suggestions import ITunesSuggestionsService

logger = logging.getLogger(__name__)

SOURCE_NAME = "free_hints"

# Hint calls are the budget driver (up to len(term) per term), so terms per call are capped.
MAX_FREE_TERMS = 25
MAX_PACK_TERMS = 10
MAX_PACK_LOCALES = 4
# Hard bound on hint calls per term: tracked keywords may be up to 255 chars, and a match
# this deep would score near the floor anyway.
MAX_PREFIX_PROBES = 20
DIFFICULTY_TOP_N = 10
AUDIENCE_TOP_N = 50
# Far above any real sum, so that a score is close to Apple's for the same term (docs/010).
AUDIENCE_CEILING = 10**10
# An app counts with no more ratings than all the others together, or than this.
AUDIENCE_APP_RATINGS = 100_000
UNDERSERVED_MIN_HINTS = 50
UNDERSERVED_MAX_AUDIENCE = 20
MINING_MAX_NGRAM = 2
LISTING_MAX_NGRAM = 3
MAX_MINED_CANDIDATES = 30
SEED_EXPANSION_TOP = 3
MAX_EXPANSION_TERMS = 10
# Hints also list app titles ("wim hof method: breathwork"); a search term has no colon.
APP_TITLE_MARK = ":"

RATING_COUNT_CEILING = 1_000_000
RATING_WEIGHT = 0.6

HINT_CACHE_TTL_SECONDS = 24 * 3600
HINT_CACHE_MAX_ENTRIES = 5000

DEFAULT_STOREFRONT = DEFAULT_COUNTRY.upper()

# Every packed foreign locale is a paid translation per term. Where Apple lists more languages than
# a default pack should pay for, only these are packed unasked, most useful first.
AUTO_PACK_LOCALES: dict[str, tuple[str, ...]] = {
    "US": (
        "en-US", "es-MX", "fr-FR", "pt-BR", "zh-Hans", "zh-Hant", "ko", "vi", "ar-SA", "ru",
    ),
    "EG": ("en-GB", "ar-SA"),
    "ES": ("es-ES", "en-GB"),
    "IN": ("en-GB", "hi"),
    "RU": ("ru", "en-GB"),
}


class _Suggestions(Protocol):
    async def get_suggestions(self, term: str, country: str = ...) -> list[str]: ...


class _Search(Protocol):
    async def search_apps(self, term: str, country: str = ..., limit: int = ...) -> list[dict]: ...


# Read once per storefront and passed to ``pick_popularity`` together with the live audience.
STORED_POPULARITY_SOURCES = (ASA_RECOMMENDATIONS_SOURCE, IMPORT_SOURCE)

VariantSource = Callable[[str, str], Awaitable[list[str]]]

_hint_cache: dict[tuple[str, str], tuple[float, int]] = {}


def clear_hint_cache() -> None:
    _hint_cache.clear()


def _default_services() -> tuple[_Suggestions, _Search]:
    return ITunesSuggestionsService(), ITunesSearchService()


def prefix_depth_score(prefix_len: int, term_len: int, *, position: int, list_size: int) -> int:
    """Shorter matching prefix always outranks a longer one; list position only orders
    within one prefix length, because its contribution stays below one depth step."""
    rank_fraction = 1 - position / max(list_size, 1)
    return max(1, round(100 * ((term_len - prefix_len) + rank_fraction) / term_len))


def organic_difficulty(rating_counts: Sequence[int], titles: Sequence[str], term: str) -> int:
    median = statistics.median(rating_counts) if rating_counts else 0
    rating_part = min(1.0, math.log10(1 + median) / math.log10(1 + RATING_COUNT_CEILING))
    core = core_words(term)
    title_share = (
        sum(covers_core(title, core) for title in titles) / len(titles) if titles else 0.0
    )
    return round(100 * (RATING_WEIGHT * rating_part + (1 - RATING_WEIGHT) * title_share))


def rating_count(result: dict) -> int:
    return int(result.get("rating_count") or 0)


def results_difficulty(results: Sequence[dict], term: str) -> tuple[int, list[str]]:
    results = results[:DIFFICULTY_TOP_N]
    titles = [r.get("name") or "" for r in results]
    return organic_difficulty([rating_count(r) for r in results], titles, term), titles


def audience_score(results: Sequence[dict], term: str, exclude_app_id: str | None = None) -> int:
    """How many people use apps that carry the term in their title, on a log scale."""
    core = core_words(term)
    counts = sorted(
        rating_count(r) for r in results
        if (exclude_app_id is None or r.get("app_id") != exclude_app_id)
        and mentions_core(r.get("name"), core)
    )
    if not counts:
        return 0
    *others, largest = counts
    audience = sum(others) + min(largest, max(sum(others), AUDIENCE_APP_RATINGS))
    return min(100, round(100 * math.log10(1 + audience) / math.log10(AUDIENCE_CEILING)))


def is_underserved(hints: int | None, audience: int | None) -> bool:
    """People type the term, but hardly any used app carries it."""
    return (
        hints is not None and hints >= UNDERSERVED_MIN_HINTS
        and audience is not None and audience <= UNDERSERVED_MAX_AUDIENCE
    )


CachedRows = Mapping[str, Sequence[KeywordIntelCache]]


@dataclass(frozen=True, slots=True)
class SearchScore:
    """What one search says about a term; all ``None`` when it failed, because 0 would make the
    term look like the easiest target."""

    difficulty: int | None = None
    audience: int | None = None
    # Including the app the score is for, for values that several apps share.
    shared_audience: int | None = None
    titles: list[str] = field(default_factory=list)


@dataclass(slots=True)
class VariantPick:
    best: str
    score: int | None
    alternatives: list[str] = field(default_factory=list)
    not_searched_here: bool = False


def pick_variant(scored: dict[str, int | None]) -> VariantPick:
    """A failed lookup (``None``) loses to a positive score but beats 0: that variant may be searched."""
    ranked = sorted(scored.items(), key=lambda kv: (-(kv[1] or 0), kv[1] is not None))
    best, score = ranked[0]
    return VariantPick(
        best=best,
        score=score,
        alternatives=[term for term, _ in ranked[1:]],
        not_searched_here=score == 0,
    )


def mine_titles(
    titles: Iterable[str],
    stopwords: frozenset[str],
    brand: str | None,
    limit: int = MAX_MINED_CANDIDATES,
) -> list[MinedCandidate]:
    counts: Counter[str] = Counter()
    for title in titles:
        counts.update(set(ngrams(title, MINING_MAX_NGRAM, stopwords, brand)))
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
    return [MinedCandidate(term=t, count=c) for t, c in ranked]


def extract_listing_terms(
    *,
    name: str | None,
    subtitle: str | None,
    keywords: str | None,
    description: str | None,
    stopwords: frozenset[str],
    brand: str | None,
) -> set[str]:
    terms: set[str] = set()
    for text in (name, subtitle, keywords, description):
        terms.update(ngrams(text, LISTING_MAX_NGRAM, stopwords, brand))
    return terms


def brand_token(app_name: str | None) -> str | None:
    tokens = words(app_name)
    return tokens[0] if tokens else None


def storefront_stopwords(storefront: str) -> frozenset[str]:
    return stopwords_for_locales(get_indexed_locales_for_territory(storefront))


def default_pack_locales(storefront: str, live: Container[str], source_locale: str) -> list[str]:
    """The app's live locales that Apple lists for the storefront. Without any: the listed locale in
    the source language (en-GB for an en-US app in Germany), which needs no paid translation."""
    listed = get_indexed_locales_for_territory(storefront)
    chosen = [loc for loc in AUTO_PACK_LOCALES.get(storefront, listed) if loc in live]
    if chosen:
        return chosen[:MAX_PACK_LOCALES]
    readable = [loc for loc in listed if same_language(loc, source_locale)]
    return (readable or listed)[:1]


class FreeKeywordIntel:
    def __init__(self, suggestions: _Suggestions | None = None, search: _Search | None = None) -> None:
        default_suggestions, default_search = _default_services()
        self._suggestions = suggestions or default_suggestions
        self._search = search or default_search

    async def popularity(self, term: str, storefront: str) -> int | None:
        """``None`` when a lookup failed: walking on would score the term too low or as unsearched."""
        normalized = term.casefold().strip()
        key = (normalized, storefront.upper())
        cached = _hint_cache.get(key)
        if cached is not None and time.monotonic() - cached[0] < HINT_CACHE_TTL_SECONDS:
            return cached[1]

        score = 0
        saw_hints = False
        for prefix_len in range(1, min(len(normalized), MAX_PREFIX_PROBES) + 1):
            if normalized[prefix_len - 1].isspace():
                continue
            try:
                found = await self._suggestions.get_suggestions(
                    normalized[:prefix_len], storefront.lower(),
                )
            except ITunesSearchError:
                return None
            hints = [h.casefold().strip() for h in found]
            saw_hints = saw_hints or bool(hints)
            # Apple lists "breathing app" rather than the bare head term "breathing",
            # so a hint that starts with the whole term counts as the term itself.
            position = next(
                (i for i, h in enumerate(hints) if h == normalized or h.startswith(normalized + " ")),
                None,
            )
            if position is not None:
                score = prefix_depth_score(
                    prefix_len, len(normalized), position=position, list_size=len(hints),
                )
                break

        # Apple also throttles with an empty answer; a walk that saw no hints at all is most
        # likely that, and caching its 0 would mark terms unsearched for a day.
        if saw_hints:
            _hint_cache.pop(key, None)
            while len(_hint_cache) >= HINT_CACHE_MAX_ENTRIES:
                del _hint_cache[next(iter(_hint_cache))]
            _hint_cache[key] = (time.monotonic(), score)
        return score

    async def top_results(self, term: str, storefront: str) -> list[dict]:
        return (await self._search.search_apps(
            term, storefront.lower(), limit=AUDIENCE_TOP_N,
        ))[:AUDIENCE_TOP_N]

    async def search_score(
        self, term: str, storefront: str, *, exclude_app_id: str | None = None,
    ) -> SearchScore:
        try:
            results = await self.top_results(term, storefront)
        except ITunesSearchError:
            return SearchScore()
        difficulty, titles = results_difficulty(results, term)
        return SearchScore(
            difficulty=difficulty,
            audience=audience_score(results, term, exclude_app_id),
            shared_audience=audience_score(results, term),
            titles=titles,
        )

    async def score_terms(
        self,
        terms: Sequence[str],
        storefront: str,
        *,
        cached: CachedRows | None = None,
        exclude_app_id: str | None = None,
        brand: str | None = None,
        extra_titles: Iterable[str] = (),
    ) -> FreeScoreOut:
        """``cached``: the app's rows from ``cached_popularity``; ``exclude_app_id``: its track id."""
        async def one(term: str) -> tuple[FreeTermScore, list[str]]:
            hints = await self.popularity(term, storefront)
            found = await self.search_score(term, storefront, exclude_app_id=exclude_app_id)
            rows = (cached or {}).get(term.casefold(), ())
            popularity, source = popularity_of(term, storefront, rows, found.audience)
            return FreeTermScore(
                term=term,
                storefront=storefront,
                popularity=popularity,
                popularity_source=source,
                hints_popularity=hints,
                asa_popularity=next(
                    (r.volume_score for r in rows if r.source == ASA_RECOMMENDATIONS_SOURCE), None,
                ),
                audience=found.audience,
                shared_audience=found.shared_audience,
                difficulty=found.difficulty,
                underserved=is_underserved(hints, found.audience),
            ), found.titles

        results = await gather_bounded(terms, one, concurrency=REFRESH_CONCURRENCY)
        all_titles = [t for _, titles in results for t in titles]
        all_titles.extend(extra_titles)
        return FreeScoreOut(
            storefront=storefront,
            scores=[score for score, _ in results],
            candidates=mine_titles(all_titles, storefront_stopwords(storefront), brand),
        )

    async def pick_best_variant(self, variants: Sequence[str], locale: str, storefront: str) -> VariantPick:
        storefronts = list(dict.fromkeys([storefront, storefront_for_locale(locale)]))

        async def mean_score(variant: str) -> int | None:
            scores = [await self.popularity(variant, s) for s in storefronts]
            return None if None in scores else round(statistics.mean(scores))

        scores = await gather_bounded(variants, mean_score, concurrency=REFRESH_CONCURRENCY)
        return pick_variant(dict(zip(variants, scores)))

    async def seed_expansion(
        self, seeds: Sequence[str], storefront: str, *, exclude: set[str],
    ) -> dict[str, int]:
        """Completions of each whole validated term (a short prefix returns the store's
        generic top searches). A completion is searched no more than its seed, so it scores
        the seed's (cached) popularity scaled by its rank in the seed's hint list."""
        found: dict[str, int] = {}
        for seed in seeds:
            prefix = seed.casefold().strip()
            seed_score = await self.popularity(prefix, storefront)
            if seed_score is None:
                continue
            try:
                hints = await self._suggestions.get_suggestions(prefix, storefront.lower())
            except ITunesSearchError:
                continue
            for position, hint in enumerate(hints):
                term = hint.casefold().strip()
                if (
                    term == prefix or not term.startswith(prefix) or APP_TITLE_MARK in term
                    or term in exclude or term in found
                ):
                    continue
                rank_fraction = 1 - position / len(hints)
                found[term] = max(1, round(seed_score * rank_fraction))
                if len(found) >= MAX_EXPANSION_TERMS:
                    return found
        return found

    async def build_pack(
        self,
        *,
        terms: Sequence[str],
        storefront: str,
        source_locale: str,
        locales: Sequence[str],
        variants_for: VariantSource,
        names_by_locale: dict[str, str | None],
        subtitles_by_locale: dict[str, str | None],
        spent_texts: Sequence[str | None] = (),
        cached: CachedRows | None = None,
        exclude_app_id: str | None = None,
    ) -> PackFieldsOut:
        picks_out: list[VariantPickOut] = []
        warnings: list[str] = []
        expansion_out: dict[str, list[str]] = {}
        candidates_by_locale: dict[str, list[PackCandidate]] = {}

        for locale in locales:
            needs_translation = not same_language(locale, source_locale)
            # Sequential: variants_for may share the caller's DB session (translation cache).
            variants = [
                await variants_for(term, locale) if needs_translation else [term]
                for term in terms
            ]
            untranslated = [term for term, found in zip(terms, variants) if not found]
            if untranslated:
                warnings.append(
                    f"{locale}: no translation for {', '.join(untranslated)}; packed as-is"
                )
            variants = [found or [term] for term, found in zip(terms, variants)]

            async def pick(term_variants: list[str], locale: str = locale) -> VariantPick:
                return await self.pick_best_variant(term_variants, locale, storefront)

            picks = await gather_bounded(variants, pick, concurrency=REFRESH_CONCURRENCY)
            picks_out.extend(
                VariantPickOut(
                    source_term=term, locale=locale, best=p.best, score=p.score,
                    alternatives=p.alternatives, not_searched_here=p.not_searched_here,
                )
                for term, p in zip(terms, picks)
            )
            validated = sorted((p for p in picks if p.score), key=lambda p: -p.score)
            looked_up = {
                p.best: await self.popularity(p.best, storefront) for p in validated
            }
            unknown = [
                term for term, p in zip(terms, picks)
                if p.score is None or (p.score and looked_up[p.best] is None)
            ]
            if unknown:
                warnings.append(
                    f"{locale}: popularity lookup failed for {', '.join(unknown)}; left out"
                )
            searched = [term for term, score in looked_up.items() if score is not None]
            expansion = await self.seed_expansion(
                searched[:SEED_EXPANSION_TOP], storefront, exclude=set(searched),
            )
            expansion_out[locale] = list(expansion)
            searched += expansion

            async def candidate(term: str) -> PackCandidate | None:
                found = await self.search_score(term, storefront, exclude_app_id=exclude_app_id)
                if found.difficulty is None:
                    return None
                rows = (cached or {}).get(term.casefold(), ())
                popularity, _ = popularity_of(term, storefront, rows, found.audience)
                # People do type the term, so no matching app only puts it last.
                return PackCandidate(term, max(popularity or 0, 1), found.difficulty)

            scored = await gather_bounded(searched, candidate, concurrency=REFRESH_CONCURRENCY)
            failed = [term for term, found in zip(searched, scored) if found is None]
            if failed:
                warnings.append(
                    f"{locale}: App Store search failed for {', '.join(failed)}; left out"
                )
            candidates_by_locale[locale] = [c for c in scored if c is not None]

        fields = pack_storefront(
            candidates_by_locale,
            names_by_locale=names_by_locale,
            subtitles_by_locale=subtitles_by_locale,
            spent_texts=spent_texts,
        )
        return PackFieldsOut(
            storefront=storefront,
            picks=picks_out,
            expansion=expansion_out,
            values_by_locale=fields,
            bulk_preview=bulk_preview_payload(fields),
            warnings=warnings,
        )


def popularity_of(
    term: str, storefront: str, rows: Iterable[KeywordIntelCache], audience: int | None,
) -> tuple[int | None, str | None]:
    live = KeywordIntel(term, storefront, AUDIENCE_SOURCE, volume_score=audience)
    return pick_popularity([*rows, live], datetime.now(timezone.utc))


async def cached_popularity(session: AsyncSession, app_id: int, storefront: str) -> CachedRows:
    """The app's stored rows that ``pick_popularity`` prefers over a live score, by folded term.
    Oldest first: among spellings that differ in case, it takes the last row of a source."""
    rows = await session.execute(
        select(KeywordIntelCache).where(
            KeywordIntelCache.app_id == app_id,
            KeywordIntelCache.source.in_(STORED_POPULARITY_SOURCES),
            KeywordIntelCache.locale == storefront,
        ).order_by(KeywordIntelCache.fetched_at)
    )
    by_term: dict[str, list[KeywordIntelCache]] = {}
    for row in rows.scalars():
        by_term.setdefault(row.keyword.casefold(), []).append(row)
    return by_term


@dataclass(frozen=True, slots=True)
class StoredIntel:
    popularity: PopularityRow | None
    difficulty: int | None


async def stored_intel(session: AsyncSession, app_id: int) -> dict[tuple[str, str], StoredIntel]:
    """The cached popularity to believe and the newest difficulty for each folded term and
    storefront of the app."""
    by_term: dict[tuple[str, str], list[PopularityRow]] = {}
    difficulty: dict[tuple[str, str], int] = {}
    for row in (await session.execute(select(KeywordIntelCache).where(
        KeywordIntelCache.app_id == app_id,
        KeywordIntelCache.source.in_((*STORED_POPULARITY_SOURCES, SERP_SOURCE, SOURCE_NAME)),
    ).order_by(KeywordIntelCache.fetched_at))).scalars():
        key = (row.keyword.casefold(), row.locale)
        rows = by_term.setdefault(key, [])
        if row.difficulty_score is not None:
            difficulty[key] = row.difficulty_score
        if row.source == SOURCE_NAME:
            # The row's own score may be Apple's at the time; the audience is kept beside it.
            rows.append(KeywordIntel(
                row.keyword, row.locale, AUDIENCE_SOURCE,
                volume_score=(row.extra or {}).get("audience"), fetched_at=row.fetched_at,
            ))
        else:
            rows.append(row)
    now = datetime.now(timezone.utc)
    return {
        key: StoredIntel(pick_popularity_row(rows, now), difficulty.get(key))
        for key, rows in by_term.items()
    }


async def listing_terms_from_lookup(
    track_id: str,
    storefront: str,
    *,
    stopwords: frozenset[str],
    brand: str | None,
    include_description: bool = True,
) -> set[str]:
    """iTunes lookup carries no subtitle or keyword field: name + description only."""
    found = await ITunesSearchService().lookup_apps([track_id], storefront.lower())
    if not found:
        return set()
    return extract_listing_terms(
        name=found[0].get("trackName"), subtitle=None, keywords=None,
        description=found[0].get("description") if include_description else None,
        stopwords=stopwords, brand=brand,
    )


async def own_listing_terms(
    session: AsyncSession, app: App, locale: str, *, include_description: bool = True,
) -> set[str]:
    """The ``using`` set: the app's own listing as n-grams, from the ASC snapshot when synced."""
    stopwords = stopwords_for_locales([locale])
    brand = brand_token(app.name)
    rows = (await session.execute(
        select(AppMetadataLocalization).where(
            AppMetadataLocalization.app_id == app.id,
            AppMetadataLocalization.locale == locale,
        )
    )).scalars().all()
    by_kind = {r.kind: r for r in rows}
    if not by_kind:
        return await listing_terms_from_lookup(
            app.asc_app_id, storefront_for_locale(locale), stopwords=stopwords, brand=brand,
            include_description=include_description,
        )
    info, version = by_kind.get("app_info"), by_kind.get("version")
    return extract_listing_terms(
        name=info.name if info else None,
        subtitle=info.subtitle if info else None,
        keywords=version.keywords if version else None,
        description=version.description if version and include_description else None,
        stopwords=stopwords,
        brand=brand,
    )


def _keep_last_known(row: KeywordIntel, stored: KeywordIntelCache | None) -> None:
    if stored is None:
        return
    if row.volume_score is None:
        row.volume_score, row.popularity_source = stored.volume_score, stored.popularity_source
    if row.raw_score is None:
        row.raw_score = stored.raw_score
    if row.difficulty_score is None:
        row.difficulty_score = stored.difficulty_score
        row.extra = stored.extra or row.extra
        # The kept audience is as old as that, also beside a new popularity from Apple.
        row.fetched_at = stored.fetched_at


class FreeIntelProvider(KeywordIntelProvider):
    """Scores the app's tracked keywords in each keyword locale's primary storefront."""

    name = SOURCE_NAME

    def __init__(self) -> None:
        self._shared_by_keyword_id: dict[int, int] = {}

    async def fetch(self, *, app_id: int, session: AsyncSession, **_: Any) -> list[KeywordIntel]:
        app = (await session.execute(select(App).where(App.id == app_id))).scalar_one_or_none()
        if app is None:
            return []
        keywords = (await session.execute(
            select(Keyword)
            .join(KeywordTracking, KeywordTracking.keyword_id == Keyword.id)
            .where(KeywordTracking.app_id == app_id)
            .order_by(KeywordTracking.created_at.desc())
            .limit(MAX_FREE_TERMS)
        )).scalars().all()

        by_storefront: dict[str, list[Keyword]] = {}
        for keyword in keywords:
            by_storefront.setdefault(storefront_for_locale(keyword.locale), []).append(keyword)

        stored = {(row.keyword, row.locale): row for row in (await session.execute(
            select(KeywordIntelCache).where(
                KeywordIntelCache.app_id == app_id, KeywordIntelCache.source == SOURCE_NAME,
            )
        )).scalars()}

        intel = FreeKeywordIntel()
        brand = brand_token(app.name)
        rows: list[KeywordIntel] = []
        answered = False
        for storefront, group in by_storefront.items():
            result = await intel.score_terms(
                # One text tracked in two locales of a storefront shares one cache row.
                list(dict.fromkeys(k.text for k in group)), storefront,
                cached=await cached_popularity(session, app_id, storefront),
                exclude_app_id=app.asc_app_id,
                brand=brand,
            )
            for score in result.scores:
                row = KeywordIntel(
                    keyword=score.term,
                    locale=storefront,
                    source=SOURCE_NAME,
                    volume_score=score.popularity,
                    difficulty_score=score.difficulty,
                    raw_score=score.hints_popularity,
                    popularity_source=score.popularity_source,
                    extra={"audience": score.audience, "underserved": score.underserved},
                )
                if score.hints_popularity is not None or score.difficulty is not None:
                    answered = True
                if score.hints_popularity is None or score.difficulty is None:
                    self.failed_lookups += 1
                    _keep_last_known(row, stored.get((score.term, storefront)))
                if row.volume_score is not None or row.difficulty_score is not None:
                    rows.append(row)
            shared = {s.term: s.shared_audience for s in result.scores}
            self._shared_by_keyword_id.update(
                (k.id, shared[k.text]) for k in group if shared[k.text] is not None
            )
        if self.failed_lookups and not answered:
            raise ITunesSearchError
        return rows

    async def after_upsert(self, session: AsyncSession) -> None:
        """``Keyword`` rows are shared across apps, so they get the score that excludes no app."""
        if not self._shared_by_keyword_id:
            return
        now = datetime.now(timezone.utc)
        keywords = (await session.execute(
            select(Keyword).where(Keyword.id.in_(self._shared_by_keyword_id))
        )).scalars().all()
        for keyword in keywords:
            keyword.popularity = self._shared_by_keyword_id[keyword.id]
            keyword.popularity_updated_at = now
        await session.flush()
