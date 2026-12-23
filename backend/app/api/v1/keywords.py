"""Keyword analysis API endpoints."""

from __future__ import annotations

import logging
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.v1._deps import _get_verified_app, itunes_http_exception
from app.core.ratelimit import rate_limit
from app.core.security import get_current_user
from app.db.session import get_session
from app.models.competitor import CompetitorApp
from app.models.keyword import Keyword, KeywordRanking, KeywordTracking
from app.models.territory import Territory
from app.schemas.keyword import (
    CompetitorCreate,
    CompetitorKeywordResult,
    CompetitorResponse,
    CountryVisibility,
    CrossLocalizationEntry,
    KeywordCreate,
    KeywordImportIn,
    KeywordImportOut,
    KeywordRankingHistory,
    KeywordSuggestion,
    KeywordTrackingResponse,
    RankDataPoint,
    SearchResult,
)
from app.services.keywords.cross_localization import (
    canonical_locale,
    get_cross_localization_table,
    locale_spellings,
)
from app.services.keywords.importer import import_keywords
from app.services.keywords.itunes_search import (
    ITunesSearchError,
    ITunesSearchService,
    is_valid_track_id,
)
from app.services.keywords.suggestions import ITunesSuggestionsService
from app.services.keywords.tracked import (
    competitor_keywords,
    country_visibility,
    tracked_keywords,
    tracking_response,
)
from app.services.keywords.tracker import KeywordRankingTracker

logger = logging.getLogger(__name__)
router = APIRouter()

CountryQuery = Query(default=None, min_length=2, max_length=2)


# ------------------------------------------------------------------
# Keyword Suggestions (not app-scoped)
# ------------------------------------------------------------------


@router.get("/keywords/suggestions", response_model=list[KeywordSuggestion])
async def get_suggestions(
    term: str = Query(..., min_length=1),
    country: str = Query(default="us"),
    locale: str | None = Query(
        default=None,
        deprecated=True,
        description=(
            "Deprecated alias for `country` (en_us → us). Ignored whenever "
            "`country` is set to anything but its `us` default."
        ),
    ),
    _current_user: dict[str, Any] = Depends(
        rate_limit("keywords.suggestions", per_min=30),
    ),
) -> list[KeywordSuggestion]:
    """Get autocomplete suggestions from iTunes hints API.

    ``country`` selects the storefront (`us`, `de`, …) and wins over the
    deprecated ``locale`` alias when both are sent and disagree; ``locale``
    applies only while ``country`` is left at its default. Rate-limited to 30
    requests/minute per user: each call fetches Apple from the shared backend IP.
    """
    service = ITunesSuggestionsService()
    try:
        suggestions = await service.get_suggestions(term, country, locale=locale)
    except ITunesSearchError as exc:
        raise itunes_http_exception(exc) from exc
    return [KeywordSuggestion(term=s) for s in suggestions]


@router.post("/keywords/search", response_model=list[SearchResult])
async def search_keywords(
    term: str = Query(..., min_length=1),
    country: str = Query(default="us"),
    _current_user: dict[str, Any] = Depends(
        rate_limit("keywords.search", per_min=30),
    ),
) -> list[SearchResult]:
    """Search iTunes for apps matching a keyword term.

    Rate-limited to 30 requests/minute per user: each call fetches Apple from
    the shared backend IP.
    """
    service = ITunesSearchService()
    try:
        results = await service.search_apps(term, country)
    except ITunesSearchError as exc:
        raise itunes_http_exception(exc) from exc
    return [SearchResult(**r) for r in results]


@router.get("/keywords/cross-localization", response_model=list[CrossLocalizationEntry])
async def get_cross_localization() -> list[CrossLocalizationEntry]:
    """Get the cross-localization mapping table."""
    data = get_cross_localization_table()
    return [CrossLocalizationEntry(**entry) for entry in data]


# ------------------------------------------------------------------
# Tracked Keywords (app-scoped)
# ------------------------------------------------------------------


