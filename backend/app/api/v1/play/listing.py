from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Path,
    Query,
    UploadFile,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1._deps import _get_verified_play_app, play_http_exception
from app.core.security import get_current_user
from app.db.session import get_session
from app.schemas.play_listing import (
    PLAY_LANGUAGE_PATTERN,
    PlayImagesReplaceResponse,
    PlayImagesResponse,
    PlayImageType,
    PlayListingResponse,
    PlayListingTranslateRequest,
    PlayListingTranslateResponse,
    PlayListingUpdateRequest,
    PlayListingUpdateResponse,
)
from app.services.metadata.translate import (
    TranslationQuotaExceededError,
    TranslatorUnavailableError,
)
from app.services.play import listing as play_listing
from app.services.play.errors import (
    PlayAPIError,
    PlayKeyInvalidError,
    PlayListingConflictError,
    PlayRequestInvalidError,
    PlayReviewInProgressError,
)

router = APIRouter()


@asynccontextmanager
async def _play_errors() -> AsyncIterator[None]:
    try:
        yield
    except PlayListingConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    except PlayRequestInvalidError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except PlayKeyInvalidError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    except PlayReviewInProgressError as exc:
        raise HTTPException(status_code=exc.STATUS, detail=exc.message) from exc
    except PlayAPIError as exc:
        raise play_http_exception(exc) from exc


@router.get("/{app_id}/listing", response_model=PlayListingResponse)
async def get_listing(
    app_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> PlayListingResponse:
    app = await _get_verified_play_app(app_id, int(current_user["user_id"]), session)
    async with _play_errors():
        return await play_listing.get_listing(session, app)


@router.put("/{app_id}/listing", response_model=PlayListingUpdateResponse)
async def update_listing(
    app_id: int,
    body: PlayListingUpdateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> PlayListingUpdateResponse:
    user_id = int(current_user["user_id"])
    app = await _get_verified_play_app(app_id, user_id, session)
    async with _play_errors():
        return await play_listing.update_listing(session, app, user_id, body)


@router.post("/{app_id}/listing/translate", response_model=PlayListingTranslateResponse)
async def translate_listing(
    app_id: int,
    body: PlayListingTranslateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> PlayListingTranslateResponse:
    app = await _get_verified_play_app(app_id, int(current_user["user_id"]), session)
    try:
        text = await play_listing.translate_listing_field(session, app.id, body)
    except play_listing.TranslatorNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except TranslationQuotaExceededError as exc:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=str(exc),
        ) from exc
    except TranslatorUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=play_listing.TRANSLATION_FAILED_DETAIL,
        ) from exc
    return PlayListingTranslateResponse(text=text)


@router.get("/{app_id}/images", response_model=PlayImagesResponse)
async def list_images(
    app_id: int,
    language: str = Query(pattern=PLAY_LANGUAGE_PATTERN),
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> PlayImagesResponse:
    app = await _get_verified_play_app(app_id, int(current_user["user_id"]), session)
    async with _play_errors():
        return await play_listing.list_images(session, app, language)


@router.put(
    "/{app_id}/images/{language}/{image_type}", response_model=PlayImagesReplaceResponse
)
async def replace_images(
    app_id: int,
    image_type: PlayImageType,
    language: str = Path(pattern=PLAY_LANGUAGE_PATTERN),
    files: list[UploadFile] = File(...),
    send_for_review: bool = Form(True),
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> PlayImagesReplaceResponse:
    user_id = int(current_user["user_id"])
    app = await _get_verified_play_app(app_id, user_id, session)
    async with _play_errors():
        play_listing.check_image_count(image_type, len(files))
        payloads = [
            await upload.read(play_listing.MAX_PLAY_IMAGE_BYTES + 1) for upload in files
        ]
        prepared = play_listing.prepare_images(image_type, payloads)
        return await play_listing.replace_images(
            session,
            app,
            user_id,
            language,
            image_type,
            prepared,
            send_for_review=send_for_review,
        )
