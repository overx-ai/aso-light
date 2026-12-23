import logging
from collections.abc import Sequence
from typing import Any

from cryptography.hazmat.primitives.serialization import load_pem_private_key
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import delete, func, select, update
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.security import encrypt_value, get_current_user
from app.db.delete import delete_with_dependents
from app.db.session import get_session
from app.models.analytics import AppAnalyticsDaily
from app.models.app import App
from app.models.credential import ASCCredential
from app.models.revenuecat_credential import RevenueCatCredential
from app.schemas.credential import CredentialResponse, CredentialTestResponse

logger = logging.getLogger(__name__)
router = APIRouter()


def _credential_to_response(credential: ASCCredential) -> CredentialResponse:
    return CredentialResponse(
        id=credential.id,
        name=credential.name,
        issuer_id=credential.issuer_id,
        key_id=credential.key_id,
        created_at=credential.created_at,
        apps_count=len(credential.apps) if "apps" not in sa_inspect(credential).unloaded else 0,
    )


def _validate_p8_upload(content: bytes) -> str:
    """Decode + parse a .p8 upload, returning the canonical PEM text.

    Raises HTTPException 400 with a user-actionable message on either UTF-8
    decode failure or PEM parse failure. Both are user-supplied-data errors;
    keeping the messages distinct helps users tell "wrong file format" from
    "right format, corrupt contents".
    """
    try:
        private_key_text = content.decode("utf-8").strip()
    except UnicodeDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid .p8 file: must be UTF-8 PEM text",
        ) from exc

    try:
        load_pem_private_key(private_key_text.encode("utf-8"), password=None)
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid .p8 file: not a parseable PEM-encoded private key",
        ) from exc

    return private_key_text


