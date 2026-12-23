"""Bug 022: a clone retry replays the original ``swap_revenuecat`` and
``new_name`` instead of rewiring RevenueCat nobody asked for; a REST clone
that never mentions ``swap_revenuecat`` does not rewire it either."""

from __future__ import annotations

import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))
sys.path.insert(0, str(TESTS_DIR.parent))

import app.models  # noqa: F401,E402
import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from _async_harness import run_async  # noqa: E402

from app.api.v1 import clone as clone_api  # noqa: E402
from app.models.clone_operation import CloneOperation  # noqa: E402
from app.schemas.clone import CloneRequest  # noqa: E402


class _FakeASCClient:
    async def close(self) -> None:
        return None


class _FakeCloner:
    calls: list[dict] = []

    def __init__(self, **_: object) -> None:
        pass

    async def clone(self, *, source, new_product_id, new_name, scope) -> dict:
        _FakeCloner.calls.append({"new_name": new_name})
        return {
            "target_asc_id": "sub-new",
            "steps": [],
            "errors": [],
        }


class _FakeRCClient:
    async def __aenter__(self) -> "_FakeRCClient":
        return self

    async def __aexit__(self, *_: object) -> None:
        return None


class _FakeRCSwap:
    calls: list[dict] = []

    def __init__(self, *_: object) -> None:
        pass

    async def swap(self, **kwargs: object) -> dict:
        _FakeRCSwap.calls.append(kwargs)
        return {"steps": [], "errors": []}


def _wire_fakes(monkeypatch) -> None:
    _FakeCloner.calls = []
    _FakeRCSwap.calls = []

    async def _asc_client(app, session):
        return _FakeASCClient()

    async def _rc_cred(app, user_id, session):
        return type("RCCred", (), {"rc_app_id": "rc-app"})()

    monkeypatch.setattr(clone_api, "_get_asc_client_for_app", _asc_client)
    monkeypatch.setattr(clone_api, "_get_rc_credential", _rc_cred)
    monkeypatch.setattr(clone_api, "SubscriptionCloner", _FakeCloner)
    monkeypatch.setattr(clone_api, "RevenueCatProductSwap", _FakeRCSwap)
    monkeypatch.setattr(
        clone_api.RevenueCatClient, "from_credential",
        classmethod(lambda cls, cred: _FakeRCClient()),
    )


async def _seed() -> tuple[int, int, int]:
    from app.db.base import Base
    from app.db.session import async_session_factory, engine
    from app.models.app import App
    from app.models.credential import ASCCredential
    from app.models.subscription import Subscription, SubscriptionGroup
    from app.models.user import User

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as session:
        user = User(email=f"retry-{suffix}@example.com", password_hash="x", name="R")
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
            bundle_id=f"com.example.retry.{suffix}", name="Retry", platform="ios",
        )
        session.add(app)
        await session.flush()
        group = SubscriptionGroup(app_id=app.id, asc_group_id=f"g-{suffix}", name="P")
        session.add(group)
        await session.flush()
        sub = Subscription(
            group_id=group.id, asc_subscription_id=f"sub-{suffix}", name="Sub",
            product_id=f"com.example.retry.{suffix}.a",
        )
        session.add(sub)
        await session.commit()
        return user.id, app.id, sub.id


async def _clone(body: CloneRequest):
    from app.db.session import async_session_factory

    user_id, app_id, sub_id = await _seed()
    claims = {"user_id": str(user_id)}
    async with async_session_factory() as session:
        op = await clone_api.clone_subscription(
            app_id=app_id, sub_id=sub_id, body=body,
            current_user=claims, session=session,
        )
        await session.commit()
    return claims, app_id, op.id


