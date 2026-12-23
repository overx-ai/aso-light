"""MCP tools for app territory availability — get + update via ASC."""

from __future__ import annotations

from fastmcp.exceptions import ToolError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1._deps import asc_error_detail
from app.api.v1.availability import _build_response
from app.data.territories import ALPHA2_TO_ALPHA3
from app.mcp.context import resolve_app, resolve_asc_client, session_scope
from app.mcp.server import mcp
from app.models.territory import Territory
from app.schemas.availability import (
    AppAvailabilityResponse,
    AppAvailabilityUpdateRequest,
)
from app.services.asc.availability import ASCAvailabilityService
from app.services.asc.errors import ASCAPIError, ASCRequestInvalidError


async def _territory_name_map(session: AsyncSession) -> dict[str, str]:
    res = await session.execute(select(Territory.code, Territory.name))
    return {row.code: row.name for row in res}


@mcp.tool(name="availability_get")
async def get_availability_tool(app_id: int) -> AppAvailabilityResponse:
    """Fetch current per-territory availability for an app from Apple.

    ``china_compliance`` is a reminder to relay to the user, not Apple's status:
    those declarations can only be read and completed in App Store Connect.
    """
    async with session_scope() as session:
        app = await resolve_app(app_id, session)
        territory_names = await _territory_name_map(session)
        client = await resolve_asc_client(app, session)
        async with client:
            service = ASCAvailabilityService(client)
            try:
                raw = await service.get_app_availability(app.asc_app_id)
            except ASCAPIError as exc:
                raise ToolError(f"Apple rejected availability fetch: {asc_error_detail(exc)}")
        return _build_response(raw, territory_names)


@mcp.tool(name="availability_update")
async def update_availability_tool(
    app_id: int,
    body: AppAvailabilityUpdateRequest,
) -> AppAvailabilityResponse:
    """Submit a new availability snapshot to Apple, then return the result.

    ``disabled_territories`` is an alpha-2 list of territories the user wants
    OFF; everything else is turned on or stays on. Refuses to take the app off
    sale everywhere, and turns nothing off if no country that should stay on is on.
    ``listed: false`` marks a territory Apple does not list for this app: it can be
    neither on nor off.

    Whether new territories are turned on automatically (``available_in_new_territories``)
    can only be read here; the user changes it in App Store Connect.

    An update can succeed in part: ``failed_territories`` lists each territory
    Apple did not change or confirm, and why. Report them; the same call retries only those.

    ``china_compliance`` is a reminder to relay to the user, not Apple's status:
    those declarations can only be read and completed in App Store Connect.
    """
    async with session_scope() as session:
        app = await resolve_app(app_id, session)
        territory_names = await _territory_name_map(session)

        disabled = {code.upper() for code in body.disabled_territories}
        unknown = disabled - ALPHA2_TO_ALPHA3.keys()
        if unknown:
            raise ToolError(f"Unknown territory codes: {sorted(unknown)}")

        client = await resolve_asc_client(app, session)
        async with client:
            service = ASCAvailabilityService(client)
            try:
                update = await service.set_app_availability(
                    app.asc_app_id,
                    sorted(ALPHA2_TO_ALPHA3.keys() - disabled),
                )
            except ASCAPIError as exc:
                raise ToolError(f"Apple rejected availability update: {asc_error_detail(exc)}")
            except ASCRequestInvalidError as exc:
                raise ToolError(str(exc))

        return _build_response(update.snapshot, territory_names, update.failures)
