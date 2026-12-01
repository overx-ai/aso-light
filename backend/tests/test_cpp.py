"""Unit tests for the ASC Custom Product Page service.

Drives :class:`app.services.asc.cpp.ASCCustomProductPageService` against a
``FakeASCClient`` that records every call and replays canned JSON:API
responses. Asserts the endpoint paths + request bodies for the CPP CRUD
helpers, the version/localization reads, and the ``imageAsset.templateUrl``
``{w}``/``{h}``/``{f}`` substitution in the screenshot shaping path.

No network, no DB. The async entrypoints are driven via the shared
``run_async`` harness so the module stays consistent with the rest of the
backend test suite.
"""
from __future__ import annotations

import pytest

from app.services.asc.cpp import (
    ASCCustomProductPageService,
    CPPVersionNotEditableError,
)
from app.services.asc.errors import ASCRequestInvalidError
from tests._async_harness import run_async


class FakeASCClient:
    """Records ASC calls and returns scripted responses.

    ``responses`` maps ``(method, path)`` -> payload. ``_get_all_pages``
    returns the ``data`` list of the matching GET payload. Every call is
    appended to ``calls`` as ``(method, path, json)`` for assertions.
    """

    def __init__(self, responses: dict[tuple[str, str], dict] | None = None):
        self.responses = responses or {}
        self.calls: list[tuple[str, str, dict | None]] = []

    def _lookup(self, method: str, path: str) -> dict:
        return self.responses.get((method, path), {"data": []})

    async def _get(self, path: str, params: dict | None = None) -> dict:
        self.calls.append(("GET", path, None))
        return self._lookup("GET", path)

    async def _get_all_pages(
        self, path: str, params: dict | None = None
    ) -> list[dict]:
        self.calls.append(("GET_ALL", path, None))
        return self._lookup("GET", path).get("data", [])

    async def _post(self, path: str, json: dict | None = None) -> dict:
        self.calls.append(("POST", path, json))
        return self._lookup("POST", path)

    async def _patch(self, path: str, json: dict | None = None) -> dict:
        self.calls.append(("PATCH", path, json))
        return self._lookup("PATCH", path)

    async def _delete(self, path: str) -> None:
        self.calls.append(("DELETE", path, None))


def _service(responses=None) -> tuple[ASCCustomProductPageService, FakeASCClient]:
    client = FakeASCClient(responses)
    return ASCCustomProductPageService(client), client  # type: ignore[arg-type]


# ------------------------------------------------------------------
# CRUD
# ------------------------------------------------------------------


def test_list_cpps_hits_app_scoped_endpoint():
    svc, client = _service({
        ("GET", "/apps/app-123/appCustomProductPages"): {
            "data": [{"id": "cpp-1", "attributes": {"name": "A", "visible": True}}],
        },
    })
    rows = run_async(svc.list_cpps("app-123"))
    assert rows[0]["id"] == "cpp-1"
    assert client.calls == [
        ("GET_ALL", "/apps/app-123/appCustomProductPages", None),
    ]


def test_get_cpp_returns_data_resource():
    svc, client = _service({
        ("GET", "/appCustomProductPages/cpp-1"): {
            "data": {"id": "cpp-1", "attributes": {"name": "A"}},
        },
    })
    out = run_async(svc.get_cpp("cpp-1"))
    assert out["id"] == "cpp-1"
    assert ("GET", "/appCustomProductPages/cpp-1", None) in client.calls


