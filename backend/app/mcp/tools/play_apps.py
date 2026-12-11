"""MCP tools for Google Play apps."""

from __future__ import annotations

from app.mcp.context import get_user_id, session_scope
from app.mcp.server import mcp
from app.schemas.play import PlayAppResponse, PlayAppSyncResponse
from app.services.play.apps import list_play_apps, sync_play_apps


@mcp.tool(name="play_apps_list")
async def play_apps_list_tool() -> list[PlayAppResponse]:
    """List the user's Google Play apps. Their ids work only with ``play_*`` tools."""
    async with session_scope() as session:
        apps = await list_play_apps(session, get_user_id())
        return [PlayAppResponse.model_validate(app) for app in apps]


@mcp.tool(name="play_apps_sync")
async def play_apps_sync_tool() -> PlayAppSyncResponse:
    """Pull the app list from Google Play for every connected service account.

    ``errors`` names each key Google refused; the other keys still sync.
    """
    async with session_scope() as session:
        return await sync_play_apps(session, get_user_id())
