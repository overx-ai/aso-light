"""Bug 057: the compare montage refuses a CPP id that belongs to another app."""
from __future__ import annotations

import pytest
from fastapi import HTTPException
from fastmcp.exceptions import ToolError

from app.api.v1 import screenshots as screenshots_api
from app.mcp.tools import screenshots as screenshot_tools
from app.services.asc.errors import ASC_KEY_REJECTED_DETAIL, ASCAPIError
from tests._async_harness import run_async
from tests.test_cpp import FakeASCClient
from tests.test_cpp_membership import (
    FOREIGN,
    NOT_THIS_APPS,
    OWN,
    _client,
    _Ctx,
    _foreign_calls,
)
from tests.test_mcp_screenshots import _app, _fake_resolve_app, _fake_session_scope, _tool

LOCALE = "en-US"
DISPLAY_TYPE = "APP_IPHONE_67"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _rest_compare(monkeypatch, client: FakeASCClient, cpp_id: str):
    async def verified_app(*_args):
        return _app()

    async def client_for_app(*_args):
        return _Ctx(client)

    monkeypatch.setattr(screenshots_api, "_get_verified_app", verified_app)
    monkeypatch.setattr(screenshots_api, "_get_asc_client_for_app", client_for_app)

    return run_async(
        screenshots_api.compare_screenshots(
            7,
            cpp_id=cpp_id,
            locale=LOCALE,
            display_type=DISPLAY_TYPE,
            current_user={"user_id": 1},
            session=None,
        )
    )


def test_rest_compare_of_another_apps_page_is_a_404(monkeypatch):
    client = _client()

    with pytest.raises(HTTPException) as caught:
        _rest_compare(monkeypatch, client, FOREIGN)

    assert caught.value.status_code == 404
    assert caught.value.detail == NOT_THIS_APPS
    assert _foreign_calls(client) == []


def test_mcp_compare_of_another_apps_page_is_refused(monkeypatch):
    client = _client()

    async def client_for_app(app, session):
        return _Ctx(client)

    monkeypatch.setattr(screenshot_tools, "session_scope", _fake_session_scope)
    monkeypatch.setattr(screenshot_tools, "resolve_app", _fake_resolve_app)
    monkeypatch.setattr(screenshot_tools, "_get_asc_client_for_app", client_for_app)

    async def go():
        tool = await _tool("screenshots_compare")
        return await tool.fn(
            app_id=7, cpp_id=FOREIGN, locale=LOCALE, display_type=DISPLAY_TYPE,
        )

    with pytest.raises(ToolError, match=NOT_THIS_APPS):
        run_async(go())

    assert _foreign_calls(client) == []


def test_the_apps_own_page_still_renders(monkeypatch):
    client = _client()

    response = _rest_compare(monkeypatch, client, OWN)

    assert response.media_type == "image/png"
    assert response.body.startswith(PNG_MAGIC)
    assert ("GET", f"/appCustomProductPages/{OWN}", None) in client.calls


def test_rest_compare_never_forwards_an_apple_401(monkeypatch):
    client = _client()

    async def rejected(path, params=None):
        raise ASCAPIError(401, {"errors": [{"detail": "NOT_AUTHORIZED raw Apple text"}]})

    monkeypatch.setattr(client, "_get_all_pages", rejected)

    with pytest.raises(HTTPException) as caught:
        _rest_compare(monkeypatch, client, OWN)

    assert caught.value.status_code == 502
    assert caught.value.detail == ASC_KEY_REJECTED_DETAIL