def test_create_cpp_sends_compound_version_and_localization():
    # ASC requires the first version + localization inline on CREATE (compound
    # doc, ``${...}`` inline ids). ``name`` carries no ``visible`` (rejected on
    # CREATE); visibility is applied with a follow-up PATCH.
    svc, client = _service({
        ("POST", "/appCustomProductPages"): {"data": {"id": "cpp-new"}},
        ("PATCH", "/appCustomProductPages/cpp-new"): {
            "data": {"id": "cpp-new", "attributes": {"visible": False}},
        },
    })
    out = run_async(svc.create_cpp("app-123", "My CPP", locale="de-DE", visible=False))
    assert out["id"] == "cpp-new"

    _method, path, body = next(c for c in client.calls if c[0] == "POST")
    assert path == "/appCustomProductPages"
    data = body["data"]
    assert data["type"] == "appCustomProductPages"
    assert data["attributes"] == {"name": "My CPP"}  # no 'visible' on CREATE
    assert data["relationships"]["app"]["data"] == {"type": "apps", "id": "app-123"}

    # data references an inline version; included seeds that version + a de-DE localization
    ver_lid = data["relationships"]["appCustomProductPageVersions"]["data"][0]["id"]
    included = {(i["type"], i["id"]): i for i in body["included"]}
    assert ("appCustomProductPageVersions", ver_lid) in included
    version_item = included[("appCustomProductPageVersions", ver_lid)]
    # The inline version MUST carry an attributes object (deepLink) — Apple drops a
    # relationships-only inline resource and mis-reports "must provide localizations".
    assert "deepLink" in version_item["attributes"]
    loc_ref = (version_item
               ["relationships"]["appCustomProductPageLocalizations"]["data"][0])
    loc = included[("appCustomProductPageLocalizations", loc_ref["id"])]
    assert loc["attributes"] == {"locale": "de-DE"}

    # visibility applied via a follow-up update
    _m, patch_path, patch_body = next(c for c in client.calls if c[0] == "PATCH")
    assert patch_path == "/appCustomProductPages/cpp-new"
    assert patch_body["data"]["attributes"] == {"visible": False}


def test_create_cpp_survives_visibility_update_rejection():
    # A brand-new page that refuses the visibility change must not fail create.
    from app.services.asc.errors import ASCAPIError

    class _RejectPatch(FakeASCClient):
        async def _patch(self, path, json=None):
            raise ASCAPIError(409, {"errors": [{"detail": "visible not allowed yet"}]})

    client = _RejectPatch({("POST", "/appCustomProductPages"): {"data": {"id": "cpp-x"}}})
    svc = ASCCustomProductPageService(client)  # type: ignore[arg-type]
    out = run_async(svc.create_cpp("app-1", "My CPP", visible=True))
    assert out["id"] == "cpp-x"


def test_update_cpp_sends_only_provided_attributes():
    svc, client = _service({
        ("PATCH", "/appCustomProductPages/cpp-1"): {"data": {"id": "cpp-1"}},
    })
    run_async(svc.update_cpp("cpp-1", name="Renamed"))
    _method, path, body = next(c for c in client.calls if c[0] == "PATCH")
    assert path == "/appCustomProductPages/cpp-1"
    assert body["data"]["attributes"] == {"name": "Renamed"}
    assert body["data"]["id"] == "cpp-1"


def test_update_cpp_with_no_fields_raises():
    svc, _client = _service()
    with pytest.raises(ASCRequestInvalidError):
        run_async(svc.update_cpp("cpp-1"))


def test_delete_cpp_issues_delete():
    svc, client = _service()
    run_async(svc.delete_cpp("cpp-1"))
    assert ("DELETE", "/appCustomProductPages/cpp-1", None) in client.calls


# ------------------------------------------------------------------
# Versions / localizations
# ------------------------------------------------------------------


def test_list_versions_paginates_version_endpoint():
    svc, client = _service({
        ("GET", "/appCustomProductPages/cpp-1/appCustomProductPageVersions"): {
            "data": [{"id": "ver-1", "attributes": {"state": "PREPARE_FOR_SUBMISSION"}}],
        },
    })
    rows = run_async(svc.list_versions("cpp-1"))
    assert rows[0]["id"] == "ver-1"
    assert (
        "GET_ALL",
        "/appCustomProductPages/cpp-1/appCustomProductPageVersions",
        None,
    ) in client.calls


