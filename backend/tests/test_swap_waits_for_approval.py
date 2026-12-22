"""Bug 062: live RevenueCat packages move only after Apple has approved the new product."""

from __future__ import annotations

from functools import partial

import httpx
import pytest

from app.api.v1 import clone as clone_api
from app.mcp import context as mcp_context
from app.mcp.tools import swap as swap_tools
from app.models.iap import InAppPurchase
from app.models.subscription import Subscription
from app.schemas.clone import CloneOperationOut, CloneRequest
from app.services.asc.errors import ASCAPIError
from app.services.revenuecat import client as rc_client_module
from app.services.revenuecat.client import RevenueCatClient
from tests._async_harness import run_async
from tests.test_clone_operation_committed_first import _seed
from tests.test_revenuecat_client_shapes import _product, _RevenueCat

NEW_PRODUCT_ID = "com.example.waiting.v2"
TARGET_ASC_ID = "asc-new"
APPROVED = "APPROVED"
UNREADABLE = "unreadable"
NO_IOS_CHANGE = "no iOS code change required"
PACKAGE_STEPS = ("attach_to_packages", "detach_old_from_packages")


class _Apple:
    """Reports the new product's state and records every write."""

    BASE_URL = "https://apple.test/v1"

    def __init__(self) -> None:
        self.state: str | None = "WAITING_FOR_REVIEW"
        self.clones = 0
        self.writes: list[str] = []

    async def _get(self, path: str, params: dict | None = None) -> dict:
        assert TARGET_ASC_ID in path
        if self.state == UNREADABLE:
            raise ASCAPIError(500, {"errors": []})
        return {"data": {"id": TARGET_ASC_ID, "attributes": {"state": self.state} if self.state else {}}}

    async def _post(self, path: str, json: dict | None = None) -> dict:
        self.writes.append(path)
        return {}

    _patch = _delete = _post

    async def close(self) -> None:
        return None

    def cloner(self, **_: object) -> _Apple:
        return self

    async def clone(self, **_: object) -> dict:
        self.clones += 1
        return {
            "target_asc_id": TARGET_ASC_ID, "errors": [],
            "steps": [{"name": "prices", "status": "done"}],
        }


class _World:
    def __init__(self, ids: dict[str, int], apple: _Apple, rc: _RevenueCat) -> None:
        self.ids = ids
        self.apple = apple
        self.rc = rc

    async def rest(self, call, **kwargs) -> CloneOperationOut:
        from app.db.session import async_session_factory

        async with async_session_factory() as session:
            out = await call(
                app_id=self.ids["app"], current_user={"user_id": str(self.ids["user"])},
                session=session, **kwargs,
            )
            await session.commit()
            return out

    def clone(self, kind: str = "sub") -> CloneOperationOut:
        route = {"sub": clone_api.clone_subscription, "iap": clone_api.clone_iap}[kind]
        body = CloneRequest(new_product_id=NEW_PRODUCT_ID, swap_revenuecat=True)
        return run_async(self.rest(route, body=body, **{f"{kind}_id": self.ids[kind]}))

    def retry(self, op: CloneOperationOut) -> CloneOperationOut:
        return run_async(self.rest(clone_api.retry_clone_operation, op_id=op.id))

    def mcp_swap(self, *, swap_revenuecat: bool):
        return run_async(swap_tools.swap_subscription_product(
            app_id=self.ids["app"], subscription_id=self.ids["sub"],
            new_product_id=NEW_PRODUCT_ID, swap_revenuecat=swap_revenuecat,
        ))


async def _store_ids(ids: dict[str, int]) -> tuple[str, str]:
    from app.db.session import async_session_factory

    async with async_session_factory() as session:
        sub = await session.get(Subscription, ids["sub"])
        iap = await session.get(InAppPurchase, ids["iap"])
        return sub.product_id, iap.product_id


