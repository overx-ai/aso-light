"""Bug 064: a clone that failed at Apple must not be put on RevenueCat's live packages."""

from __future__ import annotations

import pytest

from app.api.v1 import clone as clone_api
from app.mcp import context as mcp_context
from app.mcp.tools import swap as swap_tools
from app.schemas.clone import CloneOperationOut, CloneRequest
from tests._async_harness import run_async
from tests.test_clone_operation_committed_first import _FakeASCClient, _seed

NEW_PRODUCT_ID = "com.example.gated.v2"
PRICE_ERROR = "prices[US]: 409 conflict"
SKIPPED_STEP = {
    "name": "swap", "status": "skipped", "detail": "ASC clone incomplete — retry the operation",
}


class _Cloner:
    errors: list[str] = []

    def __init__(self, **_: object) -> None:
        pass

    async def clone(self, **_: object) -> dict:
        return {"target_asc_id": "asc-new", "steps": [], "errors": list(self.errors)}


class _RCClient:
    async def __aenter__(self) -> _RCClient:
        return self

    async def __aexit__(self, *_: object) -> None:
        return None


class _RCSwap:
    calls: list[dict] = []

    def __init__(self, *_: object) -> None:
        pass

    async def swap(self, **kwargs: object) -> dict:
        self.calls.append(kwargs)
        return {"steps": {"find_old_product": {"status": "done"}}, "errors": []}


@pytest.fixture
def ids(monkeypatch) -> dict[str, int]:
    async def _asc_client(app, session):
        return _FakeASCClient()

    async def _rc_cred(app, user_id, session):
        return type("RCCred", (), {"rc_app_id": "rc-app"})()

    for module in (clone_api, swap_tools):
        monkeypatch.setattr(module, "_get_asc_client_for_app", _asc_client)
        monkeypatch.setattr(module, "SubscriptionCloner", _Cloner)
        monkeypatch.setattr(module, "IAPCloner", _Cloner)
    monkeypatch.setattr(clone_api, "_get_rc_credential", _rc_cred)
    monkeypatch.setattr(clone_api, "RevenueCatProductSwap", _RCSwap)
    monkeypatch.setattr(
        clone_api.RevenueCatClient, "from_credential", classmethod(lambda cls, cred: _RCClient()),
    )
    monkeypatch.setattr(_RCSwap, "calls", [])
    monkeypatch.setattr(_Cloner, "errors", [PRICE_ERROR])

    seeded = run_async(_seed())
    for module in (mcp_context, swap_tools):
        monkeypatch.setattr(module, "get_user_id", lambda: seeded["user"])
    return seeded


async def _rest_clone(ids: dict[str, int]) -> CloneOperationOut:
    from app.db.session import async_session_factory

    async with async_session_factory() as session:
        out = await clone_api.clone_subscription(
            app_id=ids["app"], sub_id=ids["sub"],
            body=CloneRequest(new_product_id=NEW_PRODUCT_ID, swap_revenuecat=True),
            current_user={"user_id": str(ids["user"])}, session=session,
        )
        await session.commit()
        return out


async def _rest_retry(ids: dict[str, int], op_id: int) -> CloneOperationOut:
    from app.db.session import async_session_factory

    async with async_session_factory() as session:
        return await clone_api.retry_clone_operation(
            app_id=ids["app"], op_id=op_id,
            current_user={"user_id": str(ids["user"])}, session=session,
        )


async def _mcp_swap(ids: dict[str, int]) -> CloneOperationOut:
    return await swap_tools.swap_iap(
        app_id=ids["app"], iap_id=ids["iap"], new_product_id=NEW_PRODUCT_ID, swap_revenuecat=True,
    )


@pytest.mark.parametrize("swap", [_rest_clone, _mcp_swap], ids=["rest", "mcp"])
def test_a_failed_clone_leaves_revenuecat_alone(ids, swap):
    result = run_async(swap(ids))

    assert _RCSwap.calls == []
    assert [s.model_dump(exclude_none=True) for s in result.revenuecat_steps] == [SKIPPED_STEP]
    assert result.status == "partial"


def test_the_mcp_checklist_does_not_advise_attaching_the_incomplete_product(ids):
    checklist = "\n".join(run_async(_mcp_swap(ids)).ios_checklist)

    assert clone_api.RC_SWAP_GATED_WARNING in checklist
    assert "attach the new productId" not in checklist


def test_a_retry_that_completes_the_clone_then_swaps_revenuecat(ids, monkeypatch):
    failed = run_async(_rest_clone(ids))
    monkeypatch.setattr(_Cloner, "errors", [])

    retried = run_async(_rest_retry(ids, failed.id))

    assert len(_RCSwap.calls) == 1
    assert [s.name for s in retried.revenuecat_steps] == ["find_old_product"]
    assert retried.status == "done"


@pytest.mark.parametrize("rc_connected", [False, True])
def test_the_checklist_does_not_say_to_ship_a_product_that_was_not_copied(ids, monkeypatch, rc_connected):
    """Bug 157: without RevenueCat, or without asking for its swap, nothing mentioned the failure."""
    async def _no_cred(app, user_id, session):
        return None

    if not rc_connected:
        monkeypatch.setattr(clone_api, "_get_rc_credential", _no_cred)
    monkeypatch.setattr(_Cloner, "errors", [PRICE_ERROR, "prices[DE]: 409", "screenshot: 500"])

    result = run_async(swap_tools.swap_iap(app_id=ids["app"], iap_id=ids["iap"], new_product_id=NEW_PRODUCT_ID))

    stop = result.ios_checklist[0]
    assert stop.startswith("Do not change iOS yet")
    assert "(prices, screenshot)" in stop and "clone_retry_operation" in stop
    checklist = "\n".join(result.ios_checklist)
    assert "PATH 3" not in checklist and "Attach the new productId" not in checklist
    assert "Verify in sandbox" not in checklist
    assert ("a retry does not update it either" in checklist) is rc_connected


def test_without_revenuecat_a_complete_clone_still_says_to_ship(ids, monkeypatch):
    async def _no_cred(app, user_id, session):
        return None

    monkeypatch.setattr(clone_api, "_get_rc_credential", _no_cred)
    monkeypatch.setattr(_Cloner, "errors", [])

    result = run_async(swap_tools.swap_iap(app_id=ids["app"], iap_id=ids["iap"], new_product_id=NEW_PRODUCT_ID))

    assert "PATH 3" in "\n".join(result.ios_checklist)
