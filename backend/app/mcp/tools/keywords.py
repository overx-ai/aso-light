"""MCP tools for keyword analysis — iTunes search/suggestions, keyword
tracking, ranking history, and competitor coverage.

Thin wrappers over the REST endpoints in ``app/api/v1/keywords.py`` —
every endpoint becomes a tool, preserving the same auth + ownership
chain through :func:`resolve_app`.
"""

from __future__ import annotations

from dataclasses import asdict

from fastmcp.exceptions import ToolError
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.v1.keywords import (
    COMPETITOR_KEYWORD_CAP,
    _build_tracking_response,
    _compute_competitor_keyword_matrix,
)
from app.core.config import settings
from app.data.storefronts import known_storefront
from app.mcp.context import get_user_id, resolve_app, session_scope
from app.mcp.server import mcp
from app.models.competitor import CompetitorApp
from app.models.keyword import Keyword, KeywordRanking, KeywordTracking
from app.models.metadata import AppMetadataLocalization
from app.models.territory import Territory
from app.schemas.keyword import (
    MAX_IMPORT_ROWS,
    CompetitorCreate,
    CompetitorKeywordResult,
    CompetitorResponse,
    CrossLocalizationEntry,
    KeywordCreate,
    KeywordImportOut,
    KeywordImportRow,
    KeywordPaidMetrics30d,
    KeywordRankingHistory,
    KeywordSuggestion,
    KeywordTrackingResponse,
    RankDataPoint,
    SearchResult,
)
from app.schemas.keyword_intel import (
    MAX_NICHE_SEEDS,
    FreeScoreOut,
    KeywordIntelOut,
    KeywordIntelRefreshOut,
    NicheScanOut,
    PackFieldsOut,
)
from app.services.keyword_intel.free import (
    DEFAULT_STOREFRONT,
    MAX_FREE_TERMS,
    MAX_PACK_LOCALES,
    MAX_PACK_TERMS,
    FreeKeywordIntel,
    brand_token,
    cached_popularity,
    default_pack_locales,
    tracked_popularity,
)
from app.services.keyword_intel.niche import NicheFinder
from app.services.keyword_intel.service import (
    DEFAULT_DAYS,
    DEFAULT_LIMIT,
    MAX_DAYS,
    MAX_LIMIT,
    UnknownProviderError,
    list_intel,
    run_providers,
)
from app.services.keywords.cross_localization import (
    canonical_locale,
    get_cross_localization_table,
    get_indexed_locales_for_territory,
    locale_spellings,
)
from app.services.keywords.importer import import_keywords
from app.services.keywords.itunes_search import (
    ITunesSearchService,
    is_valid_track_id,
)
from app.services.keywords.suggestions import ITunesSuggestionsService
from app.services.keywords.tracker import KeywordRankingTracker
from app.services.metadata.translate import build_translator, keyword_variants


# ---------------------------------------------------------------------------
# Suggestions / search / cross-localization (not app-scoped)
# ---------------------------------------------------------------------------


@mcp.tool(name="keywords_suggestions")
async def keyword_suggestions(
    term: str,
    country: str = "us",
    locale: str | None = None,
) -> list[KeywordSuggestion]:
    """Get autocomplete suggestions from iTunes hints API.

    ``country`` is a two-letter storefront code ("us", "de", …) and selects both
    the store and the language of the hints. ``locale`` is a deprecated alias
    ("en_us" → "us") that applies only while ``country`` is left at its "us"
    default — an explicit ``country`` always wins. An empty list means Apple has no
    hints; a failed request is an error.
    """
    if not term:
        raise ToolError("term must be non-empty")
    service = ITunesSuggestionsService()
    suggestions = await service.get_suggestions(term, country, locale=locale)
    return [KeywordSuggestion(term=s) for s in suggestions]


@mcp.tool(name="keywords_search")
async def keyword_search(
    term: str,
    country: str = "us",
) -> list[SearchResult]:
    """Search iTunes for apps ranking against a keyword term.

    An empty list means no app matched; a failed search is an error.
    """
    if not term:
        raise ToolError("term must be non-empty")
    service = ITunesSearchService()
    results = await service.search_apps(term, country)
    return [SearchResult(**r) for r in results]


@mcp.tool(name="keywords_cross_localization")
async def keyword_cross_localization() -> list[CrossLocalizationEntry]:
    """Which locales Apple lists for each of its 175 storefronts, the default language first.

    Apple calls these supported languages; it does not say that the keyword field is
    indexed for every one, so ``is_indexed`` is an assumption.
    """
    data = get_cross_localization_table()
    return [CrossLocalizationEntry(**entry) for entry in data]


