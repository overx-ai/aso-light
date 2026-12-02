"""Service for managing Custom Product Pages (CPP) via the ASC API.

Wraps the JSON:API calls for the Custom Product Page resource tree:

    appCustomProductPages
      -> appCustomProductPageVersions
        -> appCustomProductPageLocalizations
          -> appScreenshotSets -> appScreenshots

Screenshots reuse the standard set/asset model, so the same
:meth:`ASCCustomProductPageService.get_cpp_screenshots` shaping logic also
backs :meth:`get_default_screenshots` for the live (default) product page —
the source for the old-vs-new visual comparison.

A localization also carries its promotional text and, since Oct 2025, its own
``searchKeywords``: ``appKeywords`` linkages that let the page appear in
organic search (spec 017).
"""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING

from app.schemas.cpp import CPPKeywordRow
from app.services.asc import screenshots as shots
from app.services.asc.errors import (
    ASCAPIError,
    ASCRequestInvalidError,
    ChildResourceNotFoundError,
)

if TYPE_CHECKING:
    from app.services.asc.client import ASCClient

# The parent localization type + set relationship key for CPP screenshots. The
# reserve/PUT/commit upload and set resolution themselves live in
# ``app.services.asc.screenshots`` (shared with PPO treatment localizations).
_CPP_LOCALIZATION_TYPE = "appCustomProductPageLocalizations"
_CPP_SET_RELATIONSHIP = "appCustomProductPageLocalization"
_KEYWORD_TYPE = "appKeywords"
_SEARCH_KEYWORDS = "searchKeywords"

# Guideline 4.3(b) saturated categories (bible 07-app-store/01-review-guidelines,
# 2026-10-16). A CPP keyword hitting one is a review risk the caller weighs.
CROWDED_CATEGORY_TERMS: tuple[str, ...] = (
    "dating",
    "flashlight",
    "sound effects",
    "wallpaper",
    "timer",
    "fortune telling",
    "astrology",
    "horoscope",
    "zodiac",
    "palm reading",
    "tarot",
)
_UNOFFERED_KEYWORD_ERROR = (
    "Apple offers no such keyword for this locale. A CPP takes "
    "only keywords from the app's own keyword field."
)

logger = logging.getLogger(__name__)


# CPP version states that accept localization and screenshot writes, in order
# of preference. ``WAITING_FOR_REVIEW`` / ``IN_REVIEW`` are deliberately absent:
# a write there lands on a page Apple is reviewing.
_EDITABLE_VERSION_STATES = (
    "PREPARE_FOR_SUBMISSION",
    "REJECTED",
    "DEVELOPER_REJECTED",
    "METADATA_REJECTED",
)


def _cpp_version_state(version: dict) -> str | None:
    return (version.get("attributes") or {}).get("state")


class CPPVersionNotEditableError(shots.NotEditableError):
    def __init__(self, subject: str, states: list[str | None]) -> None:
        self.states = sorted({state or "unknown" for state in states})
        found = ", ".join(self.states) or "no versions"
        super().__init__(
            f"No editable version for {subject} (found: {found}). A Custom "
            "Product Page's localizations and screenshots change only on a "
            f"version in one of: {', '.join(_EDITABLE_VERSION_STATES)}. Create "
            "a new version of the page in App Store Connect first."
        )


def _keyword_key(keyword: str) -> str:
    return " ".join(keyword.split()).casefold()


def crowded_terms(keyword: str) -> list[str]:
    """The 4.3(b) crowded-category terms ``keyword`` contains, as whole words."""
    folded = _keyword_key(keyword)
    return [
        term
        for term in CROWDED_CATEGORY_TERMS
        if re.search(rf"\b{re.escape(term)}s?\b", folded)
    ]


def _crowded_warning(keyword: str) -> str | None:
    terms = crowded_terms(keyword)
    if not terms:
        return None
    return (
        f"matches the crowded 4.3(b) category {', '.join(terms)}; App Review "
        "may reject a page that targets it."
    )


