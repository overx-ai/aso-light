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
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.keyword_intel import KeywordIntelCache

ASA_RECOMMENDATIONS_SOURCE = "asa_recommendations"
AUDIENCE_SOURCE = "audience"

POPULARITY_SOURCE_ASA = "asa"
# ASA pins "no estimate" to 5, so a value at or below it says nothing.
ASA_POPULARITY_FLOOR = 5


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


def pick_popularity(
    rows: Iterable[KeywordIntel | KeywordIntelCache], now: datetime,
) -> tuple[int | None, str | None]:
    """One term's popularity and its source label. The only place that orders the sources."""
    score = {row.source: row.volume_score for row in rows if row.volume_score is not None}
    asa = score.get(ASA_RECOMMENDATIONS_SOURCE)
    if asa is not None and asa > ASA_POPULARITY_FLOOR:
        return asa, POPULARITY_SOURCE_ASA
    if AUDIENCE_SOURCE in score:
        return score[AUDIENCE_SOURCE], AUDIENCE_SOURCE
    return None, None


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

    Per-row delete-then-insert (rather than a dialect-specific ON CONFLICT)
    keeps the helper portable between SQLite-dev and Postgres-prod. Volume
    per call is bounded by the provider's batch size, so the cost is fine.
    Returns the number of rows written.
    """
    if not rows:
        return 0
    written = 0
    for r in rows:
        existing = await session.execute(
            select(KeywordIntelCache).where(
                KeywordIntelCache.app_id == app_id,
                KeywordIntelCache.keyword == r.keyword,
                KeywordIntelCache.locale == r.locale,
                KeywordIntelCache.source == r.source,
            )
        )
        row = existing.scalar_one_or_none()
        if row is None:
            session.add(
                KeywordIntelCache(
                    app_id=app_id,
                    keyword=r.keyword,
                    locale=r.locale,
                    source=r.source,
                    volume_score=r.volume_score,
                    difficulty_score=r.difficulty_score,
                    raw_score=r.raw_score,
                    popularity_source=r.popularity_source,
                    extra=r.extra or None,
                )
            )
        else:
            row.volume_score = r.volume_score
            row.difficulty_score = r.difficulty_score
            row.raw_score = r.raw_score
            row.popularity_source = r.popularity_source
            row.extra = r.extra or None
        written += 1
    await session.flush()
    return written