# ---------------------------------------------------------------------------
# Tracked keywords (app-scoped)
# ---------------------------------------------------------------------------


@mcp.tool(name="keywords_list_for_app")
async def list_tracked_keywords(
    app_id: int, with_paid: bool = False,
) -> list[KeywordTrackingResponse]:
    """List every tracked keyword for an app.

    ``keyword.popularity_source`` says where the popularity comes from: ``asa`` or ``import``
    (Apple's own value) or ``audience`` (estimated from the ratings of matching apps).
    When ``with_paid=True``, joins each row with the 30-day ASA paid
    metrics from :func:`paid_organic_join`. The ``paid_metrics_30d`` field
    is populated only for terms with a matching ASA keyword and non-zero
    impressions; otherwise it stays ``None``. The default (``False``) is
    backward-compatible — no shape change for existing callers.
    """
    async with session_scope() as session:
        await resolve_app(app_id, session)
        result = await session.execute(
            select(KeywordTracking)
            .options(
                selectinload(KeywordTracking.keyword),
                selectinload(KeywordTracking.rankings),
            )
            .where(KeywordTracking.app_id == app_id)
            .order_by(KeywordTracking.created_at.desc(), KeywordTracking.id.desc())
        )
        trackings = result.scalars().all()
        popularity = await tracked_popularity(session, app_id, trackings)
        rows = [_build_tracking_response(t, popularity.get(t.id)) for t in trackings]

        if with_paid:
            from app.services.asa.joins import paid_organic_join

            paid = await paid_organic_join(
                session=session, app_id=app_id, user_id=get_user_id(), days=30,
            )
            paid_by_term = {p["term"].lower(): p for p in paid}
            for row in rows:
                match = paid_by_term.get((row.keyword.text or "").lower())
                if match is None or match["paid_impressions_30d"] == 0:
                    continue
                row.paid_metrics_30d = KeywordPaidMetrics30d(
                    impressions=match["paid_impressions_30d"],
                    taps=match["paid_taps_30d"],
                    installs=match["paid_installs_30d"],
                    spend_amount=float(match["paid_spend_30d"]),
                    spend_currency=match["paid_spend_currency"],
                )
        return rows


@mcp.tool(name="keywords_add")
async def add_tracked_keyword(
    app_id: int,
    text: str,
    locale: str = "en-US",
) -> KeywordTrackingResponse:
    """Start tracking a keyword for an app."""
    body = KeywordCreate(text=text, locale=canonical_locale(locale))
    async with session_scope() as session:
        await resolve_app(app_id, session)

        # Find or create the keyword row (shared across apps).
        keyword_result = await session.execute(
            select(Keyword).where(
                Keyword.text == body.text,
                Keyword.locale == body.locale,
            )
        )
        keyword = keyword_result.scalar_one_or_none()
        if keyword is None:
            keyword = Keyword(text=body.text, locale=body.locale)
            session.add(keyword)
            await session.flush()

        existing = await session.execute(
            select(KeywordTracking).join(Keyword, Keyword.id == KeywordTracking.keyword_id).where(
                KeywordTracking.app_id == app_id,
                Keyword.text == body.text,
                Keyword.locale.in_(locale_spellings(body.locale)),
            )
        )
        if existing.scalars().first() is not None:
            raise ToolError("Keyword is already being tracked for this app")

        tracking = KeywordTracking(app_id=app_id, keyword_id=keyword.id)
        session.add(tracking)
        await session.flush()

        reload_result = await session.execute(
            select(KeywordTracking)
            .options(
                selectinload(KeywordTracking.keyword),
                selectinload(KeywordTracking.rankings),
            )
            .where(KeywordTracking.id == tracking.id)
        )
        tracking = reload_result.scalar_one()
        return _build_tracking_response(tracking)


