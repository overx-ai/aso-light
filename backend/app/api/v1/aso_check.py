"""ASO Check — listing audit endpoint."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1._deps import _get_verified_app
from app.core.security import get_current_user
from app.db.session import get_session
from app.schemas.aso_check import AsoCheckOut
from app.services.aso_check.service import check_listing

router = APIRouter()


@router.get("/{app_id}/aso-check", response_model=AsoCheckOut)
async def run_aso_check(
    app_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
) -> AsoCheckOut:
    """Audit the synced listing and score it per country, with the fixes that gain most.

    Reads only what is stored: no request to Apple. Sync the metadata and refresh the ranks for
    current values.
    """
    await _get_verified_app(app_id, int(current_user["user_id"]), session)
    return await check_listing(session, app_id)
