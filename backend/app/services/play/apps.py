"""Google Play app discovery and upsert, shared by REST and MCP."""

from __future__ import annotations

import logging
from typing import Any, Final

from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app import App
from app.models.play import PlayCredential
from app.schemas.play import PlayAppResponse, PlayAppSyncResponse
from app.services.play.client import REPORTING_API_URL, PlayClient
from app.services.play.errors import (
    PlayAPIError,
    PlayKeyInvalidError,
    play_error_detail,
)

logger = logging.getLogger(__name__)

PLAY_PLATFORM: Final = "android"
_APPS_PAGE_SIZE = 1000


def _owned_credential_ids(user_id: int) -> Select[tuple[int]]:
    return select(PlayCredential.id).where(PlayCredential.user_id == user_id)


async def list_play_apps(session: AsyncSession, user_id: int) -> list[App]:
    result = await session.execute(
        select(App)
        .where(App.play_credential_id.in_(_owned_credential_ids(user_id)))
        .order_by(App.name)
    )
    return list(result.scalars().all())


async def fetch_play_apps(credential: PlayCredential) -> list[dict[str, Any]]:
    """Apps the key can see. Entries without a package name cannot be stored and are left out."""
    async with PlayClient.from_credential(credential) as client:
        remote_apps = await client.get_all_pages(
            f"{REPORTING_API_URL}/apps:search", "apps", {"pageSize": _APPS_PAGE_SIZE},
        )
    return [remote for remote in remote_apps if remote.get("packageName")]


async def sync_play_apps(session: AsyncSession, user_id: int) -> PlayAppSyncResponse:
    """Upsert every app the user's keys can see. One bad key does not stop the others.

    An app visible to several keys belongs to the newest one.
    """
    credentials = await session.scalars(
        select(PlayCredential)
        .where(PlayCredential.user_id == user_id)
        .order_by(PlayCredential.id)
    )
    discovered: dict[int, list[dict[str, Any]]] = {}
    errors: list[str] = []
    for credential in credentials.all():
        try:
            discovered[credential.id] = await fetch_play_apps(credential)
        except PlayKeyInvalidError as exc:
            errors.append(f"{credential.name}: {exc}")
        except PlayAPIError as exc:
            logger.warning("Play app sync failed for credential id=%s: %s", credential.id, exc.message)
            errors.append(f"{credential.name}: {play_error_detail(exc)}")
    apps = await _store_apps(session, user_id, discovered)
    return PlayAppSyncResponse(
        synced=len(apps),
        apps=[PlayAppResponse.model_validate(app) for app in apps],
        errors=errors,
    )


async def _store_apps(
    session: AsyncSession, user_id: int, discovered: dict[int, list[dict[str, Any]]],
) -> list[App]:
    # The row locks make concurrent syncs of one user take turns, so neither inserts
    # an app the other just added. A key deleted during the fetch is absent here.
    credential_ids = await session.scalars(
        _owned_credential_ids(user_id).order_by(PlayCredential.id).with_for_update()
    )
    remote_by_package = {
        remote["packageName"]: (credential_id, remote)
        for credential_id in credential_ids.all()
        for remote in discovered.get(credential_id, [])
    }
    # Matched across all of the user's keys, so a second key rebinds the app
    # instead of duplicating it (same rule as the Apple sync).
    existing = {app.bundle_id: app for app in await list_play_apps(session, user_id)}
    apps: list[App] = []
    for package, (credential_id, remote) in remote_by_package.items():
        app = existing.get(package)
        if app is None:
            app = App(bundle_id=package, platform=PLAY_PLATFORM)
            session.add(app)
        app.name = remote.get("displayName") or package
        app.play_credential_id = credential_id
        apps.append(app)
    await session.flush()
    return apps
