"""Bug 102: a product that also sells the monthly plan is not taken off sale by its clone."""
from __future__ import annotations

import pytest

from app.api.v1 import clone as clone_api
from app.mcp.tools import swap as swap_tools
from app.models.clone_operation import CloneOperation
from app.models.subscription import Subscription
from app.schemas.clone import CloneRequest, CloneScope
from app.services.asc.clone import (
    ARCHIVE_WAITS_FOR_PLAN_DETAIL,
    MONTHLY_PLAN_NOT_COPIED_DETAIL,
    MONTHLY_PLAN_UNKNOWN_DETAIL,
    SubscriptionCloner,
    _apple_today,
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
    def __init__(
        self, *source: str, target: tuple[str, ...] = (), unreadable: str | None = None,
        archive_covers_plan: bool = True,
    ) -> None:
        super().__init__()
        self.sold = {SOURCE_ASC_ID: set(source), TARGET_ASC_ID: set(target)}
        self.unreadable = unreadable
        self.archive_covers_plan = archive_covers_plan
        self.asked_on: dict[str, str | None] = {}

    async def monthly_plan_territories(self, asc_id: str, on: str | None = None) -> set[str]:
        if asc_id == self.unreadable:
            raise ASCAPIError(500, {"errors": []})
        self.asked_on[asc_id] = on
        return self.sold[asc_id]

    async def create_subscription_availability(
        self, subscription_id: str, available_alpha3_codes: list[str], **kwargs,
    ) -> None:
        await super().create_subscription_availability(subscription_id, available_alpha3_codes, **kwargs)
        if subscription_id == SOURCE_ASC_ID and self.archive_covers_plan:
            self.sold[SOURCE_ASC_ID] = set()


async def _clone(pricing: _PlanPricing, **scope: bool) -> dict:
    cloner = SubscriptionCloner(pricing, _Session(), app_id=1, app_asc_id="a", operation=CloneOperation())
    source = Subscription(asc_subscription_id=SOURCE_ASC_ID, group_id=1)
    return await cloner.clone(source, "new.id", None, scope={**ARCHIVE_ONLY_SCOPE, **scope})


async def test_a_source_with_the_monthly_plan_stays_on_sale():
    pricing = _PlanPricing("USA")
    result = await _clone(pricing)

    assert (SOURCE_ASC_ID, []) not in pricing.availability_posts
    assert result["steps"][-2:] == PLAN_STEPS
    assert (result["archive_status"], result["errors"]) == ("skipped", [])


@pytest.mark.parametrize("unreadable", [SOURCE_ASC_ID, TARGET_ASC_ID])
async def test_an_unreadable_plan_leaves_the_source_on_sale(unreadable):
    pricing = _PlanPricing("USA", unreadable=unreadable)
    result = await _clone(pricing)

    assert (SOURCE_ASC_ID, []) not in pricing.availability_posts
    assert result["steps"][-2:] == [
        {**PLAN_STEPS[0], "detail": MONTHLY_PLAN_UNKNOWN_DETAIL}, PLAN_STEPS[1],
    ]


async def test_the_source_is_archived_once_the_new_product_has_the_plan():
    pricing = _PlanPricing("USA", target=("USA", "DEU"))
    result = await _clone(pricing)

    assert (SOURCE_ASC_ID, []) in pricing.availability_posts
    assert "monthly_plan" not in [step["name"] for step in result["steps"]]


async def test_a_clone_without_archive_names_the_plan_too():
    result = await _clone(_PlanPricing("USA"), auto_archive=False)

    assert result["steps"][-1] == PLAN_STEPS[0]


async def test_a_plan_in_fewer_countries_keeps_the_source_on_sale_and_names_them():
    pricing = _PlanPricing("USA", "DEU", "FRA", target=("USA",))
    result = await _clone(pricing)

    assert (SOURCE_ASC_ID, []) not in pricing.availability_posts
    assert pricing.asked_on == {SOURCE_ASC_ID: None, TARGET_ASC_ID: _apple_today()}
    plan, archive = result["steps"][-2:]
    assert (plan["name"], plan["status"]) == ("monthly_plan", "skipped")
    assert "DEU, FRA" in plan["detail"] and "USA" not in plan["detail"]
    assert archive == PLAN_STEPS[1]


async def test_an_archive_that_leaves_the_plan_on_sale_is_reported_as_failed():
    pricing = _PlanPricing("USA", target=("USA",), archive_covers_plan=False)
    result = await _clone(pricing)

    assert (SOURCE_ASC_ID, []) in pricing.availability_posts
    assert result["archive_status"] == "failed"
    assert result["steps"][-1]["status"] == "failed"
    assert "USA" in result["steps"][-1]["detail"]
    assert result["errors"] == [f"archive_source: {result['steps'][-1]['detail']}"]


def _price(territory: str, start: str | None = None) -> dict:
    return {
        "id": territory, "attributes": {"startDate": start, "planType": "MONTHLY"},
        "relationships": {"territory": {"data": {"type": "territories", "id": territory}}},
    }


class _PlanClient:
    """Apple's documented answers for the prices and the availability of each plan."""

    def __init__(self, prices: list[dict] | None, plans: dict[str, list[str]]) -> None:
        self.answers = {
            "/subscriptions/S1/prices": {} if prices is None else {"data": prices},
            "/subscriptions/S1/planAvailabilities": {"data": [
                {"type": "subscriptionPlanAvailabilities", "id": f"A-{plan}", "attributes": {"planType": plan}}
                for plan in plans
            ]},
        } | {
            f"/subscriptionPlanAvailabilities/A-{plan}/availableTerritories": {
                "data": [{"type": "territories", "id": code} for code in codes],
            }
            for plan, codes in plans.items()
        }
        self.asked: list[str] = []

    async def _get(self, path, params=None):
        if path.endswith("/prices"):
            assert params["filter[planType]"] == "MONTHLY"
        self.asked.append(path)
        return self.answers[path]


async def test_the_plan_is_sold_where_it_is_both_priced_and_available():
    client = _PlanClient(
        [_price("USA"), _price("DEU", "2027-01-01"), _price("FRA")],
        {"UPFRONT": ["USA", "DEU", "FRA", "JPN"], "MONTHLY": ["USA", "DEU", "ITA"]},
    )
    pricing = ASCPricingService(client)

    assert await pricing.monthly_plan_territories("S1") == {"USA", "DEU"}
    assert await pricing.monthly_plan_territories("S1", on="2026-12-23") == {"USA"}


async def test_a_product_without_a_monthly_price_needs_one_request():
    client = _PlanClient([], {"UPFRONT": ["USA"]})

    assert await ASCPricingService(client).monthly_plan_territories("S1") == set()
    assert client.asked == ["/subscriptions/S1/prices"]


@pytest.mark.parametrize("client", [
    _PlanClient(None, {}),
    _PlanClient([_price("USA")], {"UPFRONT": ["USA"]}),
    _PlanClient([_price("USA") | {"relationships": {}}], {"MONTHLY": ["USA"]}),
], ids=["no-price-list", "no-monthly-availability", "price-without-country"])
async def test_an_incomplete_answer_does_not_mean_no_plan(client):
    with pytest.raises(ASCAPIError):
        await ASCPricingService(client).monthly_plan_territories("S1")


def _clone_and_archive(world):  # noqa: F811
    return run_async(world.rest(
        clone_api.clone_subscription, sub_id=world.ids["sub"],
        body=CloneRequest(new_product_id=NEW_PRODUCT_ID, scope=CloneScope(auto_archive=True)),
    ))


@pytest.mark.parametrize("surface", ["rest", "mcp"])
def test_the_result_warns_and_is_not_finished(world, surface):  # noqa: F811
    world.apple.steps += PLAN_STEPS

    if surface == "rest":
        out = _clone_and_archive(world)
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
    waiting = _clone_and_archive(world)
    world.apple.state = state
    world.apple.steps = [{"name": "archive_source", "status": "done"}]

    op = world.retry(waiting)

    assert [name for name, on in world.apple.scopes[-1].items() if on] == ["auto_archive"]
    assert op.status == "done"


def test_a_retry_while_the_plan_is_still_missing_keeps_waiting(world):  # noqa: F811
    world.apple.steps += PLAN_STEPS

    op = world.retry(world.retry(_clone_and_archive(world)))

    assert [name for name, on in world.apple.scopes[-1].items() if on] == ["auto_archive"]
    assert op.status == "partial"
    assert clone_api.ARCHIVE_WAITS_FOR_PLAN_WARNING in op.error_log


@pytest.mark.parametrize("archive_waits", [True, False])
def test_the_checklist_does_not_promise_a_retry_without_a_write(world, archive_waits):  # noqa: F811
    if archive_waits:
        world.apple.steps += PLAN_STEPS
    out = run_async(swap_tools.swap_subscription_product(
        app_id=world.ids["app"], subscription_id=world.ids["sub"],
        new_product_id=NEW_PRODUCT_ID, auto_archive=archive_waits, swap_revenuecat=True,
    ))
    checklist = " ".join(out.ios_checklist)

    assert ("writes nothing at Apple" in checklist) is not archive_waits
    assert ("takes the old product off sale" in checklist) is archive_waits