@router.get(
    "/apps/{app_id}/keywords",
    response_model=list[KeywordTrackingResponse],
)
async def list_tracked_keywords(
    app_id: int,
    country: str | None = CountryQuery,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[KeywordTrackingResponse]:
    """List all tracked keywords for an app, each with the values of one country.

    Without ``country`` that is the home store of the keyword's language, or the store measured last
    if nothing is known there. With it, only the keywords of that country are listed.
    """
    user_id = int(current_user["user_id"])
    await _get_verified_app(app_id, user_id, session)

    return await tracked_keywords(session, app_id, country)


@router.get(
    "/apps/{app_id}/keywords/visibility",
    response_model=list[CountryVisibility],
)
async def keyword_visibility(
    app_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[CountryVisibility]:
    """A visibility score for each country that has tracked keywords, from the stored ranks."""
    await _get_verified_app(app_id, int(current_user["user_id"]), session)
    return await country_visibility(session, app_id)


@router.post(
    "/apps/{app_id}/keywords",
    response_model=KeywordTrackingResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_tracked_keyword(
    app_id: int,
    body: KeywordCreate,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> KeywordTrackingResponse:
    """Add a keyword to track for an app."""
    user_id = int(current_user["user_id"])
    await _get_verified_app(app_id, user_id, session)

    locale = canonical_locale(body.locale)

    # Find or create the keyword
    keyword_result = await session.execute(
        select(Keyword).where(
            Keyword.text == body.text,
            Keyword.locale == locale,
        )
    )
    keyword = keyword_result.scalar_one_or_none()

    if keyword is None:
        keyword = Keyword(text=body.text, locale=locale)
        session.add(keyword)
        await session.flush()

    # Check if already tracked
    existing = await session.execute(
        select(KeywordTracking).join(Keyword, Keyword.id == KeywordTracking.keyword_id).where(
            KeywordTracking.app_id == app_id,
            Keyword.text == body.text,
            Keyword.locale.in_(locale_spellings(locale)),
        )
    )
    if existing.scalars().first() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Keyword is already being tracked for this app",
        )

    tracking = KeywordTracking(app_id=app_id, keyword_id=keyword.id)
    session.add(tracking)
    await session.flush()

    tracking = (await session.execute(
        select(KeywordTracking)
        .options(selectinload(KeywordTracking.keyword))
        .where(KeywordTracking.id == tracking.id)
    )).scalar_one()
    return tracking_response(tracking)


@router.post("/apps/{app_id}/keywords/import", response_model=KeywordImportOut)
async def import_tracked_keywords(
    app_id: int,
    body: KeywordImportIn,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> KeywordImportOut:
    """Track many keywords at once, with popularity, difficulty and ranks measured elsewhere.

    Repeating an import changes nothing. A row that cannot be used is skipped with a reason.
    """
    await _get_verified_app(app_id, int(current_user["user_id"]), session)
    return await import_keywords(session, app_id, body.rows)


@router.delete(
    "/apps/{app_id}/keywords/{tracking_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
)
async def remove_tracked_keyword(
    app_id: int,
    tracking_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Stop tracking a keyword for an app."""
    user_id = int(current_user["user_id"])
    await _get_verified_app(app_id, user_id, session)

    result = await session.execute(
        select(KeywordTracking).where(
            KeywordTracking.id == tracking_id,
            KeywordTracking.app_id == app_id,
        )
    )
    tracking = result.scalar_one_or_none()
    if tracking is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Keyword tracking not found",
        )

    await session.delete(tracking)
    await session.flush()


@router.get(
    "/apps/{app_id}/keywords/{tracking_id}/rankings",
    response_model=list[KeywordRankingHistory],
)
async def get_keyword_rankings(
    app_id: int,
    tracking_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[KeywordRankingHistory]:
    """Get ranking history for a tracked keyword."""
    user_id = int(current_user["user_id"])
    await _get_verified_app(app_id, user_id, session)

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
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Keyword tracking not found",
        )

    # Load rankings with territory info
    rankings_result = await session.execute(
        select(KeywordRanking, Territory.code)
        .join(Territory, Territory.id == KeywordRanking.territory_id)
        .where(KeywordRanking.tracking_id == tracking_id)
        .order_by(KeywordRanking.recorded_at)
    )
    rows = rankings_result.all()

    # Group by territory
    by_territory: dict[str, list[RankDataPoint]] = {}
    for ranking, territory_code in rows:
        if territory_code not in by_territory:
            by_territory[territory_code] = []
        by_territory[territory_code].append(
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


@router.post(
    "/apps/{app_id}/keywords/refresh",
    response_model=dict[str, int],
)
async def refresh_keyword_rankings(
    app_id: int,
    territories: list[str] | None = Query(default=None),
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, int]:
    """Check the ranks of the app and its competitors, each keyword in its own country.

    ``territories`` checks every keyword in these countries instead. ``failed`` counts the iTunes
    searches that gave no answer; they write no ranking. ``remaining`` counts those left for the
    next call, which starts with them. 502 when every search failed.
    """
    user_id = int(current_user["user_id"])
    await _get_verified_app(app_id, user_id, session)

    tracker = KeywordRankingTracker(session)
    try:
        return asdict(await tracker.refresh_rankings(
            app_id, [code.upper() for code in territories or ()],
        ))
    except ITunesSearchError as exc:
        raise itunes_http_exception(exc) from exc


# ------------------------------------------------------------------
# Competitor endpoints (app-scoped)
# ------------------------------------------------------------------


@router.get(
    "/apps/{app_id}/competitors",
    response_model=list[CompetitorResponse],
)
async def list_competitors(
    app_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[CompetitorResponse]:
    """List competitor apps for an app."""
    user_id = int(current_user["user_id"])
    await _get_verified_app(app_id, user_id, session)

    result = await session.execute(
        select(CompetitorApp)
        .where(CompetitorApp.app_id == app_id)
        .order_by(CompetitorApp.created_at.desc())
    )
    competitors = result.scalars().all()
    return [CompetitorResponse.model_validate(c) for c in competitors]


@router.post(
    "/apps/{app_id}/competitors",
    response_model=CompetitorResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_competitor(
    app_id: int,
    body: CompetitorCreate,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CompetitorResponse:
    """Add a competitor app to track.

    ``asc_app_id`` must be the numeric iTunes track ID — a non-numeric value can
    never match in the competitor rank comparison and is rejected with 400.
    """
    user_id = int(current_user["user_id"])
    await _get_verified_app(app_id, user_id, session)

    if not is_valid_track_id(body.asc_app_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="asc_app_id must be the numeric iTunes track ID",
        )

    competitor = CompetitorApp(
        app_id=app_id,
        asc_app_id=body.asc_app_id.strip(),
        name=body.name,
        bundle_id=body.bundle_id,
    )
    session.add(competitor)
    await session.flush()
    await session.refresh(competitor)

    return CompetitorResponse.model_validate(competitor)


@router.delete(
    "/apps/{app_id}/competitors/{competitor_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_model=None,
)
async def remove_competitor(
    app_id: int,
    competitor_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> None:
    """Remove a competitor app."""
    user_id = int(current_user["user_id"])
    await _get_verified_app(app_id, user_id, session)

    result = await session.execute(
        select(CompetitorApp).where(
            CompetitorApp.id == competitor_id,
            CompetitorApp.app_id == app_id,
        )
    )
    competitor = result.scalar_one_or_none()
    if competitor is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Competitor not found",
        )

    await session.delete(competitor)
    await session.flush()


@router.post(
    "/apps/{app_id}/competitors/{competitor_id}/keywords",
    response_model=list[CompetitorKeywordResult],
)
async def check_competitor_keywords(
    app_id: int,
    competitor_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[CompetitorKeywordResult]:
    """Where a competitor and we rank for our tracked keywords, from the last rank refresh."""
    await _get_verified_app(app_id, int(current_user["user_id"]), session)
    if await session.scalar(select(CompetitorApp.id).where(
        CompetitorApp.id == competitor_id, CompetitorApp.app_id == app_id,
    )) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Competitor not found",
        )
    return await competitor_keywords(session, app_id, competitor_id)
