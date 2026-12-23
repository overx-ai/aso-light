"""Bug 107: a saved setting is stored, or the save says that it is not."""

from __future__ import annotations

from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.api.v1 import revenuecat as routes
from app.mcp.server import mcp
from app.mcp.tools import revenuecat as tools
from app.models.app import App
from app.models.revenuecat_credential import RevenueCatCredential
from app.schemas.availability import AppAvailabilityUpdateRequest


@pytest.fixture(params=["rest", "mcp"])
def patch_credential(request, monkeypatch):
    app = App(id=1, revenuecat_credential_id=3)
    cred = RevenueCatCredential(
        id=3, user_id=1, name="Old", project_id="proj_1", rc_app_id="app_1", secret_key_encrypted="stored",
    )
    cred.created_at = "2026-01-01T00:00:00Z"

    class _Session:
        async def execute(self, _query):
            return SimpleNamespace(scalar_one_or_none=lambda: cred)

        async def flush(self) -> None:
            return None

    async def resolve(*_args):
        return app

    @asynccontextmanager
    async def scope():
        yield _Session()

    async def run(**changes) -> RevenueCatCredential:
        if request.param == "mcp":
            monkeypatch.setattr(tools, "session_scope", scope)
            monkeypatch.setattr(tools, "get_user_id", lambda: 1)
            monkeypatch.setattr(tools, "resolve_app", resolve)
            # A tool argument that is null counts as "not given".
            arguments = {name: "" if value is None else value for name, value in changes.items()}
            await (await mcp.get_tool("revenuecat_update_credential")).run({"app_id": 1, **arguments})
        else:
            monkeypatch.setattr(routes, "_get_verified_app", resolve)
            await routes.update_credential(
                1, routes.RevenueCatCredentialUpdate(**changes), {"user_id": "1"}, _Session(),
            )
        return cred

    return run


async def test_an_update_without_a_key_keeps_the_key_and_the_rest(patch_credential):
    cred = await patch_credential(name="New")

    assert (cred.name, cred.project_id, cred.rc_app_id) == ("New", "proj_1", "app_1")
    assert cred.secret_key_encrypted == "stored"


async def test_an_update_can_clear_the_revenuecat_app(patch_credential):
    cred = await patch_credential(rc_app_id=None)

    assert (cred.rc_app_id, cred.name, cred.secret_key_encrypted) == (None, "Old", "stored")


async def test_an_update_refuses_a_blank_project(patch_credential):
    with pytest.raises(ValidationError):
        await patch_credential(project_id=" ")


async def test_a_blank_key_keeps_the_stored_one(patch_credential):
    assert (await patch_credential(secret_key=" ")).secret_key_encrypted == "stored"


def test_an_availability_update_refuses_the_flag_it_cannot_change():
    with pytest.raises(ValidationError):
        AppAvailabilityUpdateRequest(disabled_territories=[], available_in_new_territories=False)