@mcp.tool(name="keywords_import")
async def import_tracked_keywords(
    app_id: int, rows: list[KeywordImportRow],
) -> KeywordImportOut:
    """Track up to 500 keywords per call, with values measured by another tool such as Astro.

    Each row has ``keyword`` and ``store`` (country code; "uk" and "gb" both mean the United
    Kingdom, "ua" is Ukraine) and optionally ``popularity``, ``difficulty`` (0-100), ``rank``
    and ``recorded_at`` (the date of the measurement, today if left out). Leave ``rank`` out if
    it is unknown; 1000 means "not ranked". From Astro pass ``popularity``, ``difficulty``,
    ``currentRanking`` as ``rank`` and ``lastUpdate`` as ``recorded_at``. Popularity above 5
    counts as Apple's own value until it is 30 days old. One imported rank is kept per keyword,
    country and day, so repeating an import is safe; a rank checked here on the same day or
    later stays the current one. Writes nothing to App Store Connect.
    """
    if not 1 <= len(rows) <= MAX_IMPORT_ROWS:
        raise ToolError(f"rows must hold between 1 and {MAX_IMPORT_ROWS} keywords")
    async with session_scope() as session:
        await resolve_app(app_id, session)
        return await import_keywords(session, app_id, rows)


@mcp.tool(name="keywords_remove")
async def remove_tracked_keyword(app_id: int, tracking_id: int) -> dict[str, str]:
    """Stop tracking a keyword for an app."""
    async with session_scope() as session:
        await resolve_app(app_id, session)
        result = await session.execute(
            select(KeywordTracking).where(
                KeywordTracking.id == tracking_id,
                KeywordTracking.app_id == app_id,
            )
        )
        tracking = result.scalar_one_or_none()
        if tracking is None:
            raise ToolError("Keyword tracking not found")

        await session.delete(tracking)
        await session.flush()
        return {"detail": "Keyword tracking removed"}


@mcp.tool(name="keywords_refresh_rankings")
async def refresh_keyword_rankings(app_id: int) -> dict[str, int]:
    """Refresh rankings for every tracked keyword on the app.

    Returns ``{"recorded": <count>, "failed": <count>}``. A failed iTunes search
    writes no ranking, so the last known rank stays. Errors when every search failed.
    """
    async with session_scope() as session:
        await resolve_app(app_id, session)
        tracker = KeywordRankingTracker(session)
        return asdict(await tracker.refresh_rankings(app_id))


@mcp.tool(name="keywords_get_rankings")
async def get_keyword_rankings(
    app_id: int,
    tracking_id: int,
) -> list[KeywordRankingHistory]:
    """Get ranking history for a tracked keyword, grouped by territory."""
    async with session_scope() as session:
        await resolve_app(app_id, session)

        tracking_result = await session.execute(
            select(KeywordTracking)
            .options(selectinload(KeywordTracking.keyword))
            .where(
                KeywordTracking.id == tracking_id,
                KeywordTracking.app_id == app_id,
            )
        )
        tracking = tracking_result.scalar_one_or_none()
        if tracking is None:
            raise ToolError("Keyword tracking not found")

        rankings_result = await session.execute(
            select(KeywordRanking, Territory.code)
            .join(Territory, Territory.id == KeywordRanking.territory_id)
            .where(KeywordRanking.tracking_id == tracking_id)
            .order_by(KeywordRanking.recorded_at)
        )
        rows = rankings_result.all()

        by_territory: dict[str, list[RankDataPoint]] = {}
        for ranking, territory_code in rows:
            by_territory.setdefault(territory_code, []).append(
                RankDataPoint(
                    date=ranking.recorded_at,
                    rank=ranking.rank,
                    territory_code=territory_code,
                )
            )

        return [
            KeywordRankingHistory(
                keyword_text=tracking.keyword.text,
                territory_code=tc,
                data_points=points,
            )
            for tc, points in by_territory.items()
        ]


# ---------------------------------------------------------------------------
# Keyword intelligence — volume/difficulty cache (app-scoped)
# ---------------------------------------------------------------------------


@mcp.tool(name="keyword_intel_list")
async def list_keyword_intel(
    app_id: int,
    keyword: list[str] | None = None,
    locale: str | None = None,
    source: str | None = None,
    limit: int = DEFAULT_LIMIT,
) -> list[KeywordIntelOut]:
    """Read the cached keyword-intel rows (volume + difficulty) for an app.

    Mirrors ``GET /apps/{app_id}/keyword-intel``: a pure cache read, newest
    first, optionally narrowed to specific ``keyword`` terms, a ``locale``, or
    a single ``source`` (``asa_search_terms``, ``asa_recommendations``, …).
    Call ``keyword_intel_refresh_providers`` first if the cache is cold.
    """
    if not 1 <= limit <= MAX_LIMIT:
        raise ToolError(f"limit must be between 1 and {MAX_LIMIT}")
    async with session_scope() as session:
        await resolve_app(app_id, session)
        return await list_intel(
            session,
            app_id,
            keywords=keyword,
            locale=locale,
            source=source,
            limit=limit,
        )