async def _clone_then_retry(
    *, legacy_null_flags: bool, swap_revenuecat: bool = False,
) -> None:
    from sqlalchemy import update

    from app.db.session import async_session_factory

    claims, app_id, op_id = await _clone(
        CloneRequest(
            new_product_id="com.example.retry.v2",
            new_name="Renamed",
            swap_revenuecat=swap_revenuecat,
        )
    )
    async with async_session_factory() as session:
        if legacy_null_flags:
            await session.execute(
                update(CloneOperation)
                .where(CloneOperation.id == op_id)
                .values(swap_revenuecat=None, new_name=None)
            )
            await session.commit()
        await clone_api.retry_clone_operation(
            app_id=app_id, op_id=op_id, current_user=claims, session=session,
        )


def test_a_rest_clone_body_without_swap_revenuecat_never_swaps(monkeypatch):
    _wire_fakes(monkeypatch)
    body = CloneRequest.model_validate({"new_product_id": "com.example.retry.v2"})

    run_async(_clone(body))

    assert body.swap_revenuecat is False
    assert _FakeRCSwap.calls == []
    assert len(_FakeCloner.calls) == 1


def test_retry_of_an_opted_out_op_never_swaps_revenuecat(monkeypatch):
    _wire_fakes(monkeypatch)
    run_async(_clone_then_retry(legacy_null_flags=False))

    assert _FakeRCSwap.calls == []
    assert [c["new_name"] for c in _FakeCloner.calls] == ["Renamed", "Renamed"]


def test_retry_of_a_legacy_op_without_stored_flag_never_swaps_revenuecat(monkeypatch):
    _wire_fakes(monkeypatch)
    run_async(_clone_then_retry(legacy_null_flags=True))

    assert _FakeRCSwap.calls == []


def test_retry_of_an_opted_in_op_swaps_revenuecat_again(monkeypatch):
    _wire_fakes(monkeypatch)
    run_async(_clone_then_retry(legacy_null_flags=False, swap_revenuecat=True))

    assert len(_FakeRCSwap.calls) == 2


@pytest.mark.parametrize("apple_steps", [[], [{"name": "prices", "status": "done"}]], ids=["clone", "revenuecat-only"])
def test_a_retry_is_refused_when_the_id_now_belongs_to_another_product(monkeypatch, apple_steps):
    """Bug 109: SQLite gives a deleted product's id to the next one."""
    from sqlalchemy import update

    from app.db.session import async_session_factory

    _wire_fakes(monkeypatch)

    async def go():
        claims, app_id, op_id = await _clone(
            CloneRequest(new_product_id="com.example.retry.v2", swap_revenuecat=True),
        )
        _FakeCloner.calls.clear()
        _FakeRCSwap.calls.clear()
        async with async_session_factory() as session:
            await session.execute(
                update(CloneOperation).where(CloneOperation.id == op_id)
                .values(source_asc_id="sub-deleted", asc_steps_json=apple_steps)
            )
            await session.commit()
            with pytest.raises(HTTPException) as refused:
                await clone_api.retry_clone_operation(
                    app_id=app_id, op_id=op_id, current_user=claims, session=session,
                )
        return refused.value

    refused = run_async(go())
    assert refused.status_code == 409
    assert re.search(r"com\.example\.retry\.\w+\.a was deleted", refused.detail)
    assert (_FakeCloner.calls, _FakeRCSwap.calls) == ([], [])


@pytest.mark.parametrize(("stored", "shown"), [
    (("Pro 2027", False), ("Pro 2027", False)),
    (("Pro 2027", True), ("Pro 2027", True)),
    ((None, None), (None, False)),
], ids=["without-revenuecat", "with-revenuecat", "stored-before-these-choices"])
def test_an_operation_tells_the_name_and_revenuecat_choice_a_retry_uses(stored, shown):
    """Bug 124: the dialog showed its own defaults for an opened operation."""
    name, swap = stored
    op = CloneOperation.pending(
        app_id=1, user_id=1, source_kind="subscription", source_local_id=1, source_asc_id="s",
        source_product_id="old.id", target_product_id="new.id", scope_json={},
        swap_revenuecat=swap, new_name=name,
    )
    op.id, op.created_at = 1, datetime.now(timezone.utc)

    out = clone_api._row_to_out(op).model_dump()

    assert (out["new_name"], out["swap_revenuecat"]) == shown
