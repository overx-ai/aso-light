"""Bug 062: live RevenueCat packages move only after Apple has approved the new product."""

from __future__ import annotations

from functools import partial

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.api.v1 import clone as clone_api
from app.mcp import context as mcp_context
from app.mcp.tools import swap as swap_tools
from app.models.clone_operation import CloneOperation
from app.models.iap import InAppPurchase
from app.models.subscription import Subscription
from app.schemas.clone import CloneOperationOut, CloneRequest, CloneScope
from app.services.asc.clone import (
    ARCHIVE_SKIPPED_DETAIL,
    IAPCloner,
    SubscriptionCloner,
)
from app.services.asc.errors import ASCAPIError
from app.services.revenuecat import client as rc_client_module
from app.services.revenuecat.client import RevenueCatClient
from tests._async_harness import run_async
from tests.test_clone_archive_gating import (
    ARCHIVE_ONLY_SCOPE,
    SOURCE_ASC_ID,
    _Pricing,
    _Session,
)
from tests.test_clone_operation_committed_first import _ProcessKilled, _seed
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
        self.scopes: list[dict] = []
        self.steps = [{"name": "prices", "status": "done"}]
        self.errors: list[str] = []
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

    @property
    def clones(self) -> int:
        return len(self.scopes)

    async def clone(self, *, scope: dict, **_: object) -> dict:
        self.scopes.append(scope)
        return {
            "target_asc_id": TARGET_ASC_ID, "errors": list(self.errors),
            "steps": list(self.steps),
        }

    def fail(self, step: str) -> None:
        self.steps = [{"name": "prices", "status": "done"}, {"name": step, "status": "failed"}]
        self.errors = [f"{step}: 500"]

    def recover(self) -> None:
        self.state = APPROVED
        self.steps = [{"name": "prices", "status": "done"}]
        self.errors = []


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


@pytest.mark.parametrize("break_link", ["unknown-to-revenuecat", "nothing-carries-it"])
def test_the_checklist_does_not_claim_a_swap_revenuecat_could_not_make(world, break_link):
    world.apple.state = APPROVED
    if break_link == "unknown-to-revenuecat":
        world.rc.products = []
    else:
        world.rc.entitlements["ent_pro"] = []
        world.rc.packages["pkg_sub"] = []

    checklist = "\n".join(world.mcp_swap(swap_revenuecat=True).ios_checklist)

    assert NO_IOS_CHANGE not in checklist
    assert clone_api.RC_NOTHING_SWITCHED_WARNING in checklist


def test_a_product_without_an_entitlement_is_reported_as_unfinished(world):
    world.apple.state = APPROVED
    world.rc.entitlements["ent_pro"] = []

    result = world.mcp_swap(swap_revenuecat=True)

    assert result.status == "partial"
    assert world.rc.packages["pkg_sub"] == ["prod_sub"]
    assert clone_api.RC_NO_ENTITLEMENT_WARNING in result.error_log
    assert clone_api.RC_PACKAGES_WAITING_WARNING not in result.error_log
    assert NO_IOS_CHANGE not in "\n".join(result.ios_checklist)


def test_the_clone_result_is_saved_before_revenuecat_is_called(world, monkeypatch):
    async def _die(self, **_: object) -> None:
        raise _ProcessKilled

    async def _saved_target() -> str | None:
        from app.db.session import async_session_factory

        async with async_session_factory() as session:
            return (await session.execute(
                select(CloneOperation.target_asc_id)
                .where(CloneOperation.app_id == world.ids["app"])
            )).scalar_one()

    monkeypatch.setattr(clone_api.RevenueCatProductSwap, "swap", _die)

    with pytest.raises(_ProcessKilled):
        world.clone()

    assert run_async(_saved_target()) == TARGET_ASC_ID


@pytest.mark.parametrize(
    ("step", "detail", "clones"),
    [
        ("archive_source", ARCHIVE_SKIPPED_DETAIL, 2),
        ("price_schedule", "source has no prices", 1),
        ("screenshot", "no source screenshot", 1),
    ],
)
def test_a_retry_repeats_the_clone_only_for_a_repairable_skip(world, step, detail, clones):
    world.apple.steps = [{"name": step, "status": "skipped", "detail": detail}]

    world.retry(world.clone("iap"))

    assert world.apple.clones == clones


@pytest.mark.parametrize("step", ["price_schedule", "screenshot"])
def test_what_apple_requires_for_an_approval_was_added_by_hand_and_does_not_run_after_it(world, step):
    world.apple.steps = [{"name": step, "status": "failed", "detail": "server error"}]
    waiting = world.clone("iap")
    world.apple.state = APPROVED

    op = world.retry(waiting)

    assert world.apple.clones == 1
    assert world.rc.packages["pkg_iap"] == ["prod_new"]
    assert op.status == "done"
    assert [(s.status, s.detail) for s in op.asc_steps] == [("skipped", clone_api.ADDED_BY_HAND_DETAIL)]


def test_a_failed_copy_onto_an_approved_product_is_named_and_not_repeated(world):
    world.apple.fail("localizations")
    failed = world.clone()
    world.apple.recover()

    with pytest.raises(HTTPException) as refused:
        world.retry(failed)

    assert refused.value.status_code == 409
    assert "never completed: localizations." in refused.value.detail
    assert world.apple.clones == 1
    assert world.rc.writes == []


def test_a_failed_archive_is_repeated_alone_after_the_approval(world):
    world.apple.fail("archive_source")
    failed = world.clone()
    world.apple.recover()

    op = world.retry(failed)

    assert [name for name, on in world.apple.scopes[-1].items() if on] == ["auto_archive"]
    assert world.rc.packages["pkg_sub"] == ["prod_new"]
    assert op.status == "done"


class _ApprovedTarget(_Pricing):
    """Has no write but the availability one, so any other write is an AttributeError."""

    async def list_subscriptions(self, group_id: str) -> list[dict]:
        return [{
            "id": TARGET_ASC_ID, "attributes": {"productId": NEW_PRODUCT_ID, "state": APPROVED},
        }]

    list_iaps = list_subscriptions
    get_iap_detail = _Pricing.get_subscription_detail


@pytest.mark.parametrize("kind", ["sub", "iap"])
async def test_a_clone_never_writes_to_an_approved_product(kind):
    pricing = _ApprovedTarget()
    cloner, source = {
        "sub": (SubscriptionCloner, Subscription(asc_subscription_id=SOURCE_ASC_ID, group_id=1)),
        "iap": (IAPCloner, InAppPurchase(asc_iap_id=SOURCE_ASC_ID)),
    }[kind]

    result = await cloner(pricing, _Session(), app_id=1, app_asc_id="a", operation=CloneOperation()).clone(
        source, NEW_PRODUCT_ID, None, scope=CloneScope(auto_archive=True).model_dump(),
    )

    assert pricing.availability_posts == []
    assert len(result["errors"]) == 1
    assert "past Apple's review" in result["errors"][0]


async def test_the_old_product_can_still_be_archived_after_the_approval():
    pricing = _ApprovedTarget()
    source = Subscription(asc_subscription_id=SOURCE_ASC_ID, group_id=1)

    result = await SubscriptionCloner(pricing, _Session(), app_id=1, app_asc_id="a", operation=CloneOperation()).clone(
        source, NEW_PRODUCT_ID, None, scope={**ARCHIVE_ONLY_SCOPE, "group_availability": False},
    )

    assert result["errors"] == []
    assert pricing.availability_posts == [(SOURCE_ASC_ID, [])]