def test_list_localizations_paginates_version_localizations():
    path = (
        "/appCustomProductPageVersions/ver-1"
        "/appCustomProductPageLocalizations"
    )
    svc, client = _service({
        ("GET", path): {
            "data": [{"id": "loc-1", "attributes": {"locale": "en-US"}}],
        },
    })
    rows = run_async(svc.list_localizations("ver-1"))
    assert rows[0]["id"] == "loc-1"
    assert ("GET_ALL", path, None) in client.calls


def test_get_editable_version_prefers_editable_state():
    svc, _client = _service({
        ("GET", "/appCustomProductPages/cpp-1/appCustomProductPageVersions"): {
            "data": [
                {"id": "ver-old", "attributes": {"state": "COMPLETE"}},
                {"id": "ver-edit", "attributes": {"state": "PREPARE_FOR_SUBMISSION"}},
            ],
        },
    })
    assert run_async(svc.get_editable_version_id("cpp-1")) == "ver-edit"


def test_get_editable_version_refuses_a_cpp_with_no_versions():
    svc, _client = _service()  # empty -> {"data": []}
    with pytest.raises(CPPVersionNotEditableError, match="no versions"):
        run_async(svc.get_editable_version_id("cpp-1"))


@pytest.mark.parametrize("state", ["IN_REVIEW", "WAITING_FOR_REVIEW"])
def test_a_version_in_review_is_not_editable(state):
    svc, _client = _service({
        ("GET", "/appCustomProductPages/cpp-1/appCustomProductPageVersions"): {
            "data": [{"id": "ver-review", "attributes": {"state": state}}],
        },
    })
    with pytest.raises(CPPVersionNotEditableError, match=state):
        run_async(svc.get_editable_version_id("cpp-1"))


def test_no_editable_version_never_falls_back_to_the_first_one():
    """A published or reviewed version used to be returned as ``versions[0]``."""
    svc, _client = _service({
        ("GET", "/appCustomProductPages/cpp-1/appCustomProductPageVersions"): {
            "data": [
                {"id": "ver-live", "attributes": {"state": "APPROVED"}},
                {"id": "ver-review", "attributes": {"state": "WAITING_FOR_REVIEW"}},
            ],
        },
    })
    with pytest.raises(CPPVersionNotEditableError) as err:
        run_async(svc.get_editable_version_id("cpp-1"))
    assert "APPROVED" in err.value.message
    assert "WAITING_FOR_REVIEW" in err.value.message
    assert "cpp-1" in err.value.message


def test_a_rejected_version_is_editable_and_carries_its_version_string():
    svc, _client = _service({
        ("GET", "/appCustomProductPages/cpp-1/appCustomProductPageVersions"): {
            "data": [
                {"id": "ver-live", "attributes": {"state": "APPROVED", "version": "1"}},
                {"id": "ver-fix", "attributes": {"state": "REJECTED", "version": "2"}},
            ],
        },
    })
    version = run_async(svc.get_editable_version("cpp-1"))
    assert (version.id, version.state, version.version_string) == (
        "ver-fix", "REJECTED", "2",
    )


def test_a_localization_whose_version_is_not_returned_is_refused():
    svc, _client = _service({
        ("GET", "/appCustomProductPageLocalizations/loc-1"): {
            "data": {"id": "loc-1"},
        },
    })
    with pytest.raises(CPPVersionNotEditableError, match="found: unknown"):
        run_async(svc.assert_localization_editable("loc-1"))


def test_create_with_screenshots_deletes_a_page_it_cannot_populate():
    """A new page whose version is not editable is removed, not orphaned."""
    svc, client = _service({
        ("POST", "/appCustomProductPages"): {"data": {"id": "cpp-new"}},
        ("GET", "/appCustomProductPages/cpp-new/appCustomProductPageVersions"): {
            "data": [{"id": "ver-1", "attributes": {"state": "IN_REVIEW"}}],
        },
    })
    with pytest.raises(CPPVersionNotEditableError):
        run_async(svc.create_cpp_with_screenshots(
            "app-1", "Page", "en-US", "APP_IPHONE_67", [("01.png", b"png")],
        ))
    assert ("DELETE", "/appCustomProductPages/cpp-new", None) in client.calls


