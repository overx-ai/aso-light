"""Provider ABC + the cache-write helper every provider funnels through.

Adding a new source is two steps:
1. Subclass :class:`KeywordIntelProvider` and implement ``fetch()``.
2. Call :func:`upsert_intel` with the rows it returns. The ABC does not own
   I/O, so providers can be unit-tested without a session.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.keyword_intel import KeywordIntelCache

ASA_RECOMMENDATIONS_SOURCE = "asa_recommendations"
IMPORT_SOURCE = "import"
AUDIENCE_SOURCE = "audience"
# The same estimate, stored by the rank refresh for every keyword it checks.
SERP_SOURCE = "serp"

POPULARITY_SOURCE_ASA = "asa"
# Apple pins "no estimate" to 5, so a value at or below it says nothing.
ASA_POPULARITY_FLOOR = 5
# Imported values are Apple's too, read by another tool at a known time.
IMPORT_MAX_AGE = timedelta(days=30)


@dataclass(slots=True)
class KeywordIntel:
    """One project-normalized intel signal for a keyword in a locale.

    All scores are 0–100 ints (or ``None`` if the source can't produce them).
    The provider's native value lives in ``raw_score`` for debugging — it is
    not safe to compare across sources directly.
    """

    keyword: str
    locale: str
    source: str
    volume_score: int | None = None
    difficulty_score: int | None = None
    raw_score: int | None = None
    popularity_source: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)
    #: When the values were measured; ``None`` means now.
    fetched_at: datetime | None = None


PopularityRow = KeywordIntel | KeywordIntelCache


def pick_popularity_row(rows: Iterable[PopularityRow], now: datetime) -> PopularityRow | None:
    """The row to believe for one term. The only place that orders the sources."""
    by_source = {row.source: row for row in rows if row.volume_score is not None}
    imported = by_source.get(IMPORT_SOURCE)
    if imported and imported.fetched_at and now - imported.fetched_at >= IMPORT_MAX_AGE:
        del by_source[IMPORT_SOURCE]
    for source in (ASA_RECOMMENDATIONS_SOURCE, IMPORT_SOURCE):
        if source in by_source and by_source[source].volume_score > ASA_POPULARITY_FLOOR:
            return by_source[source]
    # A live score has no date yet: it is the newest.
    return max(
        (by_source[source] for source in (AUDIENCE_SOURCE, SERP_SOURCE) if source in by_source),
        key=lambda row: row.fetched_at or now,
        default=None,
    )


def popularity_label(row: PopularityRow) -> str:
    return {
        ASA_RECOMMENDATIONS_SOURCE: POPULARITY_SOURCE_ASA, SERP_SOURCE: AUDIENCE_SOURCE,
    }.get(row.source, row.source)


def pick_popularity(rows: Iterable[PopularityRow], now: datetime) -> tuple[int | None, str | None]:
    row = pick_popularity_row(rows, now)
    return (row.volume_score, popularity_label(row)) if row else (None, None)


class KeywordIntelProvider(ABC):
    """Abstract source of :class:`KeywordIntel` rows.

    Providers should be **pure** with respect to the DB session — they call
    out to whatever upstream they wrap (ASA API, MobileAction, etc.) and
    return rows. Persistence is the caller's responsibility (via
    :func:`upsert_intel`) so the ABC stays test-friendly.
    """

    #: Stable identifier written to ``KeywordIntelCache.source``. Must be
    #: unique across providers and stable across versions.
    name: str

    #: Keywords whose lookup failed in the last ``fetch``.
    failed_lookups: int = 0

    @abstractmethod
    async def fetch(
        self, *, app_id: int, session: AsyncSession, **kwargs: Any,
    ) -> list[KeywordIntel]:
        """Pull intel rows. Implementations may take provider-specific kwargs."""

    async def after_upsert(self, session: AsyncSession) -> None:
        """Side effects beyond the cache, run once this provider's rows are written."""


async def upsert_intel(
    session: AsyncSession, app_id: int, rows: list[KeywordIntel],
) -> int:
    """Insert/update one ``keyword_intel_cache`` row per intel.

    One read, then plain ORM writes (rather than a dialect-specific ON
    CONFLICT), keeps the helper portable between SQLite-dev and Postgres-prod.
    Returns the number of rows written.
    """
    if not rows:
        return 0
    written = 0
    now = datetime.now(timezone.utc)
    stored = {
        (row.keyword, row.locale, row.source): row for row in (await session.execute(
            select(KeywordIntelCache).where(
                KeywordIntelCache.app_id == app_id,
                KeywordIntelCache.source.in_({r.source for r in rows}),
            )
        )).scalars()
    }
    for r in rows:
        key = (r.keyword, r.locale, r.source)
        row = stored.get(key)
        if row is None:
            row = stored[key] = KeywordIntelCache(
                app_id=app_id, keyword=r.keyword, locale=r.locale, source=r.source,
            )
            session.add(row)
        row.volume_score = r.volume_score
        row.difficulty_score = r.difficulty_score
        row.raw_score = r.raw_score
        row.popularity_source = r.popularity_source
        row.extra = r.extra or None
        row.fetched_at = r.fetched_at or now
        written += 1
    await session.flush()
    return written
