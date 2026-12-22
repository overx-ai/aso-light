"""iTunes Search API integration for checking app rankings."""

from __future__ import annotations

import logging
from typing import Any, Protocol

import httpx

from app.services.keywords.concurrency import gather_bounded
from app.services.keywords.throttle import itunes_throttle

logger = logging.getLogger(__name__)

# Bounded concurrency for batch fan-out over a single shared client. Keeps the
# backend from opening N parallel sockets to iTunes while still beating a fully
# serial loop. Pairs with the process-global min-interval throttle.
_BATCH_CONCURRENCY = 5

ITUNES_UNAVAILABLE_DETAIL = (
    "The App Store did not answer or refused the request. Try again in a few minutes."
)


class ITunesSearchError(Exception):
    """No usable answer from iTunes, which says nothing about ranks or apps.

    The message is fixed text, never the cause: callers show it to users.
    """

    def __init__(self) -> None:
        super().__init__(ITUNES_UNAVAILABLE_DETAIL)


def is_valid_track_id(asc_app_id: str) -> bool:
    """True if ``asc_app_id`` is a numeric iTunes track ID.

    iTunes ``trackId`` is always numeric; a non-numeric competitor id can never
    match in the SERP comparison, so callers should reject it up front.
    """
    return asc_app_id.strip().isdigit()


def _usable_results(data: Any) -> list[dict[str, Any]] | None:
    if not isinstance(data, dict) or data.get("errorMessage"):
        return None
    results = data.get("results")
    if not isinstance(results, list) or not all(isinstance(r, dict) for r in results):
        return None
    return results


class _HasIconAndAscId(Protocol):
    """Minimal duck-type for ``backfill_icons`` — works on ORM rows or any object
    with an ``asc_app_id`` and a writable ``icon_url`` attribute."""

    asc_app_id: str
    icon_url: str | None