def plan_search_keywords(
    requested: list[str], current: list[str], offered: list[str]
) -> list[CPPKeywordRow]:
    """Diff a requested keyword set against a localization's current one.

    Only an id Apple lists (``offered``, or already assigned) can be linked;
    any other keyword is an ``error`` row, never sent. Matching ignores case
    and repeated spaces; a row carries Apple's own id.
    """
    known = {_keyword_key(keyword_id): keyword_id for keyword_id in [*offered, *current]}
    assigned = {_keyword_key(keyword_id) for keyword_id in current}
    wanted: set[str] = set()
    rows: list[CPPKeywordRow] = []
    for keyword in requested:
        key = _keyword_key(keyword)
        if not key or key in wanted:
            continue
        wanted.add(key)
        warning = _crowded_warning(keyword)
        keyword_id = known.get(key)
        if keyword_id is None:
            rows.append(
                CPPKeywordRow(
                    keyword=keyword,
                    action="error",
                    warning=warning,
                    error=_UNOFFERED_KEYWORD_ERROR,
                )
            )
        else:
            action = "keep" if key in assigned else "add"
            rows.append(CPPKeywordRow(keyword=keyword_id, action=action, warning=warning))
    rows.extend(
        CPPKeywordRow(keyword=keyword_id, action="remove")
        for keyword_id in current
        if _keyword_key(keyword_id) not in wanted
    )
    return rows


def _keyword_linkages(keyword_ids: list[str]) -> dict:
    return {"data": [{"type": _KEYWORD_TYPE, "id": keyword_id} for keyword_id in keyword_ids]}


def _search_keywords_path(localization_id: str) -> str:
    return f"/{_CPP_LOCALIZATION_TYPE}/{localization_id}/relationships/{_SEARCH_KEYWORDS}"