def test_find_or_create_localization_reuses_matching_locale():
    """cpp.ensure_localization idempotency: an existing locale is reused (no POST)."""
    path = (
        "/appCustomProductPageVersions/ver-1"
        "/appCustomProductPageLocalizations"
    )
    svc, client = _service({
        ("GET", path): {
            "data": [
                {"id": "loc-en", "attributes": {"locale": "en-US"}},
                {"id": "loc-de", "attributes": {"locale": "de-DE"}},
            ],
        },
    })
    loc_id = run_async(svc.find_or_create_localization_id("ver-1", "de-DE"))
    assert loc_id == "loc-de"
    assert not any(c[0] == "POST" for c in client.calls)


def test_find_or_create_localization_creates_when_absent():
    """cpp.ensure_localization: a missing locale is created under the version."""
    list_path = (
        "/appCustomProductPageVersions/ver-1"
        "/appCustomProductPageLocalizations"
    )
    svc, client = _service({
        ("GET", list_path): {
            "data": [{"id": "loc-en", "attributes": {"locale": "en-US"}}],
        },
        ("POST", "/appCustomProductPageLocalizations"): {
            "data": {"id": "loc-ru", "attributes": {"locale": "ru"}},
        },
    })
    loc_id = run_async(svc.find_or_create_localization_id("ver-1", "ru"))
    assert loc_id == "loc-ru"
    _method, path, body = next(c for c in client.calls if c[0] == "POST")
    assert path == "/appCustomProductPageLocalizations"
    assert body["data"]["attributes"]["locale"] == "ru"


# ------------------------------------------------------------------
# Screenshots — source_url templateUrl substitution
# ------------------------------------------------------------------


def _screenshot_sets_payload() -> dict:
    return {
        "data": [
            {
                "id": "set-1",
                "attributes": {"screenshotDisplayType": "APP_IPHONE_67"},
                "relationships": {
                    "appScreenshots": {"data": [{"id": "shot-1"}]},
                },
            },
        ],
        "included": [
            {
                "type": "appScreenshots",
                "id": "shot-1",
                "attributes": {
                    "fileName": "hero.png",
                    "imageAsset": {
                        "templateUrl": "https://cdn.apple/img/{w}x{h}.{f}",
                        "width": 1290,
                        "height": 2796,
                    },
                },
            },
        ],
    }


def test_get_cpp_screenshots_shapes_sets_and_builds_source_url():
    path = (
        "/appCustomProductPageLocalizations/loc-1/appScreenshotSets"
    )
    svc, _client = _service({("GET", path): _screenshot_sets_payload()})
    sets = run_async(svc.get_cpp_screenshots("loc-1"))
    assert len(sets) == 1
    shot = sets[0]["screenshots"][0]
    assert sets[0]["display_type"] == "APP_IPHONE_67"
    assert shot["file_name"] == "hero.png"
    # {w}/{h}/{f} substituted from the asset's own dimensions.
    assert shot["source_url"] == "https://cdn.apple/img/1290x2796.png"


def test_get_default_screenshots_uses_version_localization_endpoint():
    path = (
        "/appStoreVersionLocalizations/vloc-1/appScreenshotSets"
    )
    svc, client = _service({("GET", path): _screenshot_sets_payload()})
    sets = run_async(svc.get_default_screenshots("vloc-1"))
    assert sets[0]["screenshots"][0]["source_url"] == (
        "https://cdn.apple/img/1290x2796.png"
    )
    assert ("GET", path, None) in client.calls


def test_build_source_url_falls_back_to_marketing_resolution():
    out = ASCCustomProductPageService._build_source_url(
        {"templateUrl": "https://cdn.apple/{w}-{h}.{f}"}
    )
    assert out == "https://cdn.apple/1290-2796.png"


def test_build_source_url_none_when_no_template():
    assert ASCCustomProductPageService._build_source_url(None) is None
    assert ASCCustomProductPageService._build_source_url({}) is None
