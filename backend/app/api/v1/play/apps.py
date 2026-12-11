from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1._deps import _get_verified_play_app
from app.core.security import get_current_user
from app.db.session import get_session
from app.schemas.play import PlayAppResponse, PlayAppSyncResponse
from app.services.play.apps import list_play_apps, sync_play_apps

router = APIRouter()


@router.get("", response_model=list[PlayAppResponse])
async def list_apps(
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> list[PlayAppResponse]:
    apps = await list_play_apps(session, int(current_user["user_id"]))
    return [PlayAppResponse.model_validate(app) for app in apps]


@router.post("/sync", response_model=PlayAppSyncResponse)
async def sync_apps(
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> PlayAppSyncResponse:
    return await sync_play_apps(session, int(current_user["user_id"]))


@router.get("/{app_id}", response_model=PlayAppResponse)
async def get_app(
    app_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> PlayAppResponse:
    app = await _get_verified_play_app(app_id, int(current_user["user_id"]), session)
    return PlayAppResponse.model_validate(app)
