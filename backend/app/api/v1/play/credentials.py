import logging
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import StringConstraints
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import encrypt_value, get_current_user
from app.db.delete import delete_with_dependents
from app.db.session import get_session
from app.models.app import App
from app.models.play import PlayCredential
from app.schemas.credential import CredentialTestResponse
from app.schemas.play import PlayCredentialResponse
from app.services.play.apps import fetch_play_apps
from app.services.play.client import parse_service_account_key
from app.services.play.errors import (
    PlayAPIError,
    PlayKeyInvalidError,
    play_error_detail,
)

logger = logging.getLogger(__name__)
router = APIRouter()

MAX_KEY_FILE_BYTES = 64 * 1024
MAX_NAME_LENGTH = 255
CredentialNameForm = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_NAME_LENGTH),
    Form(),
]


def _to_response(credential: PlayCredential, apps_count: int = 0) -> PlayCredentialResponse:
    return PlayCredentialResponse(
        id=credential.id,
        name=credential.name,
        client_email=credential.client_email,
        created_at=credential.created_at,
        apps_count=apps_count,
    )


async def get_owned_play_credential(
    credential_id: int, user_id: int, session: AsyncSession,
) -> PlayCredential:
    credential = await session.scalar(
        select(PlayCredential).where(
            PlayCredential.id == credential_id, PlayCredential.user_id == user_id,
        )
    )
    if credential is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Credential not found",
        )
    return credential


@router.post("", response_model=PlayCredentialResponse, status_code=status.HTTP_201_CREATED)
async def create_play_credential(
    name: CredentialNameForm,
    key_file: UploadFile = File(...),
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> PlayCredentialResponse:
    content = await key_file.read(MAX_KEY_FILE_BYTES + 1)
    if len(content) > MAX_KEY_FILE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="The key file is too large.",
        )
    try:
        key = parse_service_account_key(content)
    except PlayKeyInvalidError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc),
        ) from exc
    credential = PlayCredential(
        user_id=int(current_user["user_id"]),
        name=name,
        client_email=key.client_email,
        private_key_id=key.private_key_id,
        private_key_encrypted=encrypt_value(key.private_key),
    )
    session.add(credential)
    await session.flush()
    logger.info("Play credential created: id=%s user_id=%s", credential.id, credential.user_id)
    return _to_response(credential)


@router.get("", response_model=list[PlayCredentialResponse])
async def list_play_credentials(
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[PlayCredentialResponse]:
    result = await session.execute(
        select(PlayCredential, func.count(App.id))
        .outerjoin(App, App.play_credential_id == PlayCredential.id)
        .where(PlayCredential.user_id == int(current_user["user_id"]))
        .group_by(PlayCredential.id)
        .order_by(PlayCredential.id)
    )
    return [_to_response(credential, count) for credential, count in result.all()]


@router.delete("/{credential_id}")
async def delete_play_credential(
    credential_id: int,
    confirm_app_count: int | None = None,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    """Delete a key and its apps, with everything hanging off them.

    ``confirm_app_count`` must equal the number of bound apps. A key without apps
    needs no confirmation.
    """
    credential = await get_owned_play_credential(
        credential_id, int(current_user["user_id"]), session,
    )
    app_count = await session.scalar(
        select(func.count()).select_from(App).where(App.play_credential_id == credential.id)
    )
    if (confirm_app_count or 0) != app_count:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Deleting this credential also removes {app_count} app(s) and their "
                f"change history. Re-send with ?confirm_app_count={app_count} to confirm."
            ),
        )
    await delete_with_dependents(
        session, PlayCredential.__table__, PlayCredential.id == credential_id,
    )
    logger.info("Play credential deleted: id=%s cascaded_apps=%s", credential_id, app_count)
    return {"detail": f"Credential deleted, along with {app_count} app(s)"}


@router.post("/{credential_id}/test", response_model=CredentialTestResponse)
async def test_play_credential(
    credential_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CredentialTestResponse:
    credential = await get_owned_play_credential(
        credential_id, int(current_user["user_id"]), session,
    )
    try:
        apps = await fetch_play_apps(credential)
    except PlayKeyInvalidError as exc:
        return CredentialTestResponse(success=False, message=str(exc))
    except PlayAPIError as exc:
        logger.warning("Play credential test failed id=%s: %s", credential_id, exc.message)
        return CredentialTestResponse(success=False, message=play_error_detail(exc))
    return CredentialTestResponse(
        success=True,
        message=f"Connected successfully. Found {len(apps)} app(s).",
        apps_count=len(apps),
    )
