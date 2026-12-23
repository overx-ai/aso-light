"""Bug 058: a clone that raises is marked failed, and nothing starts a second clone beside a running one."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import anyio
import pytest
from fastapi import HTTPException
from fastmcp.exceptions import ToolError
from sqlalchemy import select, update

from app.api.v1 import clone as clone_api
from app.db.session import async_session_factory
from app.mcp import context as mcp_context
from app.mcp.tools import swap as swap_tools
from app.models.clone_operation import CloneOperation
from app.models.subscription import Subscription
from app.services.asc.errors import ASC_KEY_REJECTED_DETAIL, ASCAPIError
from tests._async_harness import run_async
from tests.test_clone_operation_committed_first import (
    ENTRYPOINTS,
    NEW_PRODUCT_ID,
    _CompletingCloner,
    _seed,
    _wire_fakes,
)

each_entrypoint = pytest.mark.parametrize("entrypoint", ENTRYPOINTS, ids=lambda fn: fn.__name__.lstrip("_"))


def _raising_cloner(error: Exception) -> type:
    class Cloner(_CompletingCloner):
        async def clone(self, **_: object) -> dict:
            raise error

    return Cloner


async def _seed_as_user(monkeypatch) -> dict[str, int]:
    ids = await _seed()
    for module in (mcp_context, swap_tools):
        monkeypatch.setattr(module, "get_user_id", lambda: ids["user"])
    return ids


async def _operations(app_id: int) -> list[CloneOperation]:
    async with async_session_factory() as session:
        rows = await session.scalars(
            select(CloneOperation).where(CloneOperation.app_id == app_id).order_by(CloneOperation.id)
        )
        return list(rows)


@each_entrypoint
def test_a_clone_apple_refuses_is_failed_with_the_reason(entrypoint, monkeypatch):
    refusal = ASCAPIError(401, {"errors": [{"detail": "NOT_AUTHORIZED"}]})
    _wire_fakes(monkeypatch, _raising_cloner(refusal))

    async def go():
        ids = await _seed_as_user(monkeypatch)
        with pytest.raises((HTTPException, ASCAPIError)) as error:
            await entrypoint(ids)
        return error.value, await _operations(ids["app"])

    error, (op,) = run_async(go())
    assert (op.status, op.error_log_json) == ("failed", [ASC_KEY_REJECTED_DETAIL])
    # MCP: the middleware turns Apple's error into the same text.
    assert error is refusal or (error.status_code, error.detail) == (502, ASC_KEY_REJECTED_DETAIL)


@pytest.mark.parametrize("entrypoint", [ENTRYPOINTS[0], ENTRYPOINTS[3]], ids=["rest", "mcp"])
def test_a_failure_after_the_clone_keeps_the_new_product_and_hides_raw_errors(entrypoint, monkeypatch):
    _wire_fakes(monkeypatch, _CompletingCloner)

    async def broken(*_args):
        raise RuntimeError("secret")

    monkeypatch.setattr(clone_api, "_get_rc_credential", broken)

    async def go():
        ids = await _seed_as_user(monkeypatch)
        with pytest.raises((HTTPException, ToolError)) as error:
            await entrypoint(ids)
        return error.value, await _operations(ids["app"])

    error, (op,) = run_async(go())
    assert (op.status, op.target_asc_id) == ("failed", "asc-new")
    assert op.error_log_json == [clone_api.CLONE_BROKE_OFF_DETAIL]
    assert getattr(error, "detail", str(error)) == clone_api.CLONE_BROKE_OFF_DETAIL


def test_a_cancelled_clone_is_failed(monkeypatch):
    class Cloner(_CompletingCloner):
        async def clone(self, **_: object) -> dict:
            scope.cancel()
            await asyncio.sleep(0)
            raise AssertionError("not cancelled")

    _wire_fakes(monkeypatch, Cloner)

    async def go():
        nonlocal scope
        ids = await _seed_as_user(monkeypatch)
        with anyio.CancelScope() as scope:
            await ENTRYPOINTS[2](ids)
        return await _operations(ids["app"])

    scope = None
    (op,) = run_async(go())
    assert (op.status, op.error_log_json) == ("failed", [clone_api.CLONE_CANCELLED_DETAIL])


def test_a_result_that_cannot_be_saved_does_not_stay_running(monkeypatch):
    _wire_fakes(monkeypatch, _CompletingCloner)
    finalize = clone_api.finalize_swap

    async def then_the_commit_fails(*, session, **kwargs):
        health = await finalize(session=session, **kwargs)
        commit = session.commit

        async def fail_once():
            session.commit = commit
            raise RuntimeError("disk full")

        session.commit = fail_once
        return health

    monkeypatch.setattr(clone_api, "finalize_swap", then_the_commit_fails)

    async def go():
        ids = await _seed_as_user(monkeypatch)
        with pytest.raises(HTTPException):
            await ENTRYPOINTS[0](ids)
        return await _operations(ids["app"])

    (op,) = run_async(go())
    assert (op.status, op.target_asc_id) == ("failed", "asc-new")


async def _add_running(ids: dict[str, int], *, idle: timedelta) -> int:
    async with async_session_factory() as session:
        source = await session.get_one(Subscription, ids["sub"])
        op = CloneOperation.pending(
            app_id=ids["app"], user_id=ids["user"], source_kind="subscription", source_local_id=source.id,
            source_asc_id=source.asc_subscription_id, source_product_id="old", target_product_id=NEW_PRODUCT_ID, scope_json={},
            swap_revenuecat=False, new_name=None,
        )
        op.status = "running"
        session.add(op)
        await session.flush()
        await session.execute(
            update(CloneOperation)
            .where(CloneOperation.id == op.id)
            .values(updated_at=datetime.now(timezone.utc) - idle)
        )
        await session.commit()
        return op.id


async def _retry(ids: dict[str, int], op_id: int) -> None:
    async with async_session_factory() as session:
        await clone_api.retry_clone_operation(
            app_id=ids["app"], op_id=op_id, current_user={"user_id": str(ids["user"])}, session=session,
        )
        await session.commit()


async def _statuses_after(run, idle: timedelta, monkeypatch) -> list[str]:
    ids = await _seed_as_user(monkeypatch)
    op_id = await _add_running(ids, idle=idle)
    await (_retry(ids, op_id) if run is _retry else run(ids))
    return [op.status for op in await _operations(ids["app"])]


@pytest.mark.parametrize("run", [*ENTRYPOINTS, _retry], ids=lambda fn: fn.__name__.lstrip("_"))
def test_nothing_starts_beside_a_running_clone(run, monkeypatch):
    _wire_fakes(monkeypatch, _raising_cloner(AssertionError("a second clone started")))

    with pytest.raises((HTTPException, ToolError)) as refused:
        run_async(_statuses_after(run, clone_api.CLONE_STALE_AFTER - timedelta(minutes=5), monkeypatch))

    assert getattr(refused.value, "status_code", 409) == 409
    assert "still running" in getattr(refused.value, "detail", str(refused.value))


def test_a_clone_that_died_can_be_retried(monkeypatch):
    _wire_fakes(monkeypatch, _CompletingCloner)

    statuses = run_async(
        _statuses_after(_retry, clone_api.CLONE_STALE_AFTER + timedelta(minutes=5), monkeypatch)
    )

    assert statuses == ["running", "done"]
