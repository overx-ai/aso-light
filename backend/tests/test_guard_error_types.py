"""Bug 040: a JSON parse error from Apple is never reported as a confident 4xx."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager

import pytest
from fastmcp.exceptions import ToolError

from app.mcp.server import mcp
from app.mcp.tools import cpp as cpp_tools
from app.mcp.tools.screenshots import asc_tool_error
from app.models.app import App
from app.services.asc.experiment import ASCExperimentService


async def test_empty_update_is_reported_as_a_tool_error():
    with pytest.raises(ToolError, match="update_treatment called with no fields"):
        async with asc_tool_error():
            await ASCExperimentService(client=None).update_treatment("t1")


async def test_malformed_apple_body_is_not_reported_as_a_bad_request(monkeypatch):
    class FakeService:
        def __init__(self, client) -> None:
            pass

        async def assert_cpp_in_app(self, *args) -> None:
            return None

        async def update_cpp(self, *args, **kwargs):
            raise json.JSONDecodeError("Expecting value", "", 0)

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc) -> None:
            return None

    @asynccontextmanager
    async def fake_scope():
        yield object()

    async def fake_resolve_app(app_id, session):
        return App(
            id=app_id, credential_id=1, asc_app_id="a",
            bundle_id="b", name="n", platform="ios",
        )

    async def fake_client(app, session):
        return FakeClient()

    monkeypatch.setattr(cpp_tools, "session_scope", fake_scope)
    monkeypatch.setattr(cpp_tools, "resolve_app", fake_resolve_app)
    monkeypatch.setattr(cpp_tools, "_get_asc_client_for_app", fake_client)
    monkeypatch.setattr(cpp_tools, "ASCCustomProductPageService", FakeService)

    tool = await mcp.get_tool("cpp_update")
    with pytest.raises(json.JSONDecodeError):
        await tool.run({"app_id": 1, "cpp_id": "c1", "name": "x"})