@pytest.fixture
def world(monkeypatch) -> _World:
    ids = run_async(_seed())
    sub_store_id, iap_store_id = run_async(_store_ids(ids))
    apple, rc = _Apple(), _RevenueCat()
    rc.products = [_product("prod_sub", sub_store_id), _product("prod_iap", iap_store_id)]
    rc.entitlements = {"ent_pro": ["prod_sub", "prod_iap"]}
    rc.offerings = {"off_main": ["pkg_sub", "pkg_iap"]}
    rc.packages = {"pkg_sub": ["prod_sub"], "pkg_iap": ["prod_iap"]}

    async def _asc_client(app, session):
        return apple

    async def _rc_cred(app, user_id, session):
        return type("RCCred", (), {"rc_app_id": "app_ios"})()

    for module in (clone_api, swap_tools):
        monkeypatch.setattr(module, "_get_asc_client_for_app", _asc_client)
        monkeypatch.setattr(module, "SubscriptionCloner", apple.cloner)
        monkeypatch.setattr(module, "IAPCloner", apple.cloner)
    for module in (mcp_context, swap_tools):
        monkeypatch.setattr(module, "get_user_id", lambda: ids["user"])
    monkeypatch.setattr(clone_api, "_get_rc_credential", _rc_cred)
    monkeypatch.setattr(
        RevenueCatClient, "from_credential", classmethod(lambda cls, cred: cls("sk_test", "proj1")),
    )
    monkeypatch.setattr(rc_client_module, "_MIN_REQUEST_INTERVAL", 0)
    monkeypatch.setattr(
        httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(rc)),
    )
    return _World(ids, apple, rc)


@pytest.mark.parametrize("state", ["WAITING_FOR_REVIEW", None, UNREADABLE])
def test_packages_wait_while_the_new_product_is_not_approved(world, state):
    world.apple.state = state

    op = world.clone()

    assert world.rc.packages == {"pkg_sub": ["prod_sub"], "pkg_iap": ["prod_iap"]}
    assert world.rc.entitlements["ent_pro"] == ["prod_sub", "prod_iap", "prod_new"]
    steps = {s.name: s for s in op.revenuecat_steps}
    for name in PACKAGE_STEPS:
        assert steps[name].status == "skipped"
        assert steps[name].total == 1
        assert steps[name].detail.startswith("1 package(s) still point to the old product")
    assert op.status == "partial"
    assert clone_api.RC_PACKAGES_WAITING_WARNING in op.error_log


def test_nothing_waits_when_no_package_carries_the_old_product(world):
    world.rc.packages["pkg_sub"] = []

    op = world.clone()

    assert op.status == "done"
    assert op.error_log == []


@pytest.mark.parametrize("kind", ["sub", "iap"])
def test_a_retry_after_approval_moves_the_packages_and_writes_nothing_at_apple(world, kind):
    waiting = world.clone(kind)
    world.apple.state = APPROVED

    op = world.retry(waiting)

    assert world.rc.packages[f"pkg_{kind}"] == ["prod_new"]
    assert world.apple.clones == 1
    assert world.apple.writes == []
    assert op.status == "done"
    assert [s.name for s in op.asc_steps] == ["prices"]


def test_an_approved_product_moves_the_packages_on_the_first_run(world):
    world.apple.state = APPROVED

    op = world.clone()

    assert world.rc.packages["pkg_sub"] == ["prod_new"]
    assert op.status == "done"


def test_the_checklist_says_what_to_do_while_packages_wait(world):
    result = world.mcp_swap(swap_revenuecat=True)

    checklist = "\n".join(result.ios_checklist)
    assert NO_IOS_CHANGE not in checklist
    assert "clone_retry_operation" in checklist
    assert "after Apple approves" in checklist


def test_the_checklist_does_not_claim_a_swap_nobody_asked_for(world):
    world.apple.state = APPROVED

    checklist = "\n".join(world.mcp_swap(swap_revenuecat=False).ios_checklist)

    assert world.rc.writes == []
    assert NO_IOS_CHANGE not in checklist
    assert "RevenueCat was not updated" in checklist
    assert "reported errors" not in checklist
