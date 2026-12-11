"""Google Play store listing and images, shared by REST and MCP.

Every read and write goes through an edit (insert, change, commit or delete).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Final

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.app import App
from app.models.play import PlayChange, PlayCredential
from app.schemas.play_listing import (
    PLAY_IMAGE_TYPES,
    PlayImage,
    PlayImagesReplaceResponse,
    PlayImagesResponse,
    PlayListing,
    PlayListingResponse,
    PlayListingText,
    PlayListingTranslateRequest,
    PlayListingUpdateRequest,
    PlayListingUpdateResponse,
)
from app.services.metadata.translate import build_translator, translate_with_cache
from app.services.play.client import PUBLISHER_API_URL, PUBLISHER_UPLOAD_URL, PlayClient
from app.services.play.errors import (
    PlayAPIError,
    PlayListingConflictError,
    PlayNetworkError,
    PlayRequestInvalidError,
    PlayReviewInProgressError,
    play_error_detail,
)

logger = logging.getLogger(__name__)

CHANGES_IN_REVIEW_BEHAVIOR: Final = "ERROR_IF_IN_REVIEW"
CHANGE_KIND_LISTING: Final = "listing"
CHANGE_KIND_IMAGES: Final = "images"
_MEGABYTE = 1024 * 1024
MAX_PLAY_IMAGE_BYTES: Final = 15 * _MEGABYTE
SINGLE_IMAGE_TYPES: Final = frozenset({"icon", "featureGraphic", "tvBanner"})
MAX_SCREENSHOTS_PER_TYPE: Final = 8
MAX_CHANGE_TARGET_LENGTH: Final = 255
TRANSLATION_NOT_CONFIGURED_DETAIL: Final = (
    "AI translation not configured. Set OPENROUTER_API_KEY or ANTHROPIC_API_KEY."
)
TRANSLATION_FAILED_DETAIL: Final = "All translation providers failed. Try again later."
_IN_REVIEW_MARKER = "in review"
_IMAGE_SIGNATURES: Final = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
)
_TEXT_FIELDS: Final = {
    "title": "title",
    "short_description": "shortDescription",
    "full_description": "fullDescription",
    "video": "video",
}

# ponytail: in-process lock, one worker; move to a DB lock if we run several
_edit_locks: dict[int, asyncio.Lock] = {}


class TranslatorNotConfiguredError(Exception):
    pass


@dataclass
class Edit:
    id: str
    discarded: bool = False
    result: dict[str, Any] = field(default_factory=dict)

    def discard(self) -> None:
        self.discarded = True


def _edits_url(package: str, base: str = PUBLISHER_API_URL) -> str:
    return f"{base}/applications/{package}/edits"


async def _delete_edit_quietly(client: PlayClient, package: str, edit_id: str) -> None:
    try:
        await client.request("DELETE", f"{_edits_url(package)}/{edit_id}")
    except PlayAPIError as exc:
        # An abandoned edit is harmless: the next insert invalidates it.
        logger.warning(
            "Play edit delete failed package=%s edit=%s: %s",
            package,
            edit_id,
            exc.message,
        )


async def _commit_edit(
    client: PlayClient,
    package: str,
    edit_id: str,
    *,
    send_for_review: bool,
) -> dict[str, Any]:
    try:
        return await client.request(
            "POST",
            f"{_edits_url(package)}/{edit_id}:commit",
            params={
                "changesInReviewBehavior": CHANGES_IN_REVIEW_BEHAVIOR,
                "changesNotSentForReview": not send_for_review,
            },
        )
    except PlayAPIError as exc:
        if (
            not isinstance(exc, PlayNetworkError)
            and 400 <= exc.status_code < 500
            and _IN_REVIEW_MARKER in exc.message.lower()
        ):
            raise PlayReviewInProgressError() from exc
        raise


@asynccontextmanager
async def edit_session(
    client: PlayClient,
    package: str,
    *,
    send_for_review: bool,
) -> AsyncIterator[Edit]:
    """Insert an edit; commit it on success, delete it on any error or when discarded.

    Commit sends ``ERROR_IF_IN_REVIEW`` because Google's default cancels a review
    that is already running.
    """
    created = await client.request("POST", _edits_url(package))
    edit_id = created.get("id")
    if not isinstance(edit_id, str) or not edit_id:
        raise PlayAPIError(httpx.codes.BAD_GATEWAY, None)
    edit = Edit(id=edit_id)
    try:
        yield edit
        if not edit.discarded:
            edit.result = await _commit_edit(
                client,
                package,
                edit_id,
                send_for_review=send_for_review,
            )
    except BaseException:
        await _delete_edit_quietly(client, package, edit_id)
        raise
    if edit.discarded:
        await _delete_edit_quietly(client, package, edit_id)


@asynccontextmanager
async def read_edit(client: PlayClient, package: str) -> AsyncIterator[Edit]:
    async with edit_session(client, package, send_for_review=False) as edit:
        edit.discard()
        yield edit


@asynccontextmanager
async def _locked_client(session: AsyncSession, app: App) -> AsyncIterator[PlayClient]:
    """The app's client, holding its service account's edit lock.

    Google keeps one open edit per service account and a new insert invalidates
    the old one, so a page load must not run while a publish is in flight.
    """
    credential = await session.get(PlayCredential, app.play_credential_id)
    if credential is None:
        raise PlayRequestInvalidError("The Google Play key for this app is gone.")
    lock = _edit_locks.setdefault(credential.id, asyncio.Lock())
    async with lock, PlayClient.from_credential(credential) as client:
        yield client


@dataclass
class _Publication:
    session: AsyncSession
    client: PlayClient
    edit: Edit
    change: PlayChange | None = None

    async def record(self, change: PlayChange) -> None:
        """Save the audit row before the first Google write, so old values always survive."""
        self.session.add(change)
        await self.session.commit()
        self.change = change


@asynccontextmanager
async def _publish(
    session: AsyncSession,
    app: App,
    *,
    send_for_review: bool,
) -> AsyncIterator[_Publication]:
    """An edit that commits on exit, with its ``PlayChange`` audit row.

    The body calls ``record`` before it writes; the row then carries the commit
    result, or the error of a failed write.
    """
    publication: _Publication | None = None
    try:
        async with (
            _locked_client(session, app) as client,
            edit_session(
                client,
                app.bundle_id,
                send_for_review=send_for_review,
            ) as edit,
        ):
            publication = _Publication(session, client, edit)
            yield publication
        await _store_result(session, publication.change, {"committed": edit.result})
    except PlayAPIError as exc:
        change = publication.change if publication else None
        await _store_result(session, change, {"error": play_error_detail(exc)})
        raise


def _response_items(body: dict[str, Any], key: str) -> list[dict[str, Any]]:
    items = body.get(key) or []
    if not isinstance(items, list):
        raise PlayAPIError(httpx.codes.BAD_GATEWAY, None)
    return [item for item in items if isinstance(item, dict)]


def _from_google(listing: dict[str, Any]) -> PlayListing:
    return PlayListing(
        language=listing.get("language", ""),
        **{ours: listing.get(theirs) or "" for ours, theirs in _TEXT_FIELDS.items()},
    )


def _to_google(language: str, text: PlayListingText) -> dict[str, Any]:
    values = text.model_dump()
    return {
        "language": language,
        **{theirs: values[ours] or "" for ours, theirs in _TEXT_FIELDS.items()},
    }


def _normalized(text: PlayListingText | None) -> tuple[str, ...] | None:
    if text is None:
        return None
    values = text.model_dump()
    return tuple(values[name] or "" for name in _TEXT_FIELDS)


async def _read_listings(
    client: PlayClient,
    package: str,
    edit_id: str,
) -> tuple[str | None, dict[str, PlayListing]]:
    base = f"{_edits_url(package)}/{edit_id}"
    details, body = await asyncio.gather(
        client.request("GET", f"{base}/details"),
        client.request("GET", f"{base}/listings"),
    )
    parsed = (_from_google(listing) for listing in _response_items(body, "listings"))
    return details.get("defaultLanguage"), {
        listing.language: listing for listing in parsed if listing.language
    }


async def _store_result(
    session: AsyncSession,
    change: PlayChange | None,
    result: dict[str, Any],
) -> None:
    if change is None:
        return
    change.result = result
    await session.commit()


async def get_listing(session: AsyncSession, app: App) -> PlayListingResponse:
    async with (
        _locked_client(session, app) as client,
        read_edit(client, app.bundle_id) as edit,
    ):
        default_language, listings = await _read_listings(
            client, app.bundle_id, edit.id
        )
    return PlayListingResponse(
        default_language=default_language,
        listings=sorted(listings.values(), key=lambda listing: listing.language),
    )


async def update_listing(
    session: AsyncSession,
    app: App,
    user_id: int,
    request: PlayListingUpdateRequest,
) -> PlayListingUpdateResponse:
    """Publish every locale in one commit, after checking none changed since it was loaded.

    Raises :class:`PlayListingConflictError` when a live locale differs from
    ``before``, or ``before`` is null for a locale that already exists.
    """
    package = app.bundle_id
    async with _publish(
        session, app, send_for_review=request.send_for_review
    ) as publication:
        client, edit = publication.client, publication.edit
        _, live = await _read_listings(client, package, edit.id)
        conflicts = [
            item.language
            for item in request.changes
            if _normalized(item.before) != _normalized(live.get(item.language))
        ]
        if conflicts:
            raise PlayListingConflictError(conflicts)
        changed = [
            item
            for item in request.changes
            if _normalized(item.after) != _normalized(item.before)
        ]
        if not changed:
            edit.discard()
            return PlayListingUpdateResponse(languages=[], sent_for_review=False)
        await publication.record(PlayChange(
            user_id=user_id,
            app_id=app.id,
            kind=CHANGE_KIND_LISTING,
            target=",".join(item.language for item in changed)[
                :MAX_CHANGE_TARGET_LENGTH
            ],
            before={
                item.language: item.before.model_dump() if item.before else None
                for item in changed
            },
            after={item.language: item.after.model_dump() for item in changed},
        ))
        for item in changed:
            await client.request(
                "PUT",
                f"{_edits_url(package)}/{edit.id}/listings/{item.language}",
                json=_to_google(item.language, item.after),
            )
    languages = [item.language for item in changed]
    logger.info("Play listing published app_id=%s languages=%s", app.id, languages)
    return PlayListingUpdateResponse(
        languages=languages, sent_for_review=request.send_for_review
    )


def _images_url(
    package: str,
    edit_id: str,
    language: str,
    image_type: str,
    base: str = PUBLISHER_API_URL,
) -> str:
    return f"{_edits_url(package, base)}/{edit_id}/listings/{language}/{image_type}"


def _parse_image(image: dict[str, Any]) -> PlayImage:
    return PlayImage(
        id=str(image.get("id", "")),
        url=str(image.get("url", "")),
        sha256=str(image.get("sha256", "")),
    )


async def _read_images(
    client: PlayClient,
    package: str,
    edit_id: str,
    language: str,
    image_type: str,
) -> list[PlayImage]:
    body = await client.request(
        "GET", _images_url(package, edit_id, language, image_type)
    )
    return [_parse_image(image) for image in _response_items(body, "images")]


async def list_images(
    session: AsyncSession, app: App, language: str
) -> PlayImagesResponse:
    package = app.bundle_id
    async with (
        _locked_client(session, app) as client,
        read_edit(client, package) as edit,
    ):
        sets = await asyncio.gather(
            *(
                _read_images(client, package, edit.id, language, image_type)
                for image_type in PLAY_IMAGE_TYPES
            )
        )
    return PlayImagesResponse(
        language=language, images=dict(zip(PLAY_IMAGE_TYPES, sets))
    )


@dataclass(frozen=True)
class ImageFile:
    content: bytes
    content_type: str
    sha256: str


def check_image_count(image_type: str, count: int) -> None:
    """Raises :class:`PlayRequestInvalidError`; called before any upload is buffered."""
    limit = 1 if image_type in SINGLE_IMAGE_TYPES else MAX_SCREENSHOTS_PER_TYPE
    if not 1 <= count <= limit:
        raise PlayRequestInvalidError(f"{image_type} takes 1 to {limit} image(s).")


def prepare_images(image_type: str, payloads: Sequence[bytes]) -> list[ImageFile]:
    """Validate uploads before any edit is opened. Raises :class:`PlayRequestInvalidError`."""
    check_image_count(image_type, len(payloads))
    files: list[ImageFile] = []
    for position, content in enumerate(payloads, start=1):
        if len(content) > MAX_PLAY_IMAGE_BYTES:
            raise PlayRequestInvalidError(
                f"Image {position} is larger than {MAX_PLAY_IMAGE_BYTES // _MEGABYTE} MB."
            )
        content_type = next(
            (
                kind
                for signature, kind in _IMAGE_SIGNATURES
                if content.startswith(signature)
            ),
            None,
        )
        if content_type is None:
            raise PlayRequestInvalidError(
                f"Image {position} is not a PNG or JPEG file."
            )
        files.append(
            ImageFile(content, content_type, hashlib.sha256(content).hexdigest())
        )
    return files


async def replace_images(
    session: AsyncSession,
    app: App,
    user_id: int,
    language: str,
    image_type: str,
    files: Sequence[ImageFile],
    *,
    send_for_review: bool,
) -> PlayImagesReplaceResponse:
    """Replace one image set. Nothing is committed when the files match the live set."""
    package = app.bundle_id
    new_hashes = [file.sha256 for file in files]
    async with _publish(session, app, send_for_review=send_for_review) as publication:
        client, edit = publication.client, publication.edit
        live = await _read_images(client, package, edit.id, language, image_type)
        if [image.sha256 for image in live] == new_hashes:
            edit.discard()
            return PlayImagesReplaceResponse(uploaded=0, skipped=True)
        await publication.record(PlayChange(
            user_id=user_id,
            app_id=app.id,
            kind=CHANGE_KIND_IMAGES,
            target=f"{language}/{image_type}",
            before={"images": [image.model_dump() for image in live]},
            after={"sha256": new_hashes},
        ))
        await client.request(
            "DELETE", _images_url(package, edit.id, language, image_type)
        )
        upload_url = _images_url(
            package,
            edit.id,
            language,
            image_type,
            base=PUBLISHER_UPLOAD_URL,
        )
        for file in files:
            await client.upload(upload_url, file.content, file.content_type)
    logger.info(
        "Play images replaced app_id=%s language=%s type=%s count=%s",
        app.id,
        language,
        image_type,
        len(files),
    )
    return PlayImagesReplaceResponse(uploaded=len(files), skipped=False)


async def translate_listing_field(
    session: AsyncSession,
    app_id: int,
    request: PlayListingTranslateRequest,
) -> str:
    """Suggestion only; never written to Google. Same cache and monthly cap as Apple.

    Raises :class:`TranslatorNotConfiguredError`, ``TranslationQuotaExceededError``
    or ``TranslatorUnavailableError``.
    """
    translator = build_translator(settings)
    if translator is None:
        raise TranslatorNotConfiguredError(TRANSLATION_NOT_CONFIGURED_DETAIL)
    text, _ = await translate_with_cache(
        translator,
        session,
        app_id,
        request.text,
        request.source_language,
        request.target_language,
        request.field_kind,
    )
    return text
