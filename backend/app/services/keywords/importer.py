"""Bulk import of keywords with popularity, difficulty and ranks measured elsewhere (spec 033)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.keyword import Keyword, KeywordRanking, KeywordTracking
from app.models.keyword_intel import KeywordIntelCache
from app.models.territory import Territory
from app.schemas.keyword import KeywordImportOut, KeywordImportRow, SkippedImportRow
from app.services.keyword_intel.base import IMPORT_SOURCE, KeywordIntel, upsert_intel
from app.services.keywords.cross_localization import canonical_locale, main_locale

MAX_KEYWORD_LENGTH = Keyword.text.type.length
MAX_SCORE = 100
# Astro's rank for an app outside the results.
NOT_RANKED = 1000
# Tools say "uk" for the United Kingdom; Ukraine is "ua".
STORE_ALIASES = {"UK": "GB"}
# A date can already be tomorrow in the sender's time zone.
CLOCK_TOLERANCE = timedelta(days=1)


class InvalidImportRowError(Exception):
    """Why one row is left out. The message goes to the user."""


@dataclass(slots=True)
class _Row:
    text: str
    store: str
    locale: str
    day: datetime
    source: KeywordImportRow

    @property
    def key(self) -> tuple[str, str]:
        return self.text.casefold(), self.locale


def _start_of_day(moment: datetime | None, now: datetime) -> datetime:
    """An imported rank has no marker column. The start of its UTC day identifies it, and puts it
    before every live check of that day, which it must not replace as the current rank."""
    moment = moment or now
    moment = moment.astimezone(timezone.utc) if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
    if moment > now + CLOCK_TOLERANCE:
        raise InvalidImportRowError("recorded_at is in the future")
    return datetime.combine(min(moment, now).date(), time.min, timezone.utc)


def _parse(row: KeywordImportRow, now: datetime) -> _Row:
    text = " ".join(row.keyword.split())
    if not text:
        raise InvalidImportRowError("empty keyword")
    if len(text) > MAX_KEYWORD_LENGTH:
        raise InvalidImportRowError(f"longer than {MAX_KEYWORD_LENGTH} characters")
    store = row.store.strip().upper()
    store = STORE_ALIASES.get(store, store)
    locale = main_locale(store)
    if locale is None:
        raise InvalidImportRowError(f"unknown store {row.store[:20]!r}")
    for name in ("popularity", "difficulty"):
        value = getattr(row, name)
        if value is not None and not 0 <= value <= MAX_SCORE:
            raise InvalidImportRowError(f"{name} must be between 0 and {MAX_SCORE}")
    if row.rank is not None and row.rank < 1:
        raise InvalidImportRowError("rank must be 1 or more")
    return _Row(text, store, locale, _start_of_day(row.recorded_at, now), row)


async def import_keywords(
    session: AsyncSession, app_id: int, rows: Sequence[KeywordImportRow],
) -> KeywordImportOut:
    """Track the keywords and store what was measured. The caller has checked who owns the app."""
    now = datetime.now(timezone.utc)
    territories = dict((await session.execute(select(Territory.code, Territory.id))).tuples().all())
    skipped: list[SkippedImportRow] = []
    parsed: list[_Row] = []
    seen: set[tuple[str, str, datetime]] = set()
    for number, source in enumerate(rows, start=1):
        try:
            row = _parse(source, now)
            if row.store not in territories:
                raise InvalidImportRowError(f"unknown store {row.store!r}")
            identity = (row.text.casefold(), row.store, row.day)
            if identity in seen:
                raise InvalidImportRowError("repeated in this import")
        except InvalidImportRowError as exc:
            skipped.append(SkippedImportRow(
                row=number, keyword=source.keyword[:MAX_KEYWORD_LENGTH], reason=str(exc),
            ))
            continue
        seen.add(identity)
        parsed.append(row)

    trackings, new = await _track(session, app_id, parsed)
    changed = await _store_ranks(session, parsed, trackings, territories)
    changed |= await _store_scores(session, app_id, parsed, trackings)

    added = {row.key for row in parsed} & new
    updated = {
        row.key for i, row in enumerate(parsed) if i in changed
    } - added
    return KeywordImportOut(
        added=len(added),
        updated=len(updated),
        unchanged=len({row.key for row in parsed} - added - updated),
        skipped=skipped,
    )


async def _track(
    session: AsyncSession, app_id: int, rows: Sequence[_Row],
) -> tuple[dict[tuple[str, str], KeywordTracking], set[tuple[str, str]]]:
    """The tracking of every row's keyword, and which of them are new."""
    existing = (await session.execute(
        select(KeywordTracking)
        .options(selectinload(KeywordTracking.keyword))
        .where(KeywordTracking.app_id == app_id)
    )).scalars().all()
    trackings = {
        (t.keyword.text.casefold(), canonical_locale(t.keyword.locale)): t for t in existing
    }
    missing = {row.key: row for row in reversed(rows) if row.key not in trackings}
    known = {
        (k.text, k.locale): k for k in (await session.execute(
            select(Keyword).where(Keyword.text.in_({row.text for row in missing.values()}))
        )).scalars()
    }
    for key, row in missing.items():
        keyword = known.get((row.text, row.locale)) or Keyword(text=row.text, locale=row.locale)
        trackings[key] = KeywordTracking(app_id=app_id, keyword=keyword)
        session.add(trackings[key])
    await session.flush()
    return trackings, set(missing)


