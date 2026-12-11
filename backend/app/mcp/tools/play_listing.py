"""MCP tools for the Google Play store listing and images (spec 031)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from fastmcp.exceptions import ToolError
from pydantic import ValidationError

from app.mcp.context import get_user_id, resolve_play_app, session_scope
from app.mcp.server import mcp
from app.schemas.play_listing import (
    PlayImagesReplaceResponse,
    PlayImagesResponse,
    PlayImageType,
    PlayLanguage,
    PlayListingChange,
    PlayListingResponse,
    PlayListingTranslateRequest,
    PlayListingTranslateResponse,
    PlayListingUpdateRequest,
    PlayListingUpdateResponse,
    PlayTranslateFieldKind,
)
from app.schemas.screenshots import decode_screenshot_payload
from app.services.metadata.translate import (
    TranslationQuotaExceededError,
    TranslatorUnavailableError,
)
from app.services.play import listing as play_listing
from app.services.play.errors import (
    PlayKeyInvalidError,
    PlayListingConflictError,
    PlayRequestInvalidError,
)


@contextmanager
def _local_errors() -> Iterator[None]:
    """Local guard failures as tool errors; Google's go through ``AscErrorMiddleware``."""
    try:
        yield
    except (
        PlayListingConflictError,
        PlayRequestInvalidError,
        PlayKeyInvalidError,
    ) as exc:
        raise ToolError(str(exc)) from exc


@mcp.tool(name="play_listing_get")
async def play_listing_get(app_id: int) -> PlayListingResponse:
    """Read the live Google Play listing (title, short and full description, video) per language."""
    async with session_scope() as session:
        app = await resolve_play_app(app_id, session)
        with _local_errors():
            return await play_listing.get_listing(session, app)


@mcp.tool(name="play_listing_translate")
async def play_listing_translate(
    app_id: int,
    text: str,
    source_language: PlayLanguage,
    target_language: PlayLanguage,
    field_kind: PlayTranslateFieldKind,
) -> PlayListingTranslateResponse:
    """Suggest a translation of one Play listing field. Nothing is written to Google.

    Counts against the app's monthly AI translation cap, shared with App Store translation.
    """
    try:
        request = PlayListingTranslateRequest(
            text=text,
            source_language=source_language,
            target_language=target_language,
            field_kind=field_kind,
        )
    except ValidationError as exc:
        raise ToolError(str(exc)) from exc
    async with session_scope() as session:
        app = await resolve_play_app(app_id, session)
        try:
            translated = await play_listing.translate_listing_field(
                session, app.id, request
            )
        except (
            play_listing.TranslatorNotConfiguredError,
            TranslationQuotaExceededError,
        ) as exc:
            raise ToolError(str(exc)) from exc
        except TranslatorUnavailableError as exc:
            raise ToolError(play_listing.TRANSLATION_FAILED_DETAIL) from exc
    return PlayListingTranslateResponse(text=translated)


@mcp.tool(name="play_listing_update")
async def play_listing_update(
    app_id: int,
    changes: list[PlayListingChange],
    send_for_review: bool = True,
) -> PlayListingUpdateResponse:
    """Publish listing text for several languages in one Google Play commit.

    Each change carries ``before`` (the live values it was edited from, from
    ``play_listing_get``; null for a new language) and ``after``. If any live
    language differs from its ``before``, nothing is written. Limits: title 30,
    short description 80, full description 4000 characters.

    The changes go to Google review unless ``send_for_review`` is false, which
    holds them in Play Console. Other pending Play Console changes may be
    submitted with them.
    """
    try:
        request = PlayListingUpdateRequest(
            changes=changes, send_for_review=send_for_review
        )
    except ValidationError as exc:
        raise ToolError(str(exc)) from exc
    async with session_scope() as session:
        app = await resolve_play_app(app_id, session)
        with _local_errors():
            return await play_listing.update_listing(
                session, app, get_user_id(), request
            )


@mcp.tool(name="play_images_list")
async def play_images_list(app_id: int, language: PlayLanguage) -> PlayImagesResponse:
    """List the live Google Play images of one language, for every image type."""
    async with session_scope() as session:
        app = await resolve_play_app(app_id, session)
        with _local_errors():
            return await play_listing.list_images(session, app, language)


@mcp.tool(name="play_images_replace")
async def play_images_replace(
    app_id: int,
    language: PlayLanguage,
    image_type: PlayImageType,
    files_base64: list[str],
    send_for_review: bool = True,
) -> PlayImagesReplaceResponse:
    """Replace one Google Play image set with the given PNG/JPEG files, in order.

    Each file is base64-encoded, at most 15 MB. When the files match the live set
    (by sha256, in order) nothing is committed and ``skipped`` is true.

    The replaced images are deleted at Google and cannot be restored from here.
    The change goes to Google review unless ``send_for_review`` is false, which
    holds it in Play Console.
    """
    with _local_errors():
        play_listing.check_image_count(image_type, len(files_base64))
    try:
        payloads = [
            decode_screenshot_payload(
                encoded, max_bytes=play_listing.MAX_PLAY_IMAGE_BYTES
            )
            for encoded in files_base64
        ]
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    with _local_errors():
        prepared = play_listing.prepare_images(image_type, payloads)
    async with session_scope() as session:
        app = await resolve_play_app(app_id, session)
        with _local_errors():
            return await play_listing.replace_images(
                session,
                app,
                get_user_id(),
                language,
                image_type,
                prepared,
                send_for_review=send_for_review,
            )
