"""Bug 062: live RevenueCat packages move only after Apple has approved the new product."""

from __future__ import annotations

from functools import partial

import httpx
import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.api.v1 import clone as clone_api
from app.api.v1 import revenuecat as revenuecat_api
from app.core.security import encrypt_value
from app.mcp import context as mcp_context
from app.mcp.tools import revenuecat as revenuecat_tools
from app.mcp.tools import swap as swap_tools
from app.models.app import App
from app.models.clone_operation import CloneOperation
from app.models.iap import InAppPurchase
from app.models.revenuecat_credential import RevenueCatCredential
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
from app.services.revenuecat.errors import REVENUECAT_KEY_UNREADABLE_DETAIL, RevenueCatKeyUnreadableError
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
REAL_FROM_CREDENTIAL = RevenueCatClient.__dict__["from_credential"]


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

    def clone(self, kind: str = "sub", new_product_id: str = NEW_PRODUCT_ID) -> CloneOperationOut:
        route = {"sub": clone_api.clone_subscription, "iap": clone_api.clone_iap}[kind]
        body = CloneRequest(new_product_id=new_product_id, swap_revenuecat=True)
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


@pytest.mark.parametrize(("state", "package", "status"), [
    ("WAITING_FOR_REVIEW", "prod_sub", "partial"), (APPROVED, "prod_new", "done"),
])
def test_a_failed_archive_is_repeated_alone(world, state, package, status):
    world.apple.fail("archive_source")
    failed = world.clone()
    world.apple.recover()
    world.apple.state = state

    op = world.retry(failed)

    assert [name for name, on in world.apple.scopes[-1].items() if on] == ["auto_archive"]
    assert world.rc.packages["pkg_sub"] == [package]
    assert op.status == status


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


def _disconnect(monkeypatch) -> None:
    async def _none(app, user_id, session):
        return None

    monkeypatch.setattr(clone_api, "_get_rc_credential", _none)


def _break_key(monkeypatch) -> None:
    async def _cred(app, user_id, session):
        return RevenueCatCredential(
            secret_key_encrypted="written-with-another-fernet-key", project_id="proj1", rc_app_id="app_ios",
        )

    monkeypatch.setattr(clone_api, "_get_rc_credential", _cred)
    monkeypatch.setattr(RevenueCatClient, "from_credential", REAL_FROM_CREDENTIAL)


@pytest.mark.parametrize(
    ("lose_key", "reason"),
    [(_disconnect, clone_api.RC_DISCONNECTED_DETAIL), (_break_key, REVENUECAT_KEY_UNREADABLE_DETAIL)],
    ids=["disconnected", "unreadable"],
)
def test_a_retry_without_a_usable_revenuecat_key_stays_unfinished(world, monkeypatch, lose_key, reason):
    waiting = world.clone()
    world.apple.state = APPROVED
    lose_key(monkeypatch)

    for _ in range(2):
        waiting = world.retry(waiting)

        assert waiting.status == "partial"
        assert [(s.name, s.status, s.detail) for s in waiting.revenuecat_steps] == [("swap", "failed", reason)]
        assert waiting.error_log == [f"revenuecat: swap: {reason}"]


def test_a_repeated_swap_does_not_say_to_ship_after_revenuecat_was_disconnected(world, monkeypatch):
    world.clone()
    _disconnect(monkeypatch)

    result = world.mcp_swap(swap_revenuecat=True)

    assert result.status == "partial"
    assert "PATH 3" not in "\n".join(result.ios_checklist)


async def _link_key(ids: dict[str, int], encrypted: str | None, rc_app_id: str | None = None) -> None:
    from app.db.session import async_session_factory

    async with async_session_factory() as session:
        app = await session.get(App, ids["app"])
        app.revenuecat_credential_id = None
        if encrypted is not None:
            cred = RevenueCatCredential(
                user_id=ids["user"], name="rc", project_id="proj1", secret_key_encrypted=encrypted,
                rc_app_id=rc_app_id,
            )
            session.add(cred)
            await session.flush()
            app.revenuecat_credential_id = cred.id
        await session.commit()


def test_a_first_run_that_broke_off_still_remembers_revenuecat(world, monkeypatch):
    async def _crash(**_):
        raise RuntimeError

    run_async(_link_key(world.ids, "any"))
    with monkeypatch.context() as patch:
        patch.setattr(world.apple, "clone", _crash)
        with pytest.raises(HTTPException):
            world.clone()
    run_async(_link_key(world.ids, None))
    _disconnect(monkeypatch)

    op = world.clone()

    assert (op.status, [s.detail for s in op.revenuecat_steps]) == ("partial", [clone_api.RC_DISCONNECTED_DETAIL])


def test_another_new_product_id_does_not_hide_the_lost_revenuecat(world, monkeypatch):
    world.clone()
    _disconnect(monkeypatch)

    assert world.clone(new_product_id=f"{NEW_PRODUCT_ID}.other").status == "partial"


@pytest.mark.parametrize("secret", ["sk_test\n", "sk_\u201ctest"])
def test_a_key_that_cannot_be_sent_is_unreadable(secret):
    cred = RevenueCatCredential(secret_key_encrypted=encrypt_value(secret), project_id="proj1")

    with pytest.raises(RevenueCatKeyUnreadableError) as caught:
        RevenueCatClient.from_credential(cred)

    assert str(caught.value) == REVENUECAT_KEY_UNREADABLE_DETAIL


def test_the_connection_test_reports_an_unreadable_key(world, monkeypatch):
    run_async(_link_key(world.ids, "written-with-another-fernet-key"))
    monkeypatch.setattr(RevenueCatClient, "from_credential", REAL_FROM_CREDENTIAL)

    answer = run_async(world.rest(revenuecat_api.test_credential))

    assert (answer.success, answer.message) == (False, REVENUECAT_KEY_UNREADABLE_DETAIL)


@pytest.mark.parametrize("transport", ["rest", "mcp"])
@pytest.mark.parametrize(("saved_app", "success"), [("app_ios", True), (None, True), ("", True), ("app_old_project", False)])
def test_the_connection_test_names_an_app_of_another_project(world, monkeypatch, transport, saved_app, success):
    run_async(_link_key(world.ids, "any", rc_app_id=saved_app))

    async def _apps(self):
        return [{"id": "app_ios"}]

    monkeypatch.setattr(RevenueCatClient, "list_apps", _apps)
    monkeypatch.setattr(revenuecat_tools, "get_user_id", lambda: world.ids["user"])
    call = {
        "rest": lambda: world.rest(revenuecat_api.test_credential),
        "mcp": lambda: revenuecat_tools.test_credential(world.ids["app"]),
    }[transport]

    answer = run_async(call())

    assert (answer.success, answer.apps_count) == (success, 1)
    assert ("app_old_project" in answer.message) is not success


def test_an_app_that_never_had_revenuecat_finishes_its_clone(world, monkeypatch):
    _disconnect(monkeypatch)

    op = world.clone()

    assert (op.status, op.revenuecat_steps, op.error_log) == ("done", [], [])