@router.post("", response_model=CredentialResponse, status_code=status.HTTP_201_CREATED)
async def create_credential(
    name: str = Form(...),
    issuer_id: str = Form(...),
    key_id: str = Form(...),
    private_key_file: UploadFile = File(...),
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CredentialResponse:
    private_key_text = _validate_p8_upload(await private_key_file.read())
    encrypted_key = encrypt_value(private_key_text)
    user_id = int(current_user["user_id"])

    credential = ASCCredential(
        user_id=user_id,
        name=name,
        issuer_id=issuer_id,
        key_id=key_id,
        private_key_encrypted=encrypted_key,
    )
    session.add(credential)
    await session.flush()

    logger.info("Credential created: id=%s user_id=%s", credential.id, user_id)
    return _credential_to_response(credential)


@router.get("", response_model=list[CredentialResponse])
async def list_credentials(
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[CredentialResponse]:
    user_id = int(current_user["user_id"])
    result = await session.execute(
        select(ASCCredential)
        .where(ASCCredential.user_id == user_id)
        .options(selectinload(ASCCredential.apps))
    )
    credentials = result.scalars().all()
    return [_credential_to_response(c) for c in credentials]


async def _move_analytics_of_rebound_apps(session: AsyncSession, credential_id: int) -> None:
    """Analytics rows keep the key that fetched them, also after the app moved to another key."""
    current_key = (
        select(App.credential_id).where(App.id == AppAnalyticsDaily.app_id).scalar_subquery()
    )
    rebound_apps = select(App.id).where(App.credential_id != credential_id)
    await session.execute(
        update(AppAnalyticsDaily)
        .where(
            AppAnalyticsDaily.credential_id == credential_id,
            AppAnalyticsDaily.app_id.in_(rebound_apps),
        )
        .values(credential_id=current_key)
        .execution_options(synchronize_session=False)
    )


async def _delete_unlinked_revenuecat_keys(
    session: AsyncSession, key_ids: Sequence[int | None], user_id: int,
) -> None:
    still_linked = select(App.id).where(App.revenuecat_credential_id == RevenueCatCredential.id)
    await session.execute(
        delete(RevenueCatCredential)
        .where(
            RevenueCatCredential.id.in_(key_ids),
            RevenueCatCredential.user_id == user_id,
            ~still_linked.exists(),
        )
        .execution_options(synchronize_session=False)
    )


@router.delete("/{credential_id}", status_code=status.HTTP_200_OK)
async def delete_credential(
    credential_id: int,
    confirm_app_count: int | None = None,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    """Delete a credential, every app bound to it, and everything hanging off those apps.

    That includes keyword trackings and their whole ranking history, competitors,
    subscription groups, IAPs and the apps' RevenueCat keys. Retiring a superseded key
    would silently take that history with it.

    ``confirm_app_count`` must therefore match the number of bound apps. Passing
    it is how the caller demonstrates it knows what it is about to destroy; a
    mismatch (or omission) returns 409 naming the count.

    This endpoint has no MCP tool, so it is out of reach of an agent; the guard
    exists so a hand-rolled curl cannot fire it blind either.
    """
    user_id = int(current_user["user_id"])
    result = await session.execute(
        select(ASCCredential).where(ASCCredential.id == credential_id)
    )
    credential = result.scalar_one_or_none()
    if credential is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Credential not found",
        )
    if credential.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to delete this credential",
        )

    app_count = await session.scalar(
        select(func.count()).select_from(App).where(App.credential_id == credential.id)
    )
    if confirm_app_count != app_count:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Deleting this credential also destroys {app_count} app(s) and "
                f"all their keyword tracking history, competitors, subscriptions "
                f"and IAPs. Re-send with ?confirm_app_count={app_count} to "
                f"confirm."
            ),
        )

    revenuecat_key_ids = (await session.scalars(
        select(App.revenuecat_credential_id).where(
            App.credential_id == credential_id, App.revenuecat_credential_id.is_not(None),
        )
    )).all()
    await _move_analytics_of_rebound_apps(session, credential_id)
    await delete_with_dependents(
        session, ASCCredential.__table__, ASCCredential.id == credential_id,
    )
    await _delete_unlinked_revenuecat_keys(session, revenuecat_key_ids, user_id)
    logger.info(
        "Credential deleted: id=%s user_id=%s cascaded_apps=%s",
        credential_id, user_id, app_count,
    )
    return {
        "detail": f"Credential deleted successfully, along with {app_count} app(s)"
    }


@router.post("/{credential_id}/test", response_model=CredentialTestResponse)
async def test_credential(
    credential_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> CredentialTestResponse:
    user_id = int(current_user["user_id"])
    result = await session.execute(
        select(ASCCredential).where(ASCCredential.id == credential_id)
    )
    credential = result.scalar_one_or_none()
    if credential is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Credential not found",
        )
    if credential.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this credential",
        )

    from app.services.asc.client import ASCClient
    from app.services.asc.apps import ASCAppsService
    from app.services.asc.errors import (
        ASCAPIError,
        CredentialDecryptError,
        asc_error_detail,
    )

    try:
        async with ASCClient.from_credential(credential) as client:
            apps_service = ASCAppsService(client)
            apps_data = await apps_service.list_apps()
            return CredentialTestResponse(
                success=True,
                message=f"Connected successfully. Found {len(apps_data)} app(s).",
                apps_count=len(apps_data),
            )
    except CredentialDecryptError as exc:
        # Corrupt or legacy row — surface the actionable "replace the key" message
        # instead of the generic "check your credentials".
        logger.warning("Credential decrypt failed for id=%s: %s", credential_id, exc)
        return CredentialTestResponse(
            success=False,
            message=str(exc),
        )
    except ASCAPIError as exc:
        logger.warning("ASC API error testing credential id=%s: %s", credential_id, exc.message)
        return CredentialTestResponse(
            success=False,
            message=asc_error_detail(exc),
        )
    except Exception:
        logger.exception("Failed to test credential id=%s", credential_id)
        return CredentialTestResponse(
            success=False,
            message="Failed to connect to App Store Connect. Check your credentials.",
        )
