"""The tracked keywords of an app with what is stored about them, one country per line (spec 034).

A keyword is tracked per language, while ranks and popularity belong to a country. Every value of
a line comes from the same country. Reads the database only.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.app import App
from app.models.competitor import CompetitorApp
from app.models.keyword import CompetitorRanking, KeywordRanking, KeywordTracking
from app.models.territory import Territory
from app.schemas.keyword import (
    BestRival,
    CompetitorKeywordResult,
    CountryVisibility,
    KeywordResponse,
    KeywordTrackingResponse,
    RankMovement,
)
from app.services.keyword_intel.base import PopularityRow, popularity_label
from app.services.keyword_intel.free import StoredIntel, stored_intel
from app.services.keywords.cross_localization import (
    canonical_locale,
    main_locale,
    storefront_for_locale,
)
from app.services.keywords.visibility_score import visibility_score


@dataclass(frozen=True, slots=True)
class _Check:
    rank: int | None
    at: datetime


# Tracking id -> country -> the newest check and, if there is one, the check before it.
_Checks = dict[int, dict[str, list[_Check]]]
# (tracking id, country) -> competitor id -> the newest check.
_RivalChecks = dict[tuple[int, str], dict[int, _Check]]


@dataclass(slots=True)
class _Line:
    tracking: KeywordTracking
    country: str
    checks: list[_Check]
    popularity: PopularityRow | None
    difficulty: int | None = None
    rivals: dict[int, _Check] = field(default_factory=dict)

    @property
    def rank(self) -> int | None:
        return self.checks[0].rank if self.checks else None


def _newest(model: type[KeywordRanking] | type[CompetitorRanking], app_id: int, *per, keep: int) -> Select:
    place = func.row_number().over(
        partition_by=per, order_by=(model.recorded_at.desc(), model.id.desc()),
    ).label("place")
    rows = select(model, place).join(
        KeywordTracking, KeywordTracking.id == model.tracking_id,
    ).where(KeywordTracking.app_id == app_id).subquery()
    return select(rows, Territory.code).join(
        Territory, Territory.id == rows.c.territory_id,
    ).where(rows.c.place <= keep).order_by(rows.c.place)


async def _own_checks(session: AsyncSession, app_id: int) -> _Checks:
    checks: _Checks = defaultdict(lambda: defaultdict(list))
    for row in await session.execute(_newest(
        KeywordRanking, app_id, KeywordRanking.tracking_id, KeywordRanking.territory_id, keep=2,
    )):
        checks[row.tracking_id][row.code].append(_Check(row.rank, row.recorded_at))
    return checks


async def _rival_checks(session: AsyncSession, app_id: int) -> _RivalChecks:
    checks: _RivalChecks = defaultdict(dict)
    for row in await session.execute(_newest(
        CompetitorRanking, app_id, CompetitorRanking.tracking_id, CompetitorRanking.territory_id,
        CompetitorRanking.competitor_id, keep=1,
    )):
        checks[row.tracking_id, row.code][row.competitor_id] = _Check(row.rank, row.recorded_at)
    return checks


class _Tracked:
    """Everything stored about an app's keywords, read once."""

    def __init__(
        self, trackings: list[KeywordTracking], checks: _Checks,
        intel: dict[tuple[str, str], StoredIntel], rivals: _RivalChecks,
    ) -> None:
        self.trackings = trackings
        self._checks = checks
        self._intel = intel
        self._rivals = rivals
        self._estimated: dict[str, dict[str, datetime]] = defaultdict(dict)
        for (text, country), stored in intel.items():
            if stored.popularity is not None:
                self._estimated[text][country] = stored.popularity.fetched_at

    @classmethod
    async def load(cls, session: AsyncSession, app_id: int) -> _Tracked:
        trackings = (await session.execute(
            select(KeywordTracking)
            .options(selectinload(KeywordTracking.keyword))
            .where(KeywordTracking.app_id == app_id)
            .order_by(KeywordTracking.created_at.desc(), KeywordTracking.id.desc())
        )).scalars().all()
        return cls(
            list(trackings), await _own_checks(session, app_id),
            await stored_intel(session, app_id), await _rival_checks(session, app_id),
        )

    def _measured(self, tracking: KeywordTracking) -> dict[str, datetime]:
        """Country -> newest measurement. A popularity is stored per text, so it counts only for
        the home store and the countries whose main language is the one the keyword is tracked in."""
        locale = canonical_locale(tracking.keyword.locale)
        measured = {country: checks[0].at for country, checks in self._checks.get(tracking.id, {}).items()}
        for country, at in self._estimated.get(tracking.keyword.text.casefold(), {}).items():
            if country == storefront_for_locale(locale) or main_locale(country) == locale:
                measured[country] = max(at, measured.get(country, at))
        return measured

    def countries(self, tracking: KeywordTracking) -> set[str]:
        return {storefront_for_locale(tracking.keyword.locale), *self._measured(tracking)}

    def main_country(self, tracking: KeywordTracking) -> str:
        """The home store of the language if anything is known there, else the newest measured one."""
        home, measured = storefront_for_locale(tracking.keyword.locale), self._measured(tracking)
        return home if home in measured or not measured else max(measured, key=measured.__getitem__)

    def line(self, tracking: KeywordTracking, country: str) -> _Line:
        stored = self._intel.get((tracking.keyword.text.casefold(), country))
        return _Line(
            tracking, country,
            checks=self._checks.get(tracking.id, {}).get(country, []),
            popularity=stored.popularity if stored else None,
            difficulty=stored.difficulty if stored else None,
            rivals=self._rivals.get((tracking.id, country), {}),
        )

    def by_country(self) -> dict[str, list[_Line]]:
        lines: dict[str, list[_Line]] = defaultdict(list)
        for tracking in self.trackings:
            for country in self.countries(tracking):
                lines[country].append(self.line(tracking, country))
        return lines

    def lines(self, country: str | None, limit: int | None = None, offset: int = 0) -> list[_Line]:
        country = country and country.upper()
        chosen = [
            (tracking, country or self.main_country(tracking)) for tracking in self.trackings
            if country is None or country in self.countries(tracking)
        ]
        return [self.line(*pair) for pair in chosen[offset:][:limit]]