@mcp.tool(name="keyword_intel_refresh_providers")
async def refresh_keyword_intel_providers(
    app_id: int,
    provider: str | None = None,
    days: int = DEFAULT_DAYS,
) -> KeywordIntelRefreshOut:
    """Run the keyword-intel providers and upsert their rows into the cache.

    Mirrors ``POST /apps/{app_id}/keyword-intel/refresh``. Runs every
    registered provider unless ``provider`` names one. A provider that fails is
    reported in ``skipped_sources`` while the rest still run. ``failed_lookups``
    counts keywords whose App Store lookup failed; they keep their last known values.
    This is NOT ``keywords_refresh_rankings`` — that one re-scrapes iTunes SERP
    ranks for tracked keywords.
    """
    if not 1 <= days <= MAX_DAYS:
        raise ToolError(f"days must be between 1 and {MAX_DAYS}")
    async with session_scope() as session:
        await resolve_app(app_id, session)
        try:
            return await run_providers(
                session,
                app_id,
                days=days,
                provider=provider,
            )
        except UnknownProviderError as exc:
            raise ToolError(str(exc)) from exc


def _clean_terms(terms: list[str], cap: int) -> list[str]:
    cleaned = list(dict.fromkeys(t.strip() for t in terms if t and t.strip()))
    if not 1 <= len(cleaned) <= cap:
        raise ToolError(f"terms must hold between 1 and {cap} non-empty terms")
    return cleaned


def _clean_storefront(storefront: str) -> str:
    # get_suggestions silently falls back to US for an unknown storefront, which
    # would label US hints with the requested code.
    code = known_storefront(storefront)
    if code is None:
        raise ToolError(f"Unknown storefront {storefront!r}; expected an alpha-2 code like US")
    return code


@mcp.tool(name="keyword_intel_score_free")
async def score_free_keyword_intel(
    app_id: int,
    terms: list[str],
    storefront: str = DEFAULT_STOREFRONT,
    brand: str | None = None,
) -> FreeScoreOut:
    """Free popularity, organic difficulty and competitor title mining for a term list.

    ``popularity`` (0-100, relative, not a search count) is Apple Ads popularity where that
    is above its floor of 5, else ``audience``: the ratings of the top 50 results whose title
    carries all the term's words, without this app; ``popularity_source`` says which.
    ``hints_popularity`` is how early the search field suggests the term. ``underserved``
    marks terms people type while hardly any used app serves them. Difficulty uses the iTunes top 10 (rating counts,
    titles carrying all the term's words; filler like free/app/best is ignored). Each is
    null when its lookup failed, which says nothing about the term. ``candidates`` are
    1-2-grams mined from those titles and the app's registered competitors, minus stopwords
    and the brand token (default: first word of the app name). Nothing is tracked or
    written. Terms are capped per call.
    """
    cleaned = _clean_terms(terms, MAX_FREE_TERMS)
    storefront = _clean_storefront(storefront)
    async with session_scope() as session:
        app = await resolve_app(app_id, session)
        brand = brand or brand_token(app.name)
        competitor_titles = (await session.execute(
            select(CompetitorApp.name).where(CompetitorApp.app_id == app_id)
        )).scalars().all()
        cached = await cached_popularity(session, app_id, storefront)
        track_id = app.asc_app_id
    return await FreeKeywordIntel().score_terms(
        cleaned, storefront,
        cached=cached, exclude_app_id=track_id, brand=brand, extra_titles=competitor_titles,
    )


@mcp.tool(name="keyword_intel_niche_scan")
async def niche_scan(seeds: list[str], storefront: str = DEFAULT_STOREFRONT) -> NicheScanOut:
    """Find searched terms the store serves badly — app ideas, not tied to any app.

    Expands each seed into hint completions and its long tail ("seed a".."seed z"),
    keeps terms with hints popularity of at least 20, and checks the iTunes top 10:
    ``real_apps`` are on-title results with 1000+ ratings updated in the last 18 months,
    ``weak_apps`` are on-title results failing either bar, ``giants`` are 50k+ rating apps
    sharing the topic words. ``opportunity`` is popularity
    discounted by organic difficulty, and 0 when more than 2 real apps exist. Read-only;
    a scan of 3 seeds can take a few minutes because hint calls are throttled.
    """
    get_user_id()
    cleaned = _clean_terms(seeds, MAX_NICHE_SEEDS)
    return await NicheFinder().scan(cleaned, _clean_storefront(storefront))


