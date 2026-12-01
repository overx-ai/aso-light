"""Bug 040: service guards use dedicated types, so a JSON parse error is never a confident 4xx."""

from __future__ import annotations

import json
from contextlib import asynccontextmanager

import pytest

from app.mcp.server import mcp
from app.mcp.tools import cpp as cpp_tools
from app.models.app import App
from app.services.asc.cpp import ASCCustomProductPageService
from app.services.asc.errors import ASCRequestInvalidError
from app.services.asc.experiment import ASCExperimentService
from app.services.keyword_intel import service as keyword_intel_service
from app.services.metadata.bulk import BulkMetadataService


@pytest.mark.parametrize(
    "call",
    [
        lambda: ASCExperimentService(client=None).update_experiment("e1"),
        lambda: ASCExperimentService(client=None).update_treatment("t1"),
        lambda: ASCCustomProductPageService(client=None).update_cpp("c1"),
    ],
    ids=["experiment", "treatment", "cpp"],
)
async def test_no_field_updates_raise_request_invalid(call):
    with pytest.raises(ASCRequestInvalidError):
        await call()


def test_bulk_unknown_field_raises_request_invalid():
    with pytest.raises(ASCRequestInvalidError):
        BulkMetadataService(asc=None, session=None)._validate_inputs("nope", "x", ["en-US"])


async def test_unknown_provider_raises_its_own_type():
    with pytest.raises(keyword_intel_service.UnknownProviderError):
        await keyword_intel_service.run_providers(None, 1, provider="nope")


async def test_malformed_apple_body_is_not_reported_as_a_bad_request(monkeypatch):
    class FakeService:
        def __init__(self, client) -> None:
            pass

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
        return App(id=app_id, credential_id=1, asc_app_id="a", bundle_id="b", name="n", platform="ios")

    async def fake_client(app, session):
        return FakeClient()

    monkeypatch.setattr(cpp_tools, "session_scope", fake_scope)
    monkeypatch.setattr(cpp_tools, "resolve_app", fake_resolve_app)
    monkeypatch.setattr(cpp_tools, "_get_asc_client_for_app", fake_client)
    monkeypatch.setattr(cpp_tools, "ASCCustomProductPageService", FakeService)

    tool = await mcp.get_tool("cpp_update")
    with pytest.raises(json.JSONDecodeError):
        await tool.run({"app_id": 1, "cpp_id": "c1", "name": "x"})
