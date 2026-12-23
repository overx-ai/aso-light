"""Bulk import of keywords with popularity, difficulty and ranks measured elsewhere (spec 033)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.app import App
from app.models.keyword import Keyword, KeywordRanking, KeywordTracking
from app.models.keyword_intel import KeywordIntelCache
from app.models.territory import Territory
from app.schemas.keyword import KeywordImportOut, KeywordImportRow, SkippedImportRow
from app.services.analytics import _dialect_insert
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


# Folded text and locale: one tracked keyword.
_KeywordKey = tuple[str, str]


@dataclass(slots=True)
class _Row:
    text: str
    store: str
    locale: str
    day: datetime
    source: KeywordImportRow

    @property
    def key(self) -> _KeywordKey:
        return self.text.casefold(), self.locale


def _start_of_day(moment: datetime | None, now: datetime) -> datetime:
    """An imported rank has no marker column. The start of its UTC day identifies it, and puts it
    before every live check of that day, which it must not replace as the current rank."""
    moment = moment or now
    try:
        moment = moment.astimezone(timezone.utc) if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
    except OverflowError as exc:
        raise InvalidImportRowError("recorded_at is out of range") from exc
    if moment > now + CLOCK_TOLERANCE:
        raise InvalidImportRowError("recorded_at is in the future")
    return datetime.combine(min(moment, now).date(), time.min, timezone.utc)


def _parse(row: KeywordImportRow, now: datetime) -> _Row:
    text = " ".join(row.keyword.split())
    if not text:
        raise InvalidImportRowError("empty keyword")
    if len(text) > MAX_KEYWORD_LENGTH:
        raise InvalidImportRowError(f"longer than {MAX_KEYWORD_LENGTH} characters")
    # A UTF-16 file read as UTF-8 is full of them, and PostgreSQL refuses the whole import.
    if "\x00" in text:
        raise InvalidImportRowError("unreadable characters")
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


def _parse_all(
    rows: Sequence[KeywordImportRow], territories: dict[str, int],
) -> tuple[list[_Row], list[SkippedImportRow]]:
    now = datetime.now(timezone.utc)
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
    return parsed, skipped


async def _wait_for_other_imports(session: AsyncSession, app_id: int) -> None:
    """Two imports of one app at once would both insert the same rows. An update that changes nothing
    locks the app on PostgreSQL and also on SQLite, which ignores FOR UPDATE."""
    await session.execute(
        update(App).where(App.id == app_id).values(updated_at=App.updated_at),
        execution_options={"synchronize_session": False},
    )


async def import_keywords(
    session: AsyncSession, app_id: int, rows: Sequence[KeywordImportRow],
) -> KeywordImportOut:
    """Track the keywords and store what was measured. The caller has checked who owns the app."""
    territories = dict((await session.execute(select(Territory.code, Territory.id))).tuples().all())
    parsed, skipped = _parse_all(rows, territories)

    await _wait_for_other_imports(session, app_id)
    trackings, added = await _track(session, app_id, parsed)
    changed = await _store_ranks(session, parsed, trackings, territories)
    changed |= await _store_scores(session, app_id, parsed, trackings)
    return KeywordImportOut(
        added=len(added),
        updated=len(changed - added),
        unchanged=len({row.key for row in parsed} - added - changed),
        skipped=skipped,
    )


async def _track(
    session: AsyncSession, app_id: int, rows: Sequence[_Row],
) -> tuple[dict[_KeywordKey, KeywordTracking], set[_KeywordKey]]:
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
    if missing:
        # Another app's import can add the same shared keyword. Sorted, so that two never deadlock.
        texts = sorted({(row.text, row.locale) for row in missing.values()})
        await session.execute(
            _dialect_insert(session)(Keyword.__table__)
            .values([{"text": text, "locale": locale} for text, locale in texts])
            .on_conflict_do_nothing(index_elements=["text", "locale"])
        )
    known = {
        (k.text, k.locale): k for k in (await session.execute(
            select(Keyword).where(Keyword.text.in_({row.text for row in missing.values()}))
        )).scalars()
    }
    for key, row in missing.items():
        trackings[key] = KeywordTracking(app_id=app_id, keyword=known[(row.text, row.locale)])
        session.add(trackings[key])
    await session.flush()
    return trackings, set(missing)


async def _store_ranks(
    session: AsyncSession,
    rows: Sequence[_Row],
    trackings: dict[_KeywordKey, KeywordTracking],
    territories: dict[str, int],
) -> set[_KeywordKey]:
    """The keywords whose stored ranks changed."""
    ranked = [row for row in rows if row.source.rank is not None]
    stored = {
        (r.tracking_id, r.territory_id, r.recorded_at): r for r in (await session.execute(
            select(KeywordRanking).where(
                KeywordRanking.tracking_id.in_({trackings[row.key].id for row in ranked}),
                KeywordRanking.recorded_at.in_({row.day for row in ranked}),
            )
        )).scalars()
    }
    changed: set[_KeywordKey] = set()
    for row in ranked:
        rank = None if row.source.rank >= NOT_RANKED else row.source.rank
        tracking_id, territory_id = trackings[row.key].id, territories[row.store]
        before = stored.get((tracking_id, territory_id, row.day))
        if before is None:
            session.add(KeywordRanking(
                tracking_id=tracking_id, territory_id=territory_id, rank=rank, recorded_at=row.day,
            ))
        elif before.rank != rank:
            before.rank = rank
        else:
            continue
        changed.add(row.key)
    await session.flush()
    return changed


def _merge_score(row: _Row, text: str, before: KeywordIntelCache | None) -> KeywordIntel | None:
    """What to write over the stored measurement; ``None`` if it is newer or says the same."""
    intel = KeywordIntel(
        keyword=text, locale=row.store, source=IMPORT_SOURCE,
        volume_score=row.source.popularity, difficulty_score=row.source.difficulty,
        fetched_at=row.day,
    )
    if before is None:
        return intel
    adds_popularity = before.volume_score is None and row.source.popularity is not None
    if before.fetched_at > row.day and not adds_popularity:
        return None
    if intel.volume_score is None and before.volume_score is not None:
        # The date says how old the popularity is, and this one is not new.
        intel.volume_score, intel.fetched_at = before.volume_score, before.fetched_at
    if intel.difficulty_score is None:
        intel.difficulty_score = before.difficulty_score
    unchanged = (before.volume_score, before.difficulty_score, before.fetched_at) == (
        intel.volume_score, intel.difficulty_score, intel.fetched_at,
    )
    return None if unchanged else intel


def _recency(row: _Row) -> tuple[bool, datetime]:
    return row.source.popularity is not None, row.day


async def _store_scores(
    session: AsyncSession,
    app_id: int,
    rows: Sequence[_Row],
    trackings: dict[_KeywordKey, KeywordTracking],
) -> set[_KeywordKey]:
    """The keywords whose stored scores changed. The cache holds one row per keyword and store,
    so only the newest measurement is kept, one with a popularity before one without."""
    newest: dict[tuple[str, str], _Row] = {}
    for row in rows:
        if row.source.popularity is None and row.source.difficulty is None:
            continue
        identity = (trackings[row.key].keyword.text, row.store)
        if identity not in newest or _recency(newest[identity]) < _recency(row):
            newest[identity] = row
    stored = {
        (r.keyword, r.locale): r for r in (await session.execute(
            select(KeywordIntelCache).where(
                KeywordIntelCache.app_id == app_id, KeywordIntelCache.source == IMPORT_SOURCE,
            )
        )).scalars()
    }
    writes: list[KeywordIntel] = []
    changed: set[_KeywordKey] = set()
    for (text, store), row in newest.items():
        intel = _merge_score(row, text, stored.get((text, store)))
        if intel is not None:
            writes.append(intel)
            changed.add(row.key)
    await upsert_intel(session, app_id, writes)
    return changed
