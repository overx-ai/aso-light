"""Keyword ranking tracker — refreshes rankings for tracked keywords."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import Subquery, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute, selectinload

from app.models.app import App
from app.models.competitor import CompetitorApp
from app.models.keyword import CompetitorRanking, KeywordRanking, KeywordTracking
from app.models.territory import Territory
from app.services.keyword_intel.base import (
    AUDIENCE_SOURCE,
    SERP_SOURCE,
    KeywordIntel,
    upsert_intel,
)
from app.services.keyword_intel.free import AUDIENCE_TOP_N, audience_score, results_difficulty
from app.services.keywords.concurrency import REFRESH_CONCURRENCY, gather_bounded
from app.services.keywords.cross_localization import storefront_for_locale
from app.services.keywords.itunes_search import ITunesSearchError, ITunesSearchService

logger = logging.getLogger(__name__)

MAX_TRACKED_TERRITORIES = 10

# Hard cap on searches per refresh. Bounds the work done in-request while holding the
# DB session. NOTE: a future background-task model (enqueue + poll) would be a
# better home for this fan-out than an in-request loop.
MAX_RANKING_CHECKS = 250
# Apple answers a blocked IP with refusals only; asking on prolongs the block.
MAX_FAILURES_IN_A_ROW = 5
NEVER = datetime.min.replace(tzinfo=timezone.utc)
# Searches older than this count as left over. Without an age, an app with more keywords than one
# refresh may check would never be done.
RECHECK_AFTER = timedelta(hours=12)

# (term, country) -> when Apple last refused it. A refused search queues as if it had been checked:
# terms that always fail would otherwise stay first and stop every run. A restart may forget it.
_refused_at: dict[tuple[str, str], datetime] = {}


def latest_rankings(app_id: int, *per: InstrumentedAttribute) -> Subquery:
    """``tracking_id``, ``territory_id`` and ``rank`` of an app's newest row per group. By date,
    because an import can add old rows after new ones."""
    place = func.row_number().over(
        partition_by=per, order_by=(KeywordRanking.recorded_at.desc(), KeywordRanking.id.desc()),
    )
    rows = select(
        KeywordRanking.tracking_id, KeywordRanking.territory_id, KeywordRanking.rank,
        place.label("place"),
    ).where(KeywordRanking.tracking_id.in_(
        select(KeywordTracking.id).where(KeywordTracking.app_id == app_id)
    )).subquery()
    return select(rows.c.tracking_id, rows.c.territory_id, rows.c.rank).where(rows.c.place == 1).subquery()


@dataclass(frozen=True, slots=True)
class RankingRefresh:
    """``recorded`` counts keyword ranks, ``failed`` searches without an answer, ``remaining``
    searches that were not made and are due (``RECHECK_AFTER``)."""

    recorded: int = 0
    failed: int = 0
    remaining: int = 0


@dataclass(slots=True)
class _Search:
    """One question to Apple, for every tracking of the same term."""

    term: str
    country: str
    territory_id: int
    tracking_ids: list[int] = field(default_factory=list)
    last_checked: datetime | None = None
    asked: bool = False

    @property
    def key(self) -> tuple[str, str]:
        return self.term.casefold(), self.country

    def add(self, tracking_id: int, last_checked: datetime) -> None:
        self.tracking_ids.append(tracking_id)
        self.last_checked = min(last_checked, self.last_checked or last_checked)


class KeywordRankingTracker:
    """Checks where an app and its rivals rank for the tracked keywords."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.search_service = ITunesSearchService()

    async def refresh_rankings(
        self,
        app_id: int,
        territory_codes: list[str] | None = None,
    ) -> RankingRefresh:
        """Check each keyword in the home store of its language, or in every given territory.

        One search gives our rank, the rivals' ranks, popularity and difficulty. The keywords
        that were not checked for the longest time come first, so repeated calls get through any
        number of them. A failed search writes nothing, because ``rank=None`` means "not ranked".

        Raises:
            ITunesSearchError: every search failed.
        """
        app = (await self.session.execute(select(App).where(App.id == app_id))).scalar_one_or_none()
        if app is None:
            logger.warning("App id=%d not found for ranking refresh", app_id)
            return RankingRefresh()
        searches = await self._searches(app_id, territory_codes)
        due = searches[:MAX_RANKING_CHECKS]
        if not due:
            return RankingRefresh()
        answers, failed = await self._ask(due)
        if not answers:
            raise ITunesSearchError

        due_before = datetime.now(timezone.utc) - RECHECK_AFTER
        result = RankingRefresh(
            recorded=await self._store(app, answers),
            failed=failed,
            remaining=sum(not s.asked and s.last_checked < due_before for s in searches),
        )
        logger.info(
            "Recorded %d rankings for app_id=%d, %d searches failed, %d left for later",
            result.recorded, app_id, result.failed, result.remaining,
        )
        return result

    async def _searches(self, app_id: int, territory_codes: list[str] | None) -> list[_Search]:
        chosen = list(dict.fromkeys(code.upper() for code in territory_codes or ()))[:MAX_TRACKED_TERRITORIES]
        trackings = (await self.session.execute(
            select(KeywordTracking)
            .options(selectinload(KeywordTracking.keyword))
            .where(KeywordTracking.app_id == app_id)
            .order_by(KeywordTracking.id)
        )).scalars().all()
        wanted = [
            (tracking, code) for tracking in trackings
            for code in chosen or [storefront_for_locale(tracking.keyword.locale)]
        ]
        codes = {code for _, code in wanted}
        territory_ids = dict((await self.session.execute(
            select(Territory.code, Territory.id).where(Territory.code.in_(codes))
        )).tuples().all())
        if unknown := codes - territory_ids.keys():
            logger.warning("Territories not found in database, skipped: %s", sorted(unknown))

        checked = await self._last_checks(app_id)
        searches: dict[tuple[str, str], _Search] = {}
        for tracking, code in wanted:
            if (territory_id := territory_ids.get(code)) is None:
                continue
            search = _Search(tracking.keyword.text, code, territory_id)
            search = searches.setdefault(search.key, search)
            search.add(tracking.id, checked.get((tracking.id, territory_id), NEVER))
        for key, search in searches.items():
            search.last_checked = max(search.last_checked, _refused_at.get(key, NEVER))
        return sorted(searches.values(), key=lambda s: s.last_checked)

    async def _last_checks(self, app_id: int) -> dict[tuple[int, int], datetime]:
        """(tracking id, territory id) -> when it was last checked."""
        rows = await self.session.execute(
            select(
                KeywordRanking.tracking_id, KeywordRanking.territory_id,
                func.max(KeywordRanking.recorded_at),
            )
            .join(KeywordTracking, KeywordTracking.id == KeywordRanking.tracking_id)
            .where(KeywordTracking.app_id == app_id)
            .group_by(KeywordRanking.tracking_id, KeywordRanking.territory_id)
        )
        return {(tracking_id, territory_id): at for tracking_id, territory_id, at in rows.tuples()}

    async def _ask(self, searches: list[_Search]) -> tuple[list[tuple[_Search, list[dict]]], int]:
        """The answers, and how many searches failed; the rest was not asked."""
        failed = in_a_row = 0

        async with httpx.AsyncClient(timeout=15.0) as client:
            async def ask(search: _Search) -> list[dict] | None:
                nonlocal failed, in_a_row
                if in_a_row >= MAX_FAILURES_IN_A_ROW:
                    return None
                search.asked = True
                try:
                    results = await self.search_service.search_apps(
                        search.term, search.country.lower(), client=client,
                    )
                except ITunesSearchError:
                    failed += 1
                    in_a_row += 1
                    _refused_at[search.key] = datetime.now(timezone.utc)
                    return None
                in_a_row = 0
                _refused_at.pop(search.key, None)
                return results

            found = await gather_bounded(searches, ask, concurrency=REFRESH_CONCURRENCY)
        return [(s, results) for s, results in zip(searches, found) if results is not None], failed

    async def _store(self, app: App, answers: list[tuple[_Search, list[dict]]]) -> int:
        now = datetime.now(timezone.utc)
        # The searches take minutes: a keyword can be gone by now. The lock also makes a second
        # refresh wait, because both would insert the same ``serp`` rows.
        tracked = set((await self.session.execute(
            select(KeywordTracking.id).where(KeywordTracking.app_id == app.id)
            .order_by(KeywordTracking.id).with_for_update()
        )).scalars())
        rivals = (await self.session.execute(
            select(CompetitorApp.id, CompetitorApp.asc_app_id).where(CompetitorApp.app_id == app.id)
        )).tuples().all()
        rows: list[KeywordRanking] = []
        rival_rows: list[CompetitorRanking] = []
        intel: list[KeywordIntel] = []
        for search, results in answers:
            tracking_ids = [i for i in search.tracking_ids if i in tracked]
            if not tracking_ids:
                continue
            places: dict[str, int] = {}
            for result in results:
                places.setdefault(result["app_id"], result["position"])
            for tracking_id in tracking_ids:
                rows.append(KeywordRanking(
                    tracking_id=tracking_id, territory_id=search.territory_id,
                    rank=places.get(app.asc_app_id), recorded_at=now,
                ))
                rival_rows.extend(
                    CompetitorRanking(
                        tracking_id=tracking_id, competitor_id=rival_id,
                        territory_id=search.territory_id, rank=places.get(track_id), recorded_at=now,
                    )
                    for rival_id, track_id in rivals
                )
            difficulty, _ = results_difficulty(results, search.term)
            intel.append(KeywordIntel(
                keyword=search.term, locale=search.country, source=SERP_SOURCE,
                volume_score=audience_score(results[:AUDIENCE_TOP_N], search.term, app.asc_app_id),
                difficulty_score=difficulty, popularity_source=AUDIENCE_SOURCE, fetched_at=now,
            ))
        self.session.add_all([*rows, *rival_rows])
        await upsert_intel(self.session, app.id, intel)
        return len(rows)
