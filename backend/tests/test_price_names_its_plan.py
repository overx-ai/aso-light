"""Bug 120: a subscription with two plans is priced for the upfront one, and says so to Apple."""

from __future__ import annotations

import pytest

from app.services.asc.errors import ASCAPIError
from app.services.asc.pricing import ASCPricingService

UPFRONT = {"id": "p1", "attributes": {"planType": "UPFRONT"}}
MONTHLY = {"id": "p2", "attributes": {"planType": "MONTHLY"}}
WITHOUT_PLAN = {"id": "p3", "attributes": {}}


class _Client:
    def __init__(self, prices: list[dict] | None) -> None:
        self.prices = prices
        self.asked: list[tuple[str, dict]] = []
        self.sent: list[dict] = []

    async def _get(self, path, params=None):
        self.asked.append((path, params or {}))
        if path.endswith("/prices"):
            return {} if self.prices is None else {"data": self.prices}
        return {"data": []}

    async def _post(self, _path, json):
        self.sent.append(json["data"]["attributes"])
        return {}


async def _price_twice(prices: list[dict] | None) -> _Client:
    client = _Client(prices)
    pricing = ASCPricingService(client)
    await pricing.get_price_points("S1", "USA")
    for point in ("a", "b"):
        await pricing.create_subscription_price("S1", point)
    return client


@pytest.mark.parametrize("prices", [[UPFRONT, MONTHLY], [MONTHLY]], ids=["both", "monthly-only"])
async def test_with_a_monthly_plan_the_price_and_the_price_points_name_the_upfront_one(prices):
    client = await _price_twice(prices)

    assert [attributes["planType"] for attributes in client.sent] == ["UPFRONT", "UPFRONT"]
    [points] = [params for path, params in client.asked if path.endswith("/pricePoints")]
    assert points["filter[planType]"] == "UPFRONT"
    assert [path for path, _ in client.asked].count("/subscriptions/S1/prices") == 1


@pytest.mark.parametrize("prices", [[], [UPFRONT], [WITHOUT_PLAN]], ids=["new", "upfront", "plan-not-named"])
async def test_with_one_plan_nothing_changes(prices):
    client = await _price_twice(prices)

    assert client.sent == [{"preserveCurrentPrice": False}] * 2
    assert not any("filter[planType]" in params for _, params in client.asked)


async def test_no_price_is_sent_while_the_plans_are_unknown_and_they_are_read_once():
    client = _Client(None)
    pricing = ASCPricingService(client)

    for point in ("a", "b"):
        with pytest.raises(ASCAPIError):
            await pricing.create_subscription_price("S1", point)
    assert client.sent == []
    assert len(client.asked) == 1
