"""Bug 056: the CloneOperation row is committed as ``running`` before the
cloner's first Apple call, so a process death mid-clone leaves a record to
retry instead of an orphaned product at Apple."""

from __future__ import annotations

import sys
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))
sys.path.insert(0, str(TESTS_DIR.parent))

import app.models  # noqa: F401,E402

from _async_harness import run_async  # noqa: E402

from app.api.v1 import clone as clone_api  # noqa: E402
from app.mcp import context as mcp_context  # noqa: E402
from app.mcp.tools import swap as swap_tools  # noqa: E402
from app.schemas.clone import CloneRequest  # noqa: E402

NEW_PRODUCT_ID = "com.example.committed.v2"


class _ProcessKilled(BaseException):
    """Stands in for the server dying mid-clone: not an ``Exception``, so
    nothing in the request path gets to handle it."""


class _FakeASCClient:
    async def close(self) -> None:
        return None


class _DyingCloner:
    def __init__(self, **_: object) -> None:
        pass

    async def clone(self, **_: object) -> dict:
        raise _ProcessKilled


class _CompletingCloner:
    def __init__(self, **_: object) -> None:
        pass

    async def clone(self, **_: object) -> dict:
        return {"target_asc_id": "asc-new", "steps": [], "errors": []}


def _wire_fakes(monkeypatch, cloner: type) -> None:
    async def _asc_client(app, session):
        return _FakeASCClient()

    for module in (clone_api, swap_tools):
        monkeypatch.setattr(module, "_get_asc_client_for_app", _asc_client)
        monkeypatch.setattr(module, "SubscriptionCloner", cloner)
        monkeypatch.setattr(module, "IAPCloner", cloner)


async def _seed() -> dict[str, int]:
    from app.db.base import Base
    from app.db.session import async_session_factory, engine
    from app.models.app import App
    from app.models.credential import ASCCredential
    from app.models.iap import InAppPurchase
    from app.models.subscription import Subscription, SubscriptionGroup
    from app.models.user import User

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as session:
        user = User(email=f"first-{suffix}@example.com", password_hash="x", name="F")
        session.add(user)
        await session.flush()
        cred = ASCCredential(
            user_id=user.id, name="ASC", issuer_id=f"iss-{suffix}",
            key_id=f"key-{suffix}", private_key_encrypted="fixture",
        )
        session.add(cred)
        await session.flush()
        app = App(
            credential_id=cred.id, asc_app_id=f"adam-{suffix}",
            bundle_id=f"com.example.first.{suffix}", name="First", platform="ios",
        )
        session.add(app)
        await session.flush()
        group = SubscriptionGroup(app_id=app.id, asc_group_id=f"g-{suffix}", name="P")
        session.add(group)
        await session.flush()
        sub = Subscription(
            group_id=group.id, asc_subscription_id=f"sub-{suffix}", name="Sub",
            product_id=f"com.example.first.{suffix}.sub",
        )
        iap = InAppPurchase(
            app_id=app.id, asc_iap_id=f"iap-{suffix}", name="IAP",
            product_id=f"com.example.first.{suffix}.iap", iap_type="NON_CONSUMABLE",
        )
        session.add_all([sub, iap])
        await session.commit()
        return {"user": user.id, "app": app.id, "sub": sub.id, "iap": iap.id}


async def _rest(
    route: Callable[..., Awaitable[object]], id_arg: str, ids: dict[str, int],
) -> None:
    from app.db.session import async_session_factory

    async with async_session_factory() as session:
        await route(
            app_id=ids["app"],
            body=CloneRequest(new_product_id=NEW_PRODUCT_ID),
            current_user={"user_id": str(ids["user"])},
            session=session,
            **{id_arg: ids[id_arg.removesuffix("_id")]},
        )
        await session.commit()


async def _rest_subscription(ids: dict[str, int]) -> None:
    await _rest(clone_api.clone_subscription, "sub_id", ids)


async def _rest_iap(ids: dict[str, int]) -> None:
    await _rest(clone_api.clone_iap, "iap_id", ids)


async def _mcp_subscription(ids: dict[str, int]) -> None:
    await swap_tools.swap_subscription_product(
        app_id=ids["app"], subscription_id=ids["sub"], new_product_id=NEW_PRODUCT_ID,
    )


async def _mcp_iap(ids: dict[str, int]) -> None:
    await swap_tools.swap_iap(
        app_id=ids["app"], iap_id=ids["iap"], new_product_id=NEW_PRODUCT_ID,
    )


async def _statuses_seen_by_a_second_session(app_id: int) -> list[str]:
    from sqlalchemy import select

    from app.db.session import async_session_factory
    from app.models.clone_operation import CloneOperation

    async with async_session_factory() as session:
        res = await session.execute(
            select(CloneOperation.status).where(CloneOperation.app_id == app_id)
        )
        return list(res.scalars().all())


async def _run(entrypoint: Callable[[dict[str, int]], Awaitable[None]], monkeypatch) -> list[str]:
    ids = await _seed()
    for module in (mcp_context, swap_tools):
        monkeypatch.setattr(module, "get_user_id", lambda: ids["user"])
    try:
        await entrypoint(ids)
    except _ProcessKilled:
        pass
    return await _statuses_seen_by_a_second_session(ids["app"])


ENTRYPOINTS = [_rest_subscription, _rest_iap, _mcp_subscription, _mcp_iap]


@pytest.mark.parametrize("entrypoint", ENTRYPOINTS, ids=lambda fn: fn.__name__.lstrip("_"))
def test_a_clone_killed_mid_run_leaves_a_running_operation(entrypoint, monkeypatch):
    _wire_fakes(monkeypatch, _DyingCloner)

    assert run_async(_run(entrypoint, monkeypatch)) == ["running"]


@pytest.mark.parametrize("entrypoint", [_rest_subscription, _mcp_iap], ids=lambda fn: fn.__name__.lstrip("_"))
def test_a_clone_that_finishes_overwrites_the_running_status(entrypoint, monkeypatch):
    _wire_fakes(monkeypatch, _CompletingCloner)

    statuses = run_async(_run(entrypoint, monkeypatch))

    assert len(statuses) == 1
    assert statuses[0] in {"done", "partial"}


def test_a_clone_refused_before_any_apple_call_leaves_no_operation(monkeypatch):
    from fastapi import HTTPException

    _wire_fakes(monkeypatch, _DyingCloner)

    async def _undecryptable_key(app, session):
        raise HTTPException(status_code=400, detail="re-upload your .p8")

    monkeypatch.setattr(clone_api, "_get_asc_client_for_app", _undecryptable_key)

    async def go() -> list[str]:
        ids = await _seed()
        with pytest.raises(HTTPException):
            await _rest_subscription(ids)
        return await _statuses_seen_by_a_second_session(ids["app"])

    assert run_async(go()) == []
