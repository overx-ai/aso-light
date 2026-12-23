"""Bug 102: a product that also sells the monthly plan is not taken off sale by its clone."""
from __future__ import annotations

import pytest

from app.api.v1 import clone as clone_api
from app.mcp.tools import swap as swap_tools
from app.models.subscription import Subscription
from app.schemas.clone import CloneRequest, CloneScope
from app.services.asc.clone import (
    ARCHIVE_WAITS_FOR_PLAN_DETAIL,
    MONTHLY_PLAN_NOT_COPIED_DETAIL,
    MONTHLY_PLAN_UNKNOWN_DETAIL,
    SubscriptionCloner,
)
from app.services.asc.errors import ASCAPIError
from app.services.asc.pricing import ASCPricingService
from tests._async_harness import run_async
from tests.test_clone_archive_gating import (
    ARCHIVE_ONLY_SCOPE,
    SOURCE_ASC_ID,
    TARGET_ASC_ID,
    _Pricing,
    _Session,
)
from tests.test_swap_waits_for_approval import APPROVED, NEW_PRODUCT_ID, world  # noqa: F401

PLAN_STEPS = [
    {"name": "monthly_plan", "status": "skipped", "detail": MONTHLY_PLAN_NOT_COPIED_DETAIL},
    {"name": "archive_source", "status": "skipped", "detail": ARCHIVE_WAITS_FOR_PLAN_DETAIL},
]


class _PlanPricing(_Pricing):
    def __init__(self, *sold_monthly: str, unreadable: bool = False) -> None:
        super().__init__()
        self.sold_monthly = sold_monthly
        self.unreadable = unreadable

    async def has_monthly_plan(self, asc_id: str) -> bool:
        if self.unreadable:
            raise ASCAPIError(500, {"errors": []})
        return asc_id in self.sold_monthly


async def _clone(pricing: _PlanPricing, **scope: bool) -> dict:
    cloner = SubscriptionCloner(pricing, _Session(), app_id=1, app_asc_id="a")
    source = Subscription(asc_subscription_id=SOURCE_ASC_ID, group_id=1)
    return await cloner.clone(source, "new.id", None, scope={**ARCHIVE_ONLY_SCOPE, **scope})


async def test_a_source_with_the_monthly_plan_stays_on_sale():
    pricing = _PlanPricing(SOURCE_ASC_ID)
    result = await _clone(pricing)

    assert (SOURCE_ASC_ID, []) not in pricing.availability_posts
    assert result["steps"][-2:] == PLAN_STEPS
    assert (result["archive_status"], result["errors"]) == ("skipped", [])


async def test_an_unreadable_plan_leaves_the_source_on_sale():
    pricing = _PlanPricing(unreadable=True)
    result = await _clone(pricing)

    assert (SOURCE_ASC_ID, []) not in pricing.availability_posts
    assert result["steps"][-2]["detail"] == MONTHLY_PLAN_UNKNOWN_DETAIL


async def test_the_source_is_archived_once_the_new_product_has_the_plan():
    pricing = _PlanPricing(SOURCE_ASC_ID, TARGET_ASC_ID)
    result = await _clone(pricing)

    assert (SOURCE_ASC_ID, []) in pricing.availability_posts
    assert "monthly_plan" not in [step["name"] for step in result["steps"]]


async def test_a_clone_without_archive_names_the_plan_too():
    result = await _clone(_PlanPricing(SOURCE_ASC_ID), auto_archive=False)

    assert result["steps"][-1] == PLAN_STEPS[0]


async def test_the_plan_is_read_from_its_prices():
    class _Client:
        async def _get(self, path, params=None):
            self.asked = (path, params["filter[planType]"])
            return {"data": [{"id": "p1"}]}

    client = _Client()
    assert await ASCPricingService(client).has_monthly_plan("S1") is True
    assert client.asked == ("/subscriptions/S1/prices", "MONTHLY")


@pytest.mark.parametrize("surface", ["rest", "mcp"])
def test_the_result_warns_and_is_not_finished(world, surface):  # noqa: F811
    world.apple.steps += PLAN_STEPS

    if surface == "rest":
        out = run_async(world.rest(
            clone_api.clone_subscription, sub_id=world.ids["sub"],
            body=CloneRequest(new_product_id=NEW_PRODUCT_ID, scope=CloneScope(auto_archive=True)),
        ))
        told = out.error_log
    else:
        out = run_async(swap_tools.swap_subscription_product(
            app_id=world.ids["app"], subscription_id=world.ids["sub"],
            new_product_id=NEW_PRODUCT_ID, auto_archive=True,
        ))
        told = out.ios_checklist

    assert out.status == "partial"
    assert MONTHLY_PLAN_NOT_COPIED_DETAIL in told
    assert clone_api.ARCHIVE_WAITS_FOR_PLAN_WARNING in told
    assert clone_api.ARCHIVE_GATED_WARNING not in told


@pytest.mark.parametrize("state", ["WAITING_FOR_REVIEW", APPROVED])
def test_a_retry_runs_the_archive_alone(world, state):  # noqa: F811
    world.apple.steps += PLAN_STEPS
    waiting = run_async(world.rest(
        clone_api.clone_subscription, sub_id=world.ids["sub"],
        body=CloneRequest(new_product_id=NEW_PRODUCT_ID, scope=CloneScope(auto_archive=True)),
    ))
    world.apple.state = state
    world.apple.steps = [{"name": "archive_source", "status": "done"}]

    op = world.retry(waiting)

    assert [name for name, on in world.apple.scopes[-1].items() if on] == ["auto_archive"]
    assert op.status == "done"
