"""Poll iTunes search and persist a top-N snapshot for a watched keyword."""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.visibility import (
    KeywordVisibilityResult,
    KeywordVisibilitySnapshot,
    KeywordVisibilityWatch,
)
from app.services.keywords.itunes_search import ITunesSearchService

logger = logging.getLogger(__name__)

MAX_RESULTS_PER_SNAPSHOT = 20


async def poll_watch(
    watch: KeywordVisibilityWatch,
    session: AsyncSession,
    *,
    search_service: ITunesSearchService | None = None,
) -> KeywordVisibilitySnapshot:
    """Run one poll for a watched (keyword, country) pair.

    Calls iTunes Search, captures the top ``MAX_RESULTS_PER_SNAPSHOT`` rows,
    and creates a snapshot + result rows. Caller is responsible for
    committing the transaction. A failed search raises ``ITunesSearchError``
    and writes nothing.
    """
    svc = search_service or ITunesSearchService()
    results = await svc.search_apps(
        watch.text, country=watch.country.lower(), limit=MAX_RESULTS_PER_SNAPSHOT,
    )
    snapshot = KeywordVisibilitySnapshot(
        watch_id=watch.id,
        results_count=len(results),
    )
    session.add(snapshot)
    await session.flush()

    for result in results:
        session.add(
            KeywordVisibilityResult(
                snapshot_id=snapshot.id,
                position=int(result.get("position") or 0),
                track_id=str(result.get("app_id") or ""),
                name=str(result.get("name") or ""),
                bundle_id=str(result.get("bundle_id") or ""),
                icon_url=str(result.get("icon_url") or ""),
            )
        )

    watch.last_polled_at = datetime.now(timezone.utc)
    await session.flush()

    logger.info(
        "Visibility poll: app=%s watch=%s text=%r country=%s results=%d",
        watch.app_id, watch.id, watch.text, watch.country, len(results),
    )
    return snapshot
