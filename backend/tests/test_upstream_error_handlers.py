"""Bugs 063 and 115: an upstream failure no route catches answers with the shared status and text."""

from __future__ import annotations

import httpx
import pytest
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

from app.api.v1 import pricing
from app.core.security import get_current_user
from app.main import app
from app.mcp.context import AscErrorMiddleware
from app.services.asa.errors import ASA_KEY_REJECTED_DETAIL, ASAAPIError
from app.services.asc.errors import (
    ASC_KEY_REJECTED_DETAIL,
    ASC_UNREACHABLE_DETAIL,
    ASCAPIError,
    ASCNetworkError,
)
from app.services.keywords.itunes_search import ITunesSearchError
from app.services.play.errors import PLAY_KEY_REJECTED_DETAIL, PlayAPIError
from app.services.revenuecat.errors import (
    REVENUECAT_KEY_REJECTED_DETAIL,
    REVENUECAT_UNREACHABLE_DETAIL,
    RevenueCatAPIError,
    RevenueCatResponseError,
)

FAILURES = {
    "apple rejects the key": (ASCAPIError(401, {"errors": [{"detail": "secret"}]}), 502, ASC_KEY_REJECTED_DETAIL),
    "apple is down": (ASCNetworkError(ConnectionError("secret")), 504, ASC_UNREACHABLE_DETAIL),
    "apple ads": (ASAAPIError("GET /secret failed", status=401, body="secret"), 502, ASA_KEY_REJECTED_DETAIL),
    "revenuecat rejects the key": (RevenueCatAPIError(401, {"message": "secret"}), 502, REVENUECAT_KEY_REJECTED_DETAIL),
    "revenuecat is down": (
        RevenueCatResponseError("no answer (secret)", status_code=504), 504, REVENUECAT_UNREACHABLE_DETAIL,
    ),
    "revenuecat sends a web page": (RevenueCatAPIError(503, "<html>secret"), 502, "RevenueCat answered with error 503."),
    "revenuecat explains": (RevenueCatAPIError(409, {"message": "Name is taken"}), 502, "RevenueCat: Name is taken"),
    "google play": (PlayAPIError(401, "secret"), 502, PLAY_KEY_REJECTED_DETAIL),
    "itunes": (ITunesSearchError(), 502, str(ITunesSearchError())),
}
each_failure = pytest.mark.parametrize(("error", "status", "detail"), FAILURES.values(), ids=FAILURES.keys())


@each_failure
async def test_a_route_that_catches_nothing(monkeypatch, error, status, detail):
    async def fail(*_args):
        raise error

    monkeypatch.setattr(pricing, "_get_verified_app", fail)
    monkeypatch.setitem(app.dependency_overrides, get_current_user, lambda: {"user_id": "1"})
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        answer = await client.get("/api/v1/apps/1/subscriptions/2/localizations")

    assert (answer.status_code, answer.json()) == (status, {"detail": detail})


@each_failure
async def test_an_mcp_tool_that_catches_nothing(error, status, detail):
    server = FastMCP("t")
    server.add_middleware(AscErrorMiddleware())

    @server.tool(name="boom")
    async def boom() -> str:
        raise error

    async with Client(server) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool("boom")
    assert str(caught.value) == detail