def _movement(checks: list[_Check]) -> tuple[int | None, RankMovement | None]:
    """Places won since the check before, or whether the app entered or left the results."""
    if len(checks) < 2:
        return None, None
    now, before = checks[0].rank, checks[1].rank
    if now is not None and before is not None:
        return before - now, None
    if now is None and before is None:
        return None, None
    return None, "left" if now is None else "entered"


def tracking_response(tracking: KeywordTracking) -> KeywordTrackingResponse:
    """A keyword about which nothing is stored yet."""
    home = storefront_for_locale(tracking.keyword.locale)
    return _line_response(_Line(tracking, home, checks=[], popularity=None), rival_names={})


def _line_response(line: _Line, rival_names: dict[int, str]) -> KeywordTrackingResponse:
    tracking = line.tracking
    keyword = KeywordResponse.model_validate(tracking.keyword)
    if line.popularity is not None:
        keyword.popularity = line.popularity.volume_score
        keyword.popularity_updated_at = line.popularity.fetched_at
        keyword.popularity_source = popularity_label(line.popularity)
    elif line.country != storefront_for_locale(tracking.keyword.locale):
        # The score that all apps share is the home store's.
        keyword.popularity = keyword.popularity_updated_at = None
    change, movement = _movement(line.checks)
    best = min(
        (
            (check.rank, rival) for rival, check in line.rivals.items()
            if check.rank is not None and rival in rival_names
        ),
        default=None,
    )
    return KeywordTrackingResponse(
        id=tracking.id,
        keyword=keyword,
        app_id=tracking.app_id,
        territory_code=line.country,
        latest_rank=line.rank,
        rank_change=change,
        movement=movement,
        checked_at=line.checks[0].at if line.checks else None,
        best_rival=BestRival(name=rival_names[best[1]], rank=best[0]) if best else None,
        added_at=tracking.created_at,
    )


