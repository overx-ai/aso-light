"""Bug 037: MCP tools get the same ASC error text and refresh limit as REST."""

from __future__ import annotations

from contextlib import asynccontextmanager

import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from app.api.v1._deps import ASC_KEY_REJECTED_DETAIL, ASC_UNREACHABLE_DETAIL
from app.core.ratelimit import reset_rate_limit_state
from app.mcp.context import AscErrorMiddleware
from app.mcp.server import mcp
from app.mcp.tools import analytics as analytics_tools
from app.mcp.tools import indices as indices_tools
from app.mcp.tools import pricing as pricing_tools
from app.services.asc.errors import ASCAPIError, ASCNetworkError

PRIVATE_HOST = "10.0.0.5"


def _network_error() -> ASCNetworkError:
    return ASCNetworkError(ConnectionError(f"{PRIVATE_HOST}:443 refused"))


def _apple_error(status: int, detail: str) -> ASCAPIError:
    return ASCAPIError(status, {"errors": [{"detail": detail}]})


@pytest.mark.parametrize("to_tool_error", [pricing_tools._asc_error, analytics_tools._tool_error])
def test_caught_network_error_shows_fixed_text(to_tool_error):
    message = str(to_tool_error(_network_error()))
    assert ASC_UNREACHABLE_DETAIL in message
    assert PRIVATE_HOST not in message


def test_caught_rejected_key_asks_for_p8():
    assert ASC_KEY_REJECTED_DETAIL in str(pricing_tools._asc_error(_apple_error(401, "NOT_AUTHORIZED")))


def test_caught_apple_conflict_keeps_apple_text():
    assert "Apple says X" in str(pricing_tools._asc_error(_apple_error(409, "Apple says X")))


def test_server_registers_asc_error_middleware():
    assert any(isinstance(m, AscErrorMiddleware) for m in mcp.middleware)


async def test_uncaught_asc_error_is_mapped_by_middleware():
    server = FastMCP("t")
    server.add_middleware(AscErrorMiddleware())

    @server.tool(name="boom")
    async def boom() -> str:
        raise _network_error()

    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool("boom")
    assert ASC_UNREACHABLE_DETAIL in str(caught.value)
    assert PRIVATE_HOST not in str(caught.value)


async def test_middleware_keeps_a_tools_own_asc_message():
    server = FastMCP("t")
    server.add_middleware(AscErrorMiddleware())

    @server.tool(name="admin_only")
    async def admin_only() -> str:
        raise ToolError("needs the Admin role") from _apple_error(403, "FORBIDDEN")

    async with Client(server) as client:
        with pytest.raises(ToolError, match="needs the Admin role"):
            await client.call_tool("admin_only")


async def test_indices_refresh_is_rate_limited(monkeypatch):
    reset_rate_limit_state()
    calls: list[str] = []

    class FakeRefresh:
        def __init__(self, session) -> None:
            pass

        async def refresh_all(self):
            calls.append("all")
            return {}

    @asynccontextmanager
    async def fake_scope():
        yield object()

    monkeypatch.setattr(indices_tools, "IndexRefreshService", FakeRefresh)
    monkeypatch.setattr(indices_tools, "session_scope", fake_scope)
    monkeypatch.setattr(indices_tools, "get_user_id", lambda: 7)

    tool = await mcp.get_tool("indices_refresh")
    for _ in range(indices_tools.INDEX_REFRESHES_PER_MIN):
        await tool.run({})
    with pytest.raises(ToolError):
        await tool.run({})
    assert len(calls) == indices_tools.INDEX_REFRESHES_PER_MIN
    reset_rate_limit_state()
