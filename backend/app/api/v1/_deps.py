"""Shared FastAPI helpers for v1 routers.

These helpers centralize the ASC-ownership check so that every router that
operates on an :class:`App` enforces the same invariant:

    app.credential_id -> credential.user_id == current_user_id

Without this guard, a user could read or mutate another user's apps simply
by knowing the numeric primary key.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app import App
from app.models.credential import ASCCredential
from app.models.play import PlayCredential
from app.services.asa.errors import ASAAPIError, asa_error_detail
from app.services.asc.client import ASCClient
from app.services.asc.errors import (
    ASCAPIError,
    ASCNetworkError,
    CredentialDecryptError,
    asc_error_detail,
)
from app.services.keywords.itunes_search import ITunesSearchError
from app.services.play.errors import PlayAPIError, PlayNetworkError, play_error_detail
from app.services.revenuecat.errors import RevenueCatAPIError, RevenueCatResponseError

logger = logging.getLogger(__name__)

_PASSTHROUGH_STATUSES = frozenset({
    status.HTTP_400_BAD_REQUEST,
    status.HTTP_404_NOT_FOUND,
    status.HTTP_409_CONFLICT,
    status.HTTP_422_UNPROCESSABLE_CONTENT,
    status.HTTP_429_TOO_MANY_REQUESTS,
})


async def _get_verified_app(
    app_id: int,
    user_id: int,
    session: AsyncSession,
) -> App:
    """Load an App record and verify that it belongs to the current user.

    Verifies the chain ``app.credential_id -> credential.user_id == user_id``.

    Raises:
        HTTPException 404: if the app does not exist.
        HTTPException 403: if the app exists but is not owned by the user.
    """
    result = await session.execute(select(App).where(App.id == app_id))
    app = result.scalar_one_or_none()
    if app is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="App not found",
        )

    cred_result = await session.execute(
        select(ASCCredential.id).where(
            ASCCredential.id == app.credential_id,
            ASCCredential.user_id == user_id,
        )
    )
    if cred_result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this app",
        )

    return app


async def _get_asc_client_for_app(
    app: App,
    session: AsyncSession,
) -> ASCClient:
    """Build an :class:`ASCClient` from the credential that owns the given app.

    The .p8 private key stored on the credential is decrypted in memory by
    :meth:`ASCClient.from_credential` and is never persisted in cleartext.
    """
    result = await session.execute(
        select(ASCCredential).where(ASCCredential.id == app.credential_id)
    )
    credential = result.scalar_one_or_none()
    if credential is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Credential for app not found",
        )
    try:
        return ASCClient.from_credential(credential)
    except CredentialDecryptError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


def asc_http_exception(exc: ASCAPIError) -> HTTPException:
    """Map an Apple failure to the status our API answers with.

    Apple's 401/403 must never be forwarded as-is: the frontend reads our 401
    as an expired session and logs the user out, when the real fault is a
    revoked or expired .p8 key.
    """
    detail = asc_error_detail(exc)
    if isinstance(exc, ASCNetworkError) or exc.status_code in _PASSTHROUGH_STATUSES:
        return HTTPException(status_code=exc.status_code, detail=detail)
    return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail)


def asa_http_exception(exc: ASAAPIError) -> HTTPException:
    code = status.HTTP_504_GATEWAY_TIMEOUT if exc.status is None else status.HTTP_502_BAD_GATEWAY
    return HTTPException(status_code=code, detail=asa_error_detail(exc))


def revenuecat_http_exception(exc: RevenueCatAPIError) -> HTTPException:
    code = (
        exc.status_code if isinstance(exc, RevenueCatResponseError) else status.HTTP_502_BAD_GATEWAY
    )
    return HTTPException(status_code=code, detail=str(exc))


def itunes_http_exception(exc: ITunesSearchError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc))


async def _get_verified_play_app(
    app_id: int,
    user_id: int,
    session: AsyncSession,
) -> App:
    """Play counterpart of :func:`_get_verified_app`; refuses Apple apps."""
    app = await session.scalar(
        select(App)
        .join(PlayCredential, App.play_credential_id == PlayCredential.id)
        .where(App.id == app_id, PlayCredential.user_id == user_id)
    )
    if app is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Google Play app not found",
        )
    return app


def play_http_exception(exc: PlayAPIError) -> HTTPException:
    """Map a Google failure the way :func:`asc_http_exception` maps Apple's."""
    detail = play_error_detail(exc)
    if isinstance(exc, PlayNetworkError) or exc.status_code in _PASSTHROUGH_STATUSES:
        return HTTPException(status_code=exc.status_code, detail=detail)
    return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=detail)


UPSTREAM_HTTP_EXCEPTIONS: dict[type[Exception], Callable[[Any], HTTPException]] = {
    ASCAPIError: asc_http_exception,
    ASAAPIError: asa_http_exception,
    RevenueCatAPIError: revenuecat_http_exception,
    PlayAPIError: play_http_exception,
    ITunesSearchError: itunes_http_exception,
}


def upstream_http_exception(where: str, exc: BaseException | None) -> HTTPException | None:
    """The answer to an upstream failure nobody caught (REST and MCP), or None for any other error.

    Logs the raw text, which the answer leaves out.
    """
    for error, to_http in UPSTREAM_HTTP_EXCEPTIONS.items():
        if isinstance(exc, error):
            raw = exc.message if isinstance(exc, RevenueCatAPIError) else exc
            logger.warning("%s: %s: %s", where, type(exc).__name__, raw)
            return to_http(exc)
    return None