async def tracked_keywords(
    session: AsyncSession, app_id: int, country: str | None = None,
    *, limit: int | None = None, offset: int = 0,
) -> list[KeywordTrackingResponse]:
    """Newest first. ``country`` keeps the keywords that belong to it and shows its values."""
    tracked = await _Tracked.load(session, app_id)
    names = dict((await session.execute(
        select(CompetitorApp.id, CompetitorApp.name)
        .join(App, App.id == CompetitorApp.app_id)
        # An app can be registered as its own competitor.
        .where(CompetitorApp.app_id == app_id, CompetitorApp.asc_app_id != App.asc_app_id)
    )).tuples().all())
    return [
        _line_response(line, names)
        for line in tracked.lines(country, limit, offset)
    ]


async def competitor_keywords(
    session: AsyncSession, app_id: int, competitor_id: int, country: str | None = None,
    *, limit: int | None = None, offset: int = 0,
) -> list[CompetitorKeywordResult]:
    """Our rank and the rival's for each keyword, from the last refresh."""
    tracked = await _Tracked.load(session, app_id)
    results = []
    for line in tracked.lines(country, limit, offset):
        rival = line.rivals.get(competitor_id)
        results.append(CompetitorKeywordResult(
            tracking_id=line.tracking.id,
            keyword_text=line.tracking.keyword.text,
            territory_code=line.country,
            our_rank=line.rank,
            competitor_rank=rival.rank if rival else None,
            checked_at=rival.at if rival else None,
            our_checked_at=line.checks[0].at if line.checks else None,
        ))
    return results


@dataclass(frozen=True, slots=True)
class CountryTerm:
    """What is stored about a tracked text in one country; ``checked`` tells an unknown rank from
    one outside the results."""

    text: str
    popularity: int | None
    difficulty: int | None
    rank: int | None
    checked: bool


def _terms(lines: list[_Line]) -> list[CountryTerm]:
    """One text in two languages is one search; the newest check counts."""
    newest: dict[str, _Line] = {}
    for line in lines:
        key = line.tracking.keyword.text.casefold()
        known = newest.get(key)
        if known is None or (line.checks and (not known.checks or line.checks[0].at > known.checks[0].at)):
            newest[key] = line
    return [
        CountryTerm(
            text=line.tracking.keyword.text,
            popularity=line.popularity.volume_score if line.popularity else None,
            difficulty=line.difficulty,
            rank=line.rank,
            checked=bool(line.checks),
        )
        for line in newest.values()
    ]


async def country_terms(session: AsyncSession, app_id: int) -> dict[str, list[CountryTerm]]:
    tracked = await _Tracked.load(session, app_id)
    return {country: _terms(lines) for country, lines in tracked.by_country().items()}


async def terms_in_one_country(
    session: AsyncSession, app_id: int, country_of: Callable[[str, str], str],
) -> dict[str, list[CountryTerm]]:
    """Every keyword in one country only: the one ``country_of`` picks for its text and main country."""
    tracked = await _Tracked.load(session, app_id)
    lines: dict[str, list[_Line]] = defaultdict(list)
    for tracking in tracked.trackings:
        country = country_of(tracking.keyword.text, tracked.main_country(tracking))
        lines[country].append(tracked.line(tracking, country))
    return {country: _terms(in_country) for country, in_country in lines.items()}


async def country_visibility(session: AsyncSession, app_id: int) -> list[CountryVisibility]:
    """A score per country that has keywords, the ones with the most keywords first."""
    tracked = await _Tracked.load(session, app_id)
    scores = []
    for country, lines in tracked.by_country().items():
        checks = [line.checks[0].at for line in lines if line.checks]
        scores.append(CountryVisibility(
            territory_code=country,
            score=visibility_score((t.popularity, t.rank) for t in _terms(lines) if t.checked),
            keywords=len(lines),
            checked=len(checks),
            ranked=sum(line.rank is not None for line in lines),
            checked_at=max(checks, default=None),
        ))
    return sorted(scores, key=lambda s: (-s.keywords, s.territory_code))