async def _store_ranks(
    session: AsyncSession,
    rows: Sequence[_Row],
    trackings: dict[tuple[str, str], KeywordTracking],
    territories: dict[str, int],
) -> set[int]:
    ranked = {i: row for i, row in enumerate(rows) if row.source.rank is not None}
    stored = {
        (r.tracking_id, r.territory_id, r.recorded_at): r for r in (await session.execute(
            select(KeywordRanking).where(
                KeywordRanking.tracking_id.in_({trackings[row.key].id for row in ranked.values()}),
                KeywordRanking.recorded_at.in_({row.day for row in ranked.values()}),
            )
        )).scalars()
    }
    changed: set[int] = set()
    for i, row in ranked.items():
        rank = None if row.source.rank >= NOT_RANKED else row.source.rank
        identity = (trackings[row.key].id, territories[row.store], row.day)
        before = stored.get(identity)
        if before is None:
            tracking_id, territory_id, recorded_at = identity
            session.add(KeywordRanking(
                tracking_id=tracking_id, territory_id=territory_id, rank=rank, recorded_at=recorded_at,
            ))
        elif before.rank != rank:
            before.rank = rank
        else:
            continue
        changed.add(i)
    await session.flush()
    return changed


async def _store_scores(
    session: AsyncSession,
    app_id: int,
    rows: Sequence[_Row],
    trackings: dict[tuple[str, str], KeywordTracking],
) -> set[int]:
    """The cache holds one row per keyword and store, so only the newest measurement is kept."""
    newest: dict[tuple[str, str], int] = {}
    for i, row in enumerate(rows):
        if row.source.popularity is None and row.source.difficulty is None:
            continue
        identity = (trackings[row.key].keyword.text, row.store)
        if identity not in newest or rows[newest[identity]].day < row.day:
            newest[identity] = i
    stored = {
        (r.keyword, r.locale): r for r in (await session.execute(
            select(KeywordIntelCache).where(
                KeywordIntelCache.app_id == app_id, KeywordIntelCache.source == IMPORT_SOURCE,
            )
        )).scalars()
    }
    writes: dict[int, KeywordIntel] = {}
    for (text, store), i in newest.items():
        row, before = rows[i], stored.get((text, store))
        intel = KeywordIntel(
            keyword=text, locale=store, source=IMPORT_SOURCE,
            volume_score=row.source.popularity, difficulty_score=row.source.difficulty,
            fetched_at=row.day,
        )
        if before is not None:
            if before.fetched_at > row.day:
                continue
            if intel.volume_score is None and before.volume_score is not None:
                # The date says how old the popularity is, and this one is not new.
                intel.volume_score, intel.fetched_at = before.volume_score, before.fetched_at
            if intel.difficulty_score is None:
                intel.difficulty_score = before.difficulty_score
            if (before.volume_score, before.difficulty_score, before.fetched_at) == (
                intel.volume_score, intel.difficulty_score, intel.fetched_at,
            ):
                continue
        writes[i] = intel
    await upsert_intel(session, app_id, list(writes.values()))
    return set(writes)