@mcp.tool(name="keyword_intel_pack_fields")
async def pack_keyword_fields(
    app_id: int,
    terms: list[str],
    storefront: str = DEFAULT_STOREFRONT,
    source_locale: str = "en-US",
    locales: list[str] | None = None,
    name: str | None = None,
    subtitle: str | None = None,
) -> PackFieldsOut:
    """Validate native terms and pack keyword fields for one storefront. Never applies.

    Target locales must be ones Apple lists for the storefront: Germany lists de-DE and
    en-GB, so en-US text does not count there. Apple does not say that the keyword field is
    indexed for every listed locale. Default: up to 4 listed locales the app has metadata
    for, else the one in the source language. For US, IN, ES, RU and EG only the main ones
    are taken unasked, because every foreign locale costs one paid translation per term;
    ``warnings`` names the rest. Every term is translated into up to 3 native
    variants, each scored by search hints; the best wins, a term whose variants all
    miss is ``not_searched_here``. Hints for the top validated terms add
    ``expansion`` candidates. Fields are packed greedily by
    popularity x (1 - difficulty/100) per char into <=100 chars, skipping words in
    any name/subtitle and never repeating a word across the storefront's locales.
    ``name``/``subtitle`` add a planned name/subtitle to that exclusion. Pass
    ``bulk_preview`` to ``metadata_bulk_preview`` to review the diff. ``warnings`` also
    names target locales the app does not have yet, terms packed untranslated because no
    translation could be had, and terms left out because their popularity lookup or App Store
    search failed.
    """
    cleaned = _clean_terms(terms, MAX_PACK_TERMS)
    storefront = _clean_storefront(storefront)
    source_locale = canonical_locale(source_locale)
    locales = [canonical_locale(loc) for loc in locales or []]
    indexed = get_indexed_locales_for_territory(storefront)
    if not indexed:
        raise ToolError(f"No indexed locales are known for storefront {storefront}")
    unknown = [loc for loc in locales if loc not in indexed]
    if unknown:
        raise ToolError(
            f"Locales {unknown} are not listed for {storefront}; expected some of {indexed}"
        )

    async with session_scope() as session:
        app = await resolve_app(app_id, session)
        info_rows = (await session.execute(
            select(AppMetadataLocalization).where(
                AppMetadataLocalization.app_id == app_id,
                AppMetadataLocalization.kind == "app_info",
                AppMetadataLocalization.locale.in_([*indexed, source_locale]),
            )
        )).scalars().all()
        info_by_locale = {r.locale: r for r in info_rows if r.locale in indexed}
        source_info = next((r for r in info_rows if r.locale == source_locale), None)
        if locales:
            chosen = list(dict.fromkeys(locales))
            if len(chosen) > MAX_PACK_LOCALES:
                raise ToolError(f"At most {MAX_PACK_LOCALES} locales per call")
        else:
            chosen = default_pack_locales(storefront, info_by_locale, source_locale)

        has_source = await session.scalar(
            select(AppMetadataLocalization.id).where(
                AppMetadataLocalization.app_id == app_id,
                AppMetadataLocalization.locale == source_locale,
            ).limit(1)
        )
        if has_source is None:
            raise ToolError(
                f"source_locale {source_locale} has no synced metadata for this app; "
                "pass one of its locales or run metadata_sync first"
            )

        missing = [loc for loc in chosen if loc not in info_by_locale]
        spent = [name, subtitle]
        if missing and source_info:
            spent += [source_info.name, source_info.subtitle]

        warnings = [
            f"{loc}: the app has no metadata in this locale yet; add it before using this field"
            for loc in missing
        ]
        skipped = [loc for loc in indexed if loc in info_by_locale and loc not in chosen]
        if skipped and not locales:
            warnings.append(f"Not packed: {', '.join(skipped)}; pass them in locales to include them")

        names: dict[str, str | None] = {loc: r.name for loc, r in info_by_locale.items()}
        subtitles: dict[str, str | None] = {loc: r.subtitle for loc, r in info_by_locale.items()}

        translator = build_translator(settings)

        async def variants_for(term: str, locale: str) -> list[str]:
            return await keyword_variants(
                translator, session, app_id, term, source_locale, locale,
            )

        out = await FreeKeywordIntel().build_pack(
            terms=cleaned,
            storefront=storefront,
            source_locale=source_locale,
            locales=chosen,
            variants_for=variants_for,
            names_by_locale=names,
            subtitles_by_locale=subtitles,
            spent_texts=spent,
            cached=await cached_popularity(session, app_id, storefront),
            exclude_app_id=app.asc_app_id,
        )
        out.warnings = [*warnings, *out.warnings]
        return out


