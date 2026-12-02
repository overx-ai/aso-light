"""Bug 048: a CPP id or CPP localization id of another app is refused.

One Apple team's key reaches every app of that team, so the page must be
proven to be the resolved app's before any call names it. The scripted
``FakeASCClient`` of ``test_cpp.py`` answers for both pages; a refused call
never reaches a path of the foreign one.
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException
from fastmcp.exceptions import ToolError

from app.api.v1 import cpp as cpp_api
from app.mcp.tools import cpp as cpp_tools
from app.services.asc.cpp import CPPScreenshotService
from app.services.asc.errors import ChildResourceNotFoundError
from tests._async_harness import run_async
from tests.test_cpp import FakeASCClient
from tests.test_mcp_screenshots import _app, _fake_resolve_app, _fake_session_scope, _tool

OWN = "cpp-own"
FOREIGN = "cpp-foreign"
OWN_LOCALIZATION = "cloc-own"
FOREIGN_LOCALIZATION = "cloc-foreign"
NOT_THIS_APPS = "Custom Product Page not found for this app"
NOT_THIS_PAGES = "Localization not found for this Custom Product Page"


def _page(name: str) -> dict[tuple[str, str], dict]:
    version = {"id": f"cver-{name}", "attributes": {"state": "PREPARE_FOR_SUBMISSION"}}
    return {
        ("GET", f"/appCustomProductPages/cpp-{name}"): {
            "data": {"id": f"cpp-{name}", "attributes": {"name": name}},
        },
        ("GET", f"/appCustomProductPages/cpp-{name}/appCustomProductPageVersions"): {
            "data": [version],
        },
        ("GET", f"/appCustomProductPageVersions/cver-{name}/appCustomProductPageLocalizations"): {
            "data": [{"id": f"cloc-{name}", "attributes": {"locale": "en-US"}}],
        },
        ("GET", f"/appCustomProductPageLocalizations/cloc-{name}"): {
            "data": {"id": f"cloc-{name}"},
            "included": [{"type": "appCustomProductPageVersions", **version}],
        },
    }


def _client() -> FakeASCClient:
    return FakeASCClient({
        ("GET", "/apps/asc-777/appCustomProductPages"): {"data": [{"id": OWN}]},
        **_page("own"),
        **_page("foreign"),
    })


class _Ctx:
    def __init__(self, client: FakeASCClient) -> None:
        self.client = client

    async def __aenter__(self) -> FakeASCClient:
        return self.client

    async def __aexit__(self, *exc) -> None:
        return None


def _call(monkeypatch, client: FakeASCClient, tool_name: str, /, **kwargs):
    async def client_for_app(app, session):
        return _Ctx(client)

    monkeypatch.setattr(cpp_tools, "session_scope", _fake_session_scope)
    monkeypatch.setattr(cpp_tools, "resolve_app", _fake_resolve_app)
    monkeypatch.setattr(cpp_tools, "_get_asc_client_for_app", client_for_app)

    async def go():
        return await (await _tool(tool_name)).fn(app_id=7, **kwargs)

    return run_async(go())


def _foreign_calls(client: FakeASCClient) -> list[tuple[str, str, dict | None]]:
    return [call for call in client.calls if "foreign" in call[1]]


@pytest.mark.parametrize(("name", "kwargs"), [
    ("cpp_get", {}),
    ("cpp_update", {"name": "Hijacked"}),
    ("cpp_delete", {}),
    ("cpp_ensure_localization", {"locale": "en-US", "promotional_text": "Hijacked"}),
    ("cpp_keywords_get", {"locale": "en-US"}),
    ("cpp_keywords_set", {"locale": "en-US", "keywords": ["sleep"], "apply": True}),
    (
        "cpp_screenshots_delete",
        {"locale": "en-US", "display_type": "APP_IPHONE_67", "delete_all": True},
    ),
])
def test_a_page_of_another_app_is_refused_before_any_call_names_it(monkeypatch, name, kwargs):
    client = _client()

    with pytest.raises(ToolError, match=NOT_THIS_APPS):
        _call(monkeypatch, client, name, cpp_id=FOREIGN, **kwargs)

    assert _foreign_calls(client) == []


def test_a_sync_refuses_a_page_of_another_app():
    client = _client()
    bind = cpp_tools.cpp_target(FOREIGN, CPPScreenshotService, check_families=False)

    with pytest.raises(ChildResourceNotFoundError, match=NOT_THIS_APPS):
        run_async(bind(client, _app()))

    assert _foreign_calls(client) == []


@pytest.mark.parametrize(("cpp_id", "message"), [
    (OWN, NOT_THIS_PAGES),
    (FOREIGN, NOT_THIS_APPS),
])
@pytest.mark.parametrize(("name", "kwargs"), [
    ("cpp_list_screenshots", {}),
    (
        "cpp_upload_screenshot",
        {"display_type": "APP_IPHONE_67", "file_base64": "cG5n", "file_name": "hero.png"},
    ),
])
def test_a_localization_of_another_page_is_refused(monkeypatch, name, kwargs, cpp_id, message):
    client = _client()

    with pytest.raises(ToolError, match=message):
        _call(
            monkeypatch, client, name,
            cpp_id=cpp_id, localization_id=FOREIGN_LOCALIZATION, **kwargs,
        )

    assert _foreign_calls(client) == []


def test_rest_get_of_another_apps_page_is_a_404(monkeypatch):
    client = _client()

    async def verified_app(*_args):
        return _app()

    async def client_for_app(*_args):
        return _Ctx(client)

    monkeypatch.setattr(cpp_api, "_get_verified_app", verified_app)
    monkeypatch.setattr(cpp_api, "_get_asc_client_for_app", client_for_app)

    with pytest.raises(HTTPException) as caught:
        run_async(cpp_api.get_cpp(7, FOREIGN, current_user={"user_id": 1}, session=None))

    assert caught.value.status_code == 404
    assert caught.value.detail == NOT_THIS_APPS
    assert _foreign_calls(client) == []


def test_the_apps_own_page_and_localization_pass(monkeypatch):
    client = _client()

    assert _call(monkeypatch, client, "cpp_delete", cpp_id=OWN) == {"deleted": True}
    listed = _call(
        monkeypatch, client, "cpp_list_screenshots",
        cpp_id=OWN, localization_id=OWN_LOCALIZATION,
    )

    assert ("DELETE", f"/appCustomProductPages/{OWN}", None) in client.calls
    assert listed.items == []
