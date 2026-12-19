"""Bug 039: availability guards use ASCRequestInvalidError, so a JSON parse error is never a confident 4xx."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager

import pytest

from app.mcp.server import mcp
from app.mcp.tools import availability as availability_tools
from app.models.app import App
from app.schemas.availability import AppAvailabilityResponse, TerritoryAvailability
from app.services.asc.availability import ASCAvailabilityService
from app.services.asc.errors import ASCRequestInvalidError


@pytest.mark.parametrize("codes", [[], ["ZZ"]])
async def test_guards_raise_request_invalid(codes):
    with pytest.raises(ASCRequestInvalidError):
        await ASCAvailabilityService(client=None).set_app_availability("a", codes, True)


async def test_malformed_apple_body_is_not_reported_as_a_bad_request(monkeypatch):
    class FakeService:
        def __init__(self, client) -> None:
            pass

        async def set_app_availability(self, *args):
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
        return App(id=app_id, credential_id=1, asc_app_id="a", bundle_id="b", name="n", platform="ios")

    async def fake_client(app, session):
        return FakeClient()

    async def fake_names(session):
        return {}

    monkeypatch.setattr(availability_tools, "session_scope", fake_scope)
    monkeypatch.setattr(availability_tools, "resolve_app", fake_resolve_app)
    monkeypatch.setattr(availability_tools, "resolve_asc_client", fake_client)
    monkeypatch.setattr(availability_tools, "_territory_name_map", fake_names)
    monkeypatch.setattr(availability_tools, "ASCAvailabilityService", FakeService)

    tool = await mcp.get_tool("availability_update")
    with pytest.raises(json.JSONDecodeError):
        await tool.run({"app_id": 1, "body": {"disabled_territories": ["US"]}})


@pytest.mark.parametrize(
    ("states", "expected"),
    [({"CN": True}, True), ({"CN": False, "US": True}, False), ({"US": True}, False)],
)
def test_china_compliance_notice_only_when_on_sale_in_china(states, expected):
    response = AppAvailabilityResponse(
        available_in_new_territories=True,
        territories=[
            TerritoryAvailability(territory_code=code, territory_name=code, available=on)
            for code, on in states.items()
        ],
    )
    assert (response.model_dump()["china_compliance"] is not None) is expected