# ---------------------------------------------------------------------------
# Competitors (app-scoped)
# ---------------------------------------------------------------------------


@mcp.tool(name="keywords_list_competitors")
async def list_competitors(app_id: int) -> list[CompetitorResponse]:
    """List competitor apps registered for an app."""
    async with session_scope() as session:
        await resolve_app(app_id, session)
        result = await session.execute(
            select(CompetitorApp)
            .where(CompetitorApp.app_id == app_id)
            .order_by(CompetitorApp.created_at.desc())
        )
        competitors = result.scalars().all()
        return [CompetitorResponse.model_validate(c) for c in competitors]


@mcp.tool(name="keywords_add_competitor")
async def add_competitor(
    app_id: int,
    asc_app_id: str,
    name: str,
    bundle_id: str | None = None,
) -> CompetitorResponse:
    """Register a competitor app to track.

    ``asc_app_id`` must be the numeric iTunes track ID — a non-numeric value can
    never match in the competitor rank comparison and is rejected.
    """
    if not is_valid_track_id(asc_app_id):
        raise ToolError("asc_app_id must be the numeric iTunes track ID")
    body = CompetitorCreate(
        asc_app_id=asc_app_id.strip(), name=name, bundle_id=bundle_id,
    )
    async with session_scope() as session:
        await resolve_app(app_id, session)
        competitor = CompetitorApp(
            app_id=app_id,
            asc_app_id=body.asc_app_id,
            name=body.name,
            bundle_id=body.bundle_id,
        )
        session.add(competitor)
        await session.flush()
        await session.refresh(competitor)
        return CompetitorResponse.model_validate(competitor)


@mcp.tool(name="keywords_remove_competitor")
async def remove_competitor(app_id: int, competitor_id: int) -> dict[str, str]:
    """Unregister a competitor app."""
    async with session_scope() as session:
        await resolve_app(app_id, session)
        result = await session.execute(
            select(CompetitorApp).where(
                CompetitorApp.id == competitor_id,
                CompetitorApp.app_id == app_id,
            )
        )
        competitor = result.scalar_one_or_none()
        if competitor is None:
            raise ToolError("Competitor not found")

        await session.delete(competitor)
        await session.flush()
        return {"detail": "Competitor removed"}


async def _check_competitor_keywords(
    app_id: int, competitor_id: int,
) -> list[CompetitorKeywordResult]:
    async with session_scope() as session:
        app = await resolve_app(app_id, session)

        comp_result = await session.execute(
            select(CompetitorApp).where(
                CompetitorApp.id == competitor_id,
                CompetitorApp.app_id == app_id,
            )
        )
        competitor = comp_result.scalar_one_or_none()
        if competitor is None:
            raise ToolError("Competitor not found")

        # Cap the external fan-out (one iTunes search per tracked keyword).
        trackings_result = await session.execute(
            select(KeywordTracking)
            .options(selectinload(KeywordTracking.keyword))
            .where(KeywordTracking.app_id == app_id)
            .order_by(KeywordTracking.created_at.desc())
            .limit(COMPETITOR_KEYWORD_CAP)
        )
        trackings = trackings_result.scalars().all()
        if not trackings:
            return []

        return await _compute_competitor_keyword_matrix(
            list(trackings), app.asc_app_id, competitor.asc_app_id,
        )


@mcp.tool(name="keywords_list_competitor_keywords")
async def list_competitor_keywords(
    app_id: int,
    competitor_id: int,
) -> list[CompetitorKeywordResult]:
    """For each tracked keyword of the app, report where the competitor and
    we currently rank in the iTunes US SERP.

    NOTE: this runs one iTunes search per tracked keyword (bounded concurrency),
    capped at the 50 most recently added keywords. Apps with more tracked
    keywords are truncated. ``search_failed`` marks a keyword whose search
    failed: its ranks are unknown, not "unranked".
    """
    return await _check_competitor_keywords(app_id, competitor_id)