class ASCCustomProductPageService:
    """Service for managing Custom Product Pages via the ASC API.

    Read methods return either the raw JSON:API ``data`` array (for the
    list/get helpers) or already-shaped dicts (for the screenshot helpers,
    which resolve ``included`` assets and build CDN source URLs).
    """

    def __init__(self, client: ASCClient):
        self.client = client

    # ------------------------------------------------------------------
    # Custom Product Pages — read
    # ------------------------------------------------------------------

    async def list_cpps(self, asc_app_id: str) -> list[dict]:
        """Fetch the Custom Product Pages for an app.

        ``GET /v1/apps/{asc_app_id}/appCustomProductPages``

        Returns:
            List of JSON:API resource objects with id and
            attributes.{name, visible}.
        """
        return await self.client._get_all_pages(
            f"/apps/{asc_app_id}/appCustomProductPages",
            params={
                "fields[appCustomProductPages]": "name,visible",
                "limit": 200,
            },
        )

    async def get_cpp(self, cpp_id: str) -> dict:
        """Fetch a single Custom Product Page.

        ``GET /v1/appCustomProductPages/{cpp_id}``

        Returns:
            The JSON:API resource dict with id and attributes.
        """
        response = await self.client._get(
            f"/appCustomProductPages/{cpp_id}",
            params={"fields[appCustomProductPages]": "name,visible"},
        )
        return response.get("data", {})

    # One ASC key reaches every app of its Apple team, so owning the app
    # proves nothing about a page or localization id passed next to it.

    async def assert_cpp_in_app(self, asc_app_id: str, cpp_id: str) -> None:
        if cpp_id not in {page["id"] for page in await self.list_cpps(asc_app_id)}:
            raise ChildResourceNotFoundError("Custom Product Page not found for this app")

    async def assert_localization_in_cpp(self, cpp_id: str, localization_id: str) -> None:
        for version in await self.list_versions(cpp_id):
            localizations = await self.list_localizations(version["id"])
            if any(item["id"] == localization_id for item in localizations):
                return
        raise ChildResourceNotFoundError(
            "Localization not found for this Custom Product Page"
        )

    # ------------------------------------------------------------------
    # Custom Product Pages — write
    # ------------------------------------------------------------------

    async def create_cpp(
        self,
        asc_app_id: str,
        name: str,
        locale: str = "en-US",
        visible: bool = True,
        deep_link: str | None = None,
    ) -> dict:
        """Create a Custom Product Page.

        ``POST /v1/appCustomProductPages``

        ASC requires a page to be created together with its first version and a
        localization, so this sends a **compound** create: the page, an inline
        ``appCustomProductPageVersions`` and an inline
        ``appCustomProductPageLocalizations`` for ``locale`` — linked by Apple's
        ``${...}`` inline-creation ids (the same idiom as the pricing schedules).
        Extra locales are added afterwards with
        :meth:`find_or_create_localization_id`.

        The inline version **must** carry an ``attributes`` object: Apple drops a
        relationships-only inline resource and then reports the misleading error
        "must provide a value for the relationship 'appCustomProductPageLocalizations'"
        (the localizations are nested under the dropped version). ``deepLink`` is
        the version's only writable attribute — ``None`` sends ``null`` (no deep
        link), which is enough to make the version a well-formed inline resource.

        ``visible`` is **not** accepted on CREATE, so the requested visibility is
        applied with a best-effort follow-up update — a brand-new page may refuse
        a visibility change until it has content, and that must not fail the
        create (screenshots still upload; visibility can be set later).

        Returns:
            The created appCustomProductPages resource dict.
        """
        version_lid = "${cpp-version-1}"
        localization_lid = "${cpp-localization-1}"
        body = {
            "data": {
                "type": "appCustomProductPages",
                "attributes": {
                    "name": name,
                },
                "relationships": {
                    "app": {
                        "data": {"type": "apps", "id": asc_app_id},
                    },
                    "appCustomProductPageVersions": {
                        "data": [{
                            "type": "appCustomProductPageVersions",
                            "id": version_lid,
                        }],
                    },
                },
            },
            "included": [
                {
                    "type": "appCustomProductPageVersions",
                    "id": version_lid,
                    "attributes": {"deepLink": deep_link},
                    "relationships": {
                        "appCustomProductPageLocalizations": {
                            "data": [{
                                "type": "appCustomProductPageLocalizations",
                                "id": localization_lid,
                            }],
                        },
                    },
                },
                {
                    "type": "appCustomProductPageLocalizations",
                    "id": localization_lid,
                    "attributes": {"locale": locale},
                },
            ],
        }
        response = await self.client._post(
            "/appCustomProductPages", json=body
        )
        created = response.get("data", {})
        cpp_id = created.get("id")
        if cpp_id and visible is not None:
            try:
                return await self.update_cpp(cpp_id, visible=visible) or created
            except ASCAPIError:
                logger.warning(
                    "CPP %s created but visible=%s not applied "
                    "(ASC rejected the update)", cpp_id, visible,
                )
        return created

    async def create_localization(
        self, version_id: str, locale: str
    ) -> dict:
        """Create a localization under a CPP version.

        ``POST /v1/appCustomProductPageLocalizations``

        Screenshot sets hang off the localization, so a localization for the
        target ``locale`` must exist before any screenshot can be uploaded.

        Returns:
            The created ``appCustomProductPageLocalizations`` resource dict.
        """
        body = {
            "data": {
                "type": "appCustomProductPageLocalizations",
                "attributes": {
                    "locale": locale,
                },
                "relationships": {
                    "appCustomProductPageVersion": {
                        "data": {
                            "type": "appCustomProductPageVersions",
                            "id": version_id,
                        },
                    },
                },
            }
        }
        response = await self.client._post(
            "/appCustomProductPageLocalizations", json=body
        )
        return response.get("data", {})

    async def update_cpp(
        self,
        cpp_id: str,
        name: str | None = None,
        visible: bool | None = None,
    ) -> dict:
        """Update a Custom Product Page.

        ``PATCH /v1/appCustomProductPages/{cpp_id}``

        Only the provided (non-None) attributes are sent.

        Returns:
            The updated appCustomProductPages resource dict.
        """
        attributes: dict[str, object] = {}
        if name is not None:
            attributes["name"] = name
        if visible is not None:
            attributes["visible"] = visible
        if not attributes:
            raise ASCRequestInvalidError(
                "update_cpp called with no fields to update"
            )
        body = {
            "data": {
                "type": "appCustomProductPages",
                "id": cpp_id,
                "attributes": attributes,
            }
        }
        response = await self.client._patch(
            f"/appCustomProductPages/{cpp_id}", json=body
        )
        return response.get("data", {})

    async def delete_cpp(self, cpp_id: str) -> None:
        """Delete a Custom Product Page.

        ``DELETE /v1/appCustomProductPages/{cpp_id}``
        """
        await self.client._delete(f"/appCustomProductPages/{cpp_id}")

    # ------------------------------------------------------------------
    # CPP Versions / Localizations — read
    # ------------------------------------------------------------------

    async def list_versions(self, cpp_id: str) -> list[dict]:
        """Fetch the versions of a Custom Product Page.

        ``GET /v1/appCustomProductPages/{cpp_id}/appCustomProductPageVersions``

        Returns:
            List of JSON:API resource objects with id and
            attributes.{version, state, deepLink}.
        """
        return await self.client._get_all_pages(
            f"/appCustomProductPages/{cpp_id}/appCustomProductPageVersions",
            params={
                "fields[appCustomProductPageVersions]": "version,state,deepLink",
                "limit": 200,
            },
        )

    async def get_editable_version(self, cpp_id: str) -> shots.EditableVersion:
        """The CPP version localizations and screenshots may be written to.

        Raises:
            CPPVersionNotEditableError: No version is editable. There is no
                fallback to another version, which could be in review or
                published; the message names every state found.
        """
        versions = await self.list_versions(cpp_id)
        for state in _EDITABLE_VERSION_STATES:
            for version in versions:
                if _cpp_version_state(version) == state:
                    return shots.EditableVersion(
                        id=version["id"],
                        state=state,
                        version_string=(version.get("attributes") or {}).get("version"),
                    )
        raise CPPVersionNotEditableError(
            f"Custom Product Page {cpp_id}",
            [_cpp_version_state(version) for version in versions],
        )

    async def get_editable_version_id(self, cpp_id: str) -> str:
        return (await self.get_editable_version(cpp_id)).id

    async def assert_localization_editable(self, localization_id: str) -> None:
        """Refuse a localization whose CPP version is not editable."""
        response = await self.client._get(
            f"/{_CPP_LOCALIZATION_TYPE}/{localization_id}",
            params={"include": "appCustomProductPageVersion"},
        )
        states = [
            _cpp_version_state(item)
            for item in response.get("included", [])
            if item.get("type") == "appCustomProductPageVersions"
        ]
        if not any(state in _EDITABLE_VERSION_STATES for state in states):
            raise CPPVersionNotEditableError(
                f"CPP localization {localization_id}", states or [None]
            )

    async def list_localizations(self, version_id: str) -> list[dict]:
        """Fetch the localizations of a CPP version.

        ``GET /v1/appCustomProductPageVersions/{version_id}``
        ``/appCustomProductPageLocalizations``

        Returns:
            List of JSON:API resource objects with id and
            attributes.{locale, promotionalText}.
        """
        return await self.client._get_all_pages(
            f"/appCustomProductPageVersions/{version_id}"
            "/appCustomProductPageLocalizations",
            params={
                "fields[appCustomProductPageLocalizations]":
                    "locale,promotionalText",
                "limit": 200,
            },
        )

    async def update_localization(
        self, localization_id: str, promotional_text: str
    ) -> dict:
        """Write a localization's promotional text.

        ``PATCH /v1/appCustomProductPageLocalizations/{localization_id}``
        """
        body = {
            "data": {
                "type": _CPP_LOCALIZATION_TYPE,
                "id": localization_id,
                "attributes": {"promotionalText": promotional_text},
            }
        }
        response = await self.client._patch(
            f"/{_CPP_LOCALIZATION_TYPE}/{localization_id}", json=body
        )
        return response.get("data", {})

    # ------------------------------------------------------------------
    # Search keywords (appKeywords linkages)
    # ------------------------------------------------------------------

    async def list_search_keyword_ids(self, localization_id: str) -> list[str]:
        """``GET /v1/appCustomProductPageLocalizations/{id}/relationships/searchKeywords``"""
        linkages = await self.client._get_all_pages(
            _search_keywords_path(localization_id), params={"limit": 200}
        )
        return [linkage["id"] for linkage in linkages]

    async def list_app_keyword_ids(self, asc_app_id: str, locale: str) -> list[str]:
        """The ``appKeywords`` Apple offers the app for ``locale``.

        ``GET /v1/apps/{id}/searchKeywords?filter[locale]=…``
        """
        keywords = await self.client._get_all_pages(
            f"/apps/{asc_app_id}/{_SEARCH_KEYWORDS}",
            params={"filter[locale]": locale, "filter[platform]": "IOS", "limit": 200},
        )
        return [keyword["id"] for keyword in keywords]

    async def link_search_keywords(
        self, localization_id: str, add: list[str], remove: list[str]
    ) -> None:
        """``POST`` then ``DELETE`` the localization's ``searchKeywords`` linkages."""
        path = _search_keywords_path(localization_id)
        if add:
            await self.client._post(path, json=_keyword_linkages(add))
        if remove:
            await self.client._delete(path, json=_keyword_linkages(remove))

    async def find_or_create_localization_id(
        self, version_id: str, locale: str
    ) -> str:
        """Resolve (or create) the localization id for a locale under a version.

        Reuses an existing ``appCustomProductPageLocalizations`` whose
        ``locale`` matches, otherwise creates one via
        :meth:`create_localization`.

        Returns:
            The ``appCustomProductPageLocalizations`` id.
        """
        localizations = await self.list_localizations(version_id)
        for loc in localizations:
            if loc.get("attributes", {}).get("locale") == locale:
                return loc["id"]
        created = await self.create_localization(version_id, locale)
        return created["id"]

    # ------------------------------------------------------------------
    # Custom Product Pages — create + populate from an uploaded set
    # ------------------------------------------------------------------

    async def create_cpp_with_screenshots(
        self,
        asc_app_id: str,
        name: str,
        locale: str,
        display_type: str,
        files: list[tuple[str, bytes]],
    ) -> dict:
        """Create a Custom Product Page and populate it from uploaded files.

        End-to-end flow that turns a freshly-uploaded "after" screenshot set
        into a ready-to-use Custom Product Page:

        1. :meth:`create_cpp` — Apple auto-creates a draft version.
        2. :meth:`get_editable_version_id` — resolve that draft version id.
        3. :meth:`find_or_create_localization_id` — ensure a localization for
           ``locale`` exists under the draft version.
        4. :meth:`upload_screenshot_to_cpp` per file — find-or-create the
           ``appScreenshotSet`` for ``display_type`` and run the 3-step
           reserve -> PUT -> commit upload.

        Args:
            asc_app_id: The App Store Connect app id.
            name: The Custom Product Page name (Apple's 100-char limit).
            locale: The App Store locale, e.g. ``en-US``.
            display_type: Apple's ``screenshotDisplayType`` (device family).
            files: Ordered ``(file_name, file_bytes)`` tuples to upload.

        Returns:
            ``{"cpp_id", "name", "uploaded_count"}``.
        """
        cpp = await self.create_cpp(asc_app_id, name, locale=locale, visible=True)
        cpp_id = cpp["id"]

        # If any step after the create fails the page is left empty or
        # half-populated (and could still be attached to an ASA ad group), so
        # best-effort delete the freshly-created CPP before surfacing the error.
        uploaded_count = 0
        try:
            version_id = await self.get_editable_version_id(cpp_id)
            localization_id = await self.find_or_create_localization_id(
                version_id, locale
            )
            for file_name, file_bytes in files:
                await self.upload_screenshot_to_cpp(
                    localization_id, display_type, file_bytes, file_name
                )
                uploaded_count += 1
        except Exception:
            try:
                await self.delete_cpp(cpp_id)
            except Exception:
                logger.warning(
                    "Failed to clean up partial CPP %s after upload error",
                    cpp_id,
                )
            raise

        return {
            "cpp_id": cpp_id,
            "name": cpp.get("attributes", {}).get("name", name),
            "uploaded_count": uploaded_count,
        }

    # ------------------------------------------------------------------
    # Screenshots
    # ------------------------------------------------------------------

    async def get_cpp_screenshots(self, localization_id: str) -> list[dict]:
        """Fetch the screenshot sets (+ assets) for a CPP localization.

        ``GET /v1/appCustomProductPageLocalizations/{localization_id}``
        ``/appScreenshotSets?include=appScreenshots``

        Returns:
            List of shaped dicts, one per set::

                {
                    "id": <set id>,
                    "display_type": <screenshotDisplayType>,
                    "screenshots": [
                        {"id", "file_name", "display_type", "source_url"},
                        ...
                    ],
                }
        """
        return await shots.fetch_screenshot_sets(
            self.client,
            f"/{_CPP_LOCALIZATION_TYPE}/{localization_id}/appScreenshotSets",
        )

    async def get_default_screenshots(
        self, version_localization_id: str
    ) -> list[dict]:
        """Fetch the screenshot sets (+ assets) for a DEFAULT page localization.

        ``GET /v1/appStoreVersionLocalizations/{version_localization_id}``
        ``/appScreenshotSets?include=appScreenshots``

        Same shape as :meth:`get_cpp_screenshots`; the default (live) page's
        screenshots are the "old" side of the old-vs-new comparison.
        """
        return await shots.fetch_screenshot_sets(
            self.client,
            f"/appStoreVersionLocalizations/{version_localization_id}"
            "/appScreenshotSets",
        )

    # ``_build_source_url`` remains a static method on the service for the
    # existing call sites (``app/mcp/tools/cpp.py`` and the test suite); it
    # delegates to the shared implementation.
    _build_source_url = staticmethod(shots.build_source_url)

    # ------------------------------------------------------------------
    # Default (live) page resolution — for the old-vs-new comparison
    # ------------------------------------------------------------------

    async def get_default_version_localization_id(
        self, asc_app_id: str, locale: str
    ) -> str | None:
        """Resolve the DEFAULT (live) page's localization id for a locale.

        Walks ``apps/{id}/appStoreVersions`` (preferring a live
        ``READY_FOR_SALE`` version, falling back to the most recent
        version) then its ``appStoreVersionLocalizations`` to find the one
        whose ``locale`` matches. Returns the
        ``appStoreVersionLocalizations`` id consumed by
        :meth:`get_default_screenshots`, or ``None`` when no matching
        version/locale exists.
        """
        versions = await self.client._get_all_pages(
            f"/apps/{asc_app_id}/appStoreVersions",
            params={
                "fields[appStoreVersions]": "appStoreState,versionString",
                "limit": 200,
            },
        )
        if not versions:
            return None

        live = [
            v
            for v in versions
            if v.get("attributes", {}).get("appStoreState") == "READY_FOR_SALE"
        ]
        version = (live or versions)[0]
        version_id = version["id"]

        localizations = await self.client._get_all_pages(
            f"/appStoreVersions/{version_id}/appStoreVersionLocalizations",
            params={
                "fields[appStoreVersionLocalizations]": "locale",
                "limit": 200,
            },
        )
        for loc in localizations:
            if loc.get("attributes", {}).get("locale") == locale:
                return loc["id"]
        return None

    async def get_cpp_localization_id(
        self, cpp_id: str, locale: str
    ) -> str | None:
        """Resolve a CPP's localization id for a locale.

        Walks the CPP's versions (newest first) then their localizations
        to find the one whose ``locale`` matches. Returns the
        ``appCustomProductPageLocalizations`` id consumed by
        :meth:`get_cpp_screenshots`, or ``None`` when no matching
        version/locale exists.
        """
        versions = await self.list_versions(cpp_id)
        for version in versions:
            localizations = await self.list_localizations(version["id"])
            for loc in localizations:
                if loc.get("attributes", {}).get("locale") == locale:
                    return loc["id"]
        return None

    # ------------------------------------------------------------------
    # Screenshot upload (3-step reserve -> PUT -> commit)
    # ------------------------------------------------------------------

    async def upload_screenshot_to_cpp(
        self,
        localization_id: str,
        display_type: str,
        file_bytes: bytes,
        file_name: str,
    ) -> dict:
        """Upload a marketing screenshot to a CPP localization (3-step flow).

        Delegates to :func:`app.services.asc.screenshots.upload_screenshot_to_localization`
        with the CPP localization type + set relationship — the reserve -> PUT
        -> commit upload itself is shared with PPO treatment localizations.

        Args:
            localization_id: An ``appCustomProductPageLocalizations`` id.
            display_type: Apple's ``screenshotDisplayType`` (e.g.
                ``APP_IPHONE_67``) identifying the device family.
            file_bytes: The raw screenshot bytes.
            file_name: The file name to register with Apple.

        Returns:
            The committed ``appScreenshots`` resource dict.
        """
        return await shots.upload_screenshot_to_localization(
            self.client,
            _CPP_LOCALIZATION_TYPE,
            localization_id,
            _CPP_SET_RELATIONSHIP,
            display_type,
            file_bytes,
            file_name,
        )


class CPPSource(shots.LocalizationAssetService):
    """A Custom Product Page as a localization source for the shared sync."""

    localization_type = _CPP_LOCALIZATION_TYPE
    set_relationship = _CPP_SET_RELATIONSHIP

    def __init__(self, client: ASCClient) -> None:
        super().__init__(client)
        self.cpp = ASCCustomProductPageService(client)

    async def localizations_by_locale(self, version_id: str) -> dict[str, str]:
        return shots.locales_of(await self.cpp.list_localizations(version_id))

    async def ensure_localization(self, version_id: str, locale: str) -> str:
        return await self.cpp.find_or_create_localization_id(version_id, locale)


class CPPScreenshotService(CPPSource, shots.LocalizationScreenshotService):
    """A Custom Product Page's screenshots."""
