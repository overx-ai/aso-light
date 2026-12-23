"""Bug 108: neither rows nor access tokens of an Apple Ads key reach the next key with its id."""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import date
from urllib.parse import parse_qs

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

import app.mcp.tools.asa as asa_tools
from app.api.v1.asa import create_credential, delete_credential
from app.db.base import Base
from app.db.session import async_session_factory
from app.models.asa import ASAAdGroup, ASACredential, ASAMetricDaily, ASASyncOperation
from app.models.user import User
from app.schemas.asa import ASACredentialCreate
from tests._async_harness import run_async
from tests.test_asa_auth import _make_pem
from tests.test_asa_joins import _ensure_schema, _seed_world


@pytest.mark.parametrize("surface", ["rest", "mcp"])
def test_a_deleted_key_leaves_no_row_behind(monkeypatch, surface):
    async def go() -> list[str]:
        await _ensure_schema()
        async with async_session_factory() as session:
            _, adam_id, ad_group_id, user_id, credential_id = await _seed_world(session)
            session.add(ASAMetricDaily(
                dim_kind="AD_GROUP", dim_id=ad_group_id, app_adam_id=adam_id, credential_id=credential_id,
                date=date(2026, 12, 1), spend_currency="USD",
            ))
            session.add(ASASyncOperation(credential_id=credential_id, user_id=user_id, status="done"))
            await session.commit()

        async with async_session_factory() as session:
            if surface == "rest":
                await delete_credential(credential_id, {"user_id": str(user_id)}, session)
            else:
                @asynccontextmanager
                async def scope():
                    yield session

                monkeypatch.setattr(asa_tools, "session_scope", scope)
                monkeypatch.setattr(asa_tools, "get_user_id", lambda: user_id)
                await asa_tools.delete_credential(credential_id)
            await session.commit()

        async with async_session_factory() as session:
            assert await session.get(ASACredential, credential_id) is None
            assert await session.get(ASAAdGroup, ad_group_id) is None
            return [
                str(fk.parent)
                for table in Base.metadata.tables.values()
                for fk in table.foreign_keys
                if fk.column is ASACredential.__table__.c.id
                and await session.scalar(
                    select(func.count()).select_from(table).where(fk.parent == credential_id)
                )
            ]

    assert run_async(go()) == []


def test_a_key_never_uses_the_token_of_a_rejected_one(monkeypatch):
    """SQLite gives the id of the rolled-back row to the next key."""
    asked_with: list[str] = []

    def apple(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth2/token"):
            client_id = parse_qs(request.content.decode())["client_id"][0]
            return httpx.Response(200, json={"access_token": f"token-of-{client_id}", "expires_in": 3600})
        asked_with.append(request.headers["Authorization"])
        refused = asked_with[-1].endswith("rejected")
        return httpx.Response(403 if refused else 200, json={"data": []})

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient",
        lambda **kwargs: real_async_client(transport=httpx.MockTransport(apple), **kwargs),
    )

    async def add_key(client_id: str) -> int:
        async with async_session_factory() as session:
            user = User(email=f"asa-{uuid.uuid4().hex[:8]}@example.com", password_hash="x", name="Owner")
            session.add(user)
            await session.commit()
            body = ASACredentialCreate(
                name="Ads", client_id=client_id, team_id="team", key_id="kid", private_key_pem=_make_pem(),
            )
            out = await create_credential(body, {"user_id": str(user.id)}, session)
            await session.commit()
            return out.id

    async def go() -> None:
        await _ensure_schema()
        async with async_session_factory() as session:
            last_id = await session.scalar(select(func.max(ASACredential.id))) or 0
        with pytest.raises(HTTPException):
            await add_key("rejected")
        assert await add_key("mine") == last_id + 1, "the rejected key's id was not reused"

    run_async(go())
    assert asked_with == ["Bearer token-of-rejected", "Bearer token-of-mine"]
