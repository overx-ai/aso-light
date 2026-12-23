"""Bug 123: a clone continues only on a product that an earlier run of the same clone made."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import update

from app.api.v1 import clone as clone_api
from app.mcp import context as mcp_context
from app.mcp.tools import swap as swap_tools
from app.db.session import engine
from app.models.clone_operation import CloneOperation
from app.schemas.clone import CloneOperationOut, CloneRequest, CloneScope
from app.services.asc.clone import PRODUCT_ID_TAKEN_DETAIL
from app.services.asc.errors import ASCAPIError, ASCNetworkError
from tests._async_harness import run_async
from tests.test_clone_operation_committed_first import (
    _FakeASCClient,
    _mcp_iap,
    _mcp_subscription,
    _ProcessKilled,
    _rest_iap,
    _rest_subscription,
    _seed,
    NEW_PRODUCT_ID,
)

MADE, FOREIGN = "made-by-clone", "foreign"
NOTHING = CloneScope(**dict.fromkeys(CloneScope.model_fields, False))


class _Apple:
    """Products by id. Any write but a create is an AttributeError."""

    def __init__(self) -> None:
        self.products: dict[str, str] = {}
        self.create_fails: ASCAPIError | None = None
        self.appears_despite_error = False
        self.creates = 0

    async def list_subscriptions(self, _parent_id: str) -> list[dict]:
        return [{"id": asc_id, "attributes": {"productId": pid}} for pid, asc_id in self.products.items()]

    list_iaps = list_subscriptions

    async def get_subscription_detail(self, _asc_id: str) -> dict:
        return {"attributes": {}}

    get_iap_detail = get_subscription_detail

    async def _create(self, product_id: str) -> None:
        self.creates += 1
        if self.create_fails and not self.appears_despite_error:
            raise self.create_fails
        self.products[product_id] = MADE
        if self.create_fails:
            raise self.create_fails

    async def create_subscription(self, *, product_id: str, **_: object) -> dict:
        await self._create(product_id)
        return {"data": {"id": MADE}}

    async def create_iap(self, *, product_id: str, **_: object) -> dict:
        await self._create(product_id)
        return {"id": MADE}

    async def monthly_plan_territories(self, _asc_id: str, on: str | None = None) -> set[str]:
        return set()


class _World:
    def __init__(self, monkeypatch) -> None:
        self.apple = _Apple()
        self.ids = run_async(_seed())

        async def _client(app, session):
            return _FakeASCClient()

        for module in (clone_api, swap_tools):
            monkeypatch.setattr(module, "_get_asc_client_for_app", _client)
            monkeypatch.setattr(module, "ASCPricingService", lambda _client: self.apple)
        for module in (mcp_context, swap_tools):
            monkeypatch.setattr(module, "get_user_id", lambda: self.ids["user"])

    def clone(self, kind: str) -> CloneOperationOut:
        return run_async(self._clone(kind))

    async def _clone(self, kind: str) -> CloneOperationOut:
        from app.db.session import async_session_factory

        route = {"sub": clone_api.clone_subscription, "iap": clone_api.clone_iap}[kind]
        async with async_session_factory() as session:
            out = await route(
                app_id=self.ids["app"], body=CloneRequest(new_product_id=NEW_PRODUCT_ID, scope=NOTHING),
                current_user={"user_id": str(self.ids["user"])}, session=session, **{f"{kind}_id": self.ids[kind]},
            )
            await session.commit()
            return out

    def operations(self) -> list[CloneOperationOut]:
        async def go():
            from app.db.session import async_session_factory

            async with async_session_factory() as session:
                return await clone_api.list_clone_operations(
                    self.ids["app"], {"user_id": str(self.ids["user"])}, session,
                )

        return run_async(go())

    def rewrite_steps(self, steps: list[dict]) -> None:
        async def go():
            async with engine.begin() as connection:
                await connection.execute(
                    update(CloneOperation)
                    .where(CloneOperation.app_id == self.ids["app"])
                    .values(asc_steps_json=steps)
                )

        run_async(go())


@pytest.fixture
def world(monkeypatch) -> _World:
    return _World(monkeypatch)


@pytest.mark.parametrize(
    "entrypoint", [_rest_subscription, _rest_iap, _mcp_subscription, _mcp_iap],
    ids=lambda fn: fn.__name__.lstrip("_"),
)
def test_a_foreign_product_is_refused_every_time(world, entrypoint):
    world.apple.products[NEW_PRODUCT_ID] = FOREIGN

    run_async(entrypoint(world.ids))
    run_async(entrypoint(world.ids))

    operations = world.operations()
    assert [(op.status, op.target_asc_id) for op in operations] == [("failed", None)] * 2
    assert all(PRODUCT_ID_TAKEN_DETAIL in op.error_log[0] for op in operations)
    assert world.apple.creates == 0


@pytest.mark.parametrize("kind", ["sub", "iap"])
@pytest.mark.parametrize("first_run", ["finished", "died"])
def test_a_clone_continues_on_the_product_it_made(world, monkeypatch, kind, first_run):
    if first_run == "died":
        kinds = {"sub": clone_api.SubscriptionCloner, "iap": clone_api.IAPCloner}
        real_clone = kinds[kind].clone

        async def _die(self, **kwargs):
            await real_clone(self, **kwargs)
            raise _ProcessKilled

        with monkeypatch.context() as patch:
            patch.setattr(kinds[kind], "clone", _die)
            with pytest.raises(_ProcessKilled):
                world.clone(kind)
        monkeypatch.setattr(clone_api, "CLONE_STALE_AFTER", timedelta(0))
    else:
        world.clone(kind)

    again = world.clone(kind)

    assert (again.status, again.target_asc_id) == ("done", MADE)
    assert world.apple.creates == 1


@pytest.mark.parametrize("kind", ["sub", "iap"])
def test_a_product_whose_creation_answer_was_lost_is_used(world, kind):
    world.apple.create_fails = ASCNetworkError(TimeoutError())
    world.apple.appears_despite_error = True

    assert world.clone(kind).target_asc_id == MADE


@pytest.mark.parametrize("kind", ["sub", "iap"])
def test_a_refused_creation_claims_no_product_made_by_hand_later(world, kind):
    world.apple.create_fails = ASCAPIError(409, {"errors": [{"detail": "name taken"}]})
    assert "name taken" in world.clone(kind).error_log[0]
    world.apple.products[NEW_PRODUCT_ID] = FOREIGN

    assert PRODUCT_ID_TAKEN_DETAIL in world.clone(kind).error_log[0]


@pytest.mark.parametrize("kind", ["sub", "iap"])
def test_a_product_someone_else_made_during_a_refused_creation_is_not_used(world, kind):
    world.apple.create_fails = ASCAPIError(409, {"errors": [{"detail": "id taken"}]})
    world.apple.appears_despite_error = True

    refused = world.clone(kind)

    assert (refused.status, refused.target_asc_id) == ("failed", None)
    assert "id taken" in refused.error_log[0]


@pytest.mark.parametrize("kind", ["sub", "iap"])
def test_an_id_stored_by_a_run_that_only_found_the_product_is_no_proof(world, kind):
    world.clone(kind)
    world.rewrite_steps([{"name": "create", "status": "done", "detail": f"already exists asc_id={MADE}"}])

    assert PRODUCT_ID_TAKEN_DETAIL in world.clone(kind).error_log[0]