class ITunesSearchService:
    """Check app rankings using the iTunes Search API."""

    SEARCH_URL = "https://itunes.apple.com/search"
    LOOKUP_URL = "https://itunes.apple.com/lookup"

    async def lookup_apps(
        self,
        track_ids: list[str],
        country: str = "us",
        *,
        client: httpx.AsyncClient | None = None,
    ) -> list[dict[str, Any]]:
        """Look up rich metadata for one or more iTunes track IDs.

        Returns the raw iTunes lookup payload entries (one per id found).
        Raises :class:`ITunesSearchError` when iTunes gives no usable answer.
        Useful keys: trackName, sellerName, primaryGenreName, averageUserRating,
        userRatingCount, releaseDate, version, fileSizeBytes, price, currency,
        artworkUrl100, formattedPrice, description, trackContentRating.

        Pass ``client`` to reuse a shared :class:`httpx.AsyncClient` across a
        batch of calls; otherwise a short-lived one is created and closed.
        """
        if not track_ids:
            return []
        # /lookup returns exactly one entry per id, so no "limit" param is needed
        # (it is meaningless here, unlike /search).
        params = {
            "id": ",".join(t for t in track_ids if t),
            "country": country,
            "media": "software",
            "entity": "software",
        }
        return await self._throttled_fetch(client, self.LOOKUP_URL, params)

    async def _throttled_fetch(
        self, client: httpx.AsyncClient | None, url: str, params: dict[str, Any],
    ) -> list[dict[str, Any]]:
        await itunes_throttle()
        if client is not None:
            return await self._fetch_results(client, url, params)
        async with httpx.AsyncClient(timeout=15.0) as owned_client:
            return await self._fetch_results(owned_client, url, params)

    @staticmethod
    async def _fetch_results(
        client: httpx.AsyncClient, url: str, params: dict[str, Any],
    ) -> list[dict[str, Any]]:
        status: int | None = None
        try:
            response = await client.get(url, params=params)
            status = response.status_code
            response.raise_for_status()
            # A block page can arrive as a 200 with a non-JSON body.
            data = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            reason, cause = type(exc).__name__, exc
        else:
            results = _usable_results(data)
            if results is not None:
                return results
            reason, cause = "unusable body", None
        logger.warning(
            "iTunes request failed url=%s term=%r country=%r status=%s reason=%s",
            url, params.get("term") or params.get("id"), params["country"], status, reason,
        )
        raise ITunesSearchError from cause

    # Fallback storefronts tried (in order) when an app isn't found in the
    # primary country. Covers ~80% of single-region launches. Apps in pre-release
    # / "waiting for review" never appear on iTunes Search regardless of country.
    _ICON_FALLBACK_COUNTRIES = ("us", "gb", "de", "jp", "br", "fr", "ru", "in", "cn")

    async def fetch_icon_urls(
        self, track_ids: list[str], country: str = "us",
    ) -> dict[str, str]:
        """Return a ``{asc_app_id: icon_url}`` map for the given track ids.

        Tries ``country`` first, then falls back through major storefronts for
        ids that come back empty (single-region launches). Uses ``artworkUrl512``
        when present so the dashboard card renders crisply on retina; falls back
        through 100 → 60. Missing ids are simply omitted — callers should leave
        the existing ``icon_url`` untouched on miss. Icons are decoration, so a
        failed lookup counts as a miss instead of failing the caller's app sync.
        """
        if not track_ids:
            return {}

        # dict.fromkeys preserves order while de-duplicating the primary country
        # against the fallback list.
        countries = list(dict.fromkeys([country, *self._ICON_FALLBACK_COUNTRIES]))

        out: dict[str, str] = {}
        remaining = [t for t in track_ids if t]

        for c in countries:
            if not remaining:
                break
            try:
                found = await self.lookup_apps(remaining, country=c)
            except ITunesSearchError:
                continue
            for r in found:
                track_id = str(r.get("trackId", ""))
                if not track_id or track_id in out:
                    continue
                url = (
                    r.get("artworkUrl512")
                    or r.get("artworkUrl100")
                    or r.get("artworkUrl60")
                )
                if url:
                    out[track_id] = url
            remaining = [t for t in remaining if t not in out]
        return out

    async def backfill_icons(self, apps: list[_HasIconAndAscId]) -> int:
        """Set ``icon_url`` on each app in ``apps`` from iTunes Search.

        Mutates rows in place. Returns the number of icons actually filled
        (apps without an ``asc_app_id`` and apps the iTunes lookup can't find
        are silently skipped, leaving any pre-existing ``icon_url`` untouched).
        Caller is responsible for flushing/committing the session.
        """
        ids = [a.asc_app_id for a in apps if a.asc_app_id]
        if not ids:
            return 0
        icon_map = await self.fetch_icon_urls(ids)
        filled = 0
        for a in apps:
            url = icon_map.get(a.asc_app_id)
            if url:
                a.icon_url = url
                filled += 1
        return filled

    async def search_apps(
        self,
        term: str,
        country: str = "us",
        limit: int = 200,
        *,
        client: httpx.AsyncClient | None = None,
    ) -> list[dict]:
        """Search for apps and return results with their positions.

        Args:
            term: Search term.
            country: Two-letter country code (e.g., "us", "de").
            limit: Maximum number of results (max 200).
            client: Optional shared :class:`httpx.AsyncClient` to reuse across a
                batch of searches. When omitted, a short-lived one is created.

        Returns:
            List of dicts with keys: position, app_id, name, bundle_id, icon_url,
            rating_count. Empty only when iTunes answered with no results.

        Raises:
            ITunesSearchError: iTunes gave no usable answer.
        """
        found = await self._throttled_fetch(client, self.SEARCH_URL, {
            "term": term.strip(),
            "country": country,
            "media": "software",
            "limit": min(limit, 200),
        })
        results: list[dict] = []
        for i, result in enumerate(found, start=1):
            results.append({
                "position": i,
                "app_id": str(result.get("trackId", "")),
                "name": result.get("trackName", ""),
                "bundle_id": result.get("bundleId", ""),
                "icon_url": result.get("artworkUrl60", ""),
                "rating_count": result.get("userRatingCount") or 0,
                "avg_rating": result.get("averageUserRating"),
                "updated_at": result.get("currentVersionReleaseDate"),
            })
        return results

    async def search_apps_batch(
        self,
        terms: list[tuple[str, str]],
        *,
        concurrency: int = _BATCH_CONCURRENCY,
    ) -> list[list[dict] | None]:
        """Run several ``search_apps`` calls over a SINGLE shared client with
        bounded concurrency.

        Args:
            terms: List of ``(term, country)`` pairs. Order is preserved in the
                returned list (result ``i`` corresponds to ``terms[i]``).
            concurrency: Max in-flight iTunes requests at once.

        Returns:
            One result list per input pair, in the same order; ``None`` for a
            search that failed, so one refusal does not lose the others.
        """
        if not terms:
            return []
        async with httpx.AsyncClient(timeout=15.0) as client:
            async def _search(pair: tuple[str, str]) -> list[dict] | None:
                term, country = pair
                try:
                    return await self.search_apps(term, country, client=client)
                except ITunesSearchError:
                    return None

            return await gather_bounded(terms, _search, concurrency=concurrency)

    async def get_app_rank(
        self,
        term: str,
        app_id: str,
        country: str = "us",
        *,
        client: httpx.AsyncClient | None = None,
    ) -> int | None:
        """Get the rank of a specific app for a search term.

        Args:
            term: Search term.
            app_id: iTunes track ID as string.
            country: Two-letter country code.
            client: Optional shared :class:`httpx.AsyncClient` to reuse across a
                batch of rank checks.

        Returns:
            Position (1-indexed) or None if not found in top 200.

        Raises:
            ITunesSearchError: the search failed, so the rank is unknown.
        """
        results = await self.search_apps(term, country, client=client)
        for result in results:
            if result["app_id"] == app_id:
                return result["position"]
        return None
