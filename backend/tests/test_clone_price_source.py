"""Bug 066: a subscription clone copies the prices Apple holds, not the local copy of them."""

from __future__ import annotations

from datetime import date

import pytest

from app.services.asc import clone as clone_service
from app.services.asc.errors import ASCAPIError, ASCNetworkError
from app.services.asc.pricing import NO_UPFRONT_PRICE
from tests.test_clone_archive_gating import SOURCE_ASC_ID, TARGET_ASC_ID, _clone, _Pricing


class _PricedSource(_Pricing):
    """A product sold in the US and Germany, with prices of its own for the target."""

    def __init__(
        self, *, source: dict[str | None, str], target: dict[str | None, str] | None = None,
        target_amounts: dict[str, float] | None = None,
    ) -> None:
        super().__init__()
        self.amounts = {SOURCE_ASC_ID: {}, TARGET_ASC_ID: target_amounts or {}}
        self.first_dates = {SOURCE_ASC_ID: source, TARGET_ASC_ID: target or {}}
        self.created: list[str] = []

    async def get_subscription_prices(self, asc_id: str, *, with_upcoming: bool = False) -> list[dict]:
        return [
            {"territory_code": code, "customer_price": self.amounts[asc_id].get(code, 9.99)}
            | ({"starts_on": start} if start else {})
            for code, start in self.first_dates[asc_id].items()
            if not start or (with_upcoming and start != NO_UPFRONT_PRICE)
        ]

    async def get_price_points(self, asc_id: str, territory_code: str) -> list[dict]:
        return [{"customer_price": 9.99, "price_point_id": f"{asc_id}-{territory_code}"}]

    async def create_subscription_price(self, subscription_id: str, price_point_id: str) -> None:
        self.created.append(price_point_id)


def _price_step(result: dict) -> dict:
    return next(step for step in result["steps"] if step["name"] == "prices")


async def test_every_price_at_apple_is_copied_without_a_sync():
    pricing = _PricedSource(source={"USA": "", "DEU": ""})

    result = await _clone(pricing, price_schedule=True)

    assert sorted(pricing.created) == ["sub_new-DEU", "sub_new-USA"]
    assert _price_step(result) == {"name": "prices", "status": "done", "completed": 2, "total": 2}
    assert result["archive_status"] == "done"


async def test_a_country_priced_only_later_keeps_the_source_on_sale():
    later = date(2999, 1, 1).isoformat()
    pricing = _PricedSource(source={"USA": "", "DEU": later, "FRA": NO_UPFRONT_PRICE})

    result = await _clone(pricing, price_schedule=True)

    assert pricing.created == ["sub_new-USA"]
    assert len(result["errors"]) == 1
    assert "DEU" in result["errors"][0] and later in result["errors"][0]
    assert _price_step(result)["status"] == "partial"
    assert result["archive_status"] == "skipped"


async def test_a_retry_leaves_out_what_the_target_already_has():
    later = date(2999, 1, 1).isoformat()
    prices = {"USA": "", "DEU": later}
    pricing = _PricedSource(source=prices, target=prices)

    result = await _clone(pricing, price_schedule=True)

    assert pricing.created == []
    assert result["errors"] == []
    assert _price_step(result)["status"] == "done"


async def test_another_amount_on_the_target_is_named_and_keeps_the_source_on_sale():
    prices = {"USA": "", "DEU": "", "FRA": ""}
    pricing = _PricedSource(source=prices, target={"USA": "", "DEU": ""}, target_amounts={"DEU": 7.99})

    result = await _clone(pricing, price_schedule=True)

    assert pricing.created == ["sub_new-FRA"]
    [error] = result["errors"]
    assert "DEU" in error and "7.99" in error and "9.99" in error and "USA" not in error
    assert _price_step(result) == {"name": "prices", "status": "partial", "completed": 2, "total": 3}
    assert result["archive_status"] == "skipped"


async def test_another_amount_for_a_price_that_starts_later_keeps_the_source_on_sale():
    prices = {"USA": "", "DEU": date(2999, 1, 1).isoformat()}
    pricing = _PricedSource(source=prices, target=prices, target_amounts={"DEU": 7.99})

    result = await _clone(pricing, price_schedule=True)

    assert pricing.created == []
    [error] = result["errors"]
    assert "DEU (7.99 instead of 9.99)" in error
    assert _price_step(result) == {"name": "prices", "status": "partial", "completed": 1, "total": 2}
    assert result["archive_status"] == "skipped"


async def test_a_price_that_starts_later_on_the_target_does_not_replace_todays():
    later = date(2999, 1, 1).isoformat()
    pricing = _PricedSource(source={"USA": ""}, target={"USA": later}, target_amounts={"USA": 7.99})

    result = await _clone(pricing, price_schedule=True)

    assert pricing.created == ["sub_new-USA"]
    assert result["errors"] == []


async def test_a_price_without_its_country_is_never_counted_as_copied():
    pricing = _PricedSource(source={None: ""}, target={None: ""})

    result = await _clone(pricing, price_schedule=True)

    assert pricing.created == []
    assert _price_step(result)["status"] == "partial"
    assert result["archive_status"] == "skipped"


@pytest.mark.parametrize(
    ("failure", "posts", "status"),
    [
        (ASCAPIError(503, {"errors": []}), 2, "done"),
        (ASCNetworkError(TimeoutError("read timed out")), 1, "partial"),
    ],
    ids=["server-error-is-sent-again", "lost-answer-is-not"],
)
async def test_a_price_post_that_fails_once(monkeypatch, failure, posts, status):
    pricing = _PricedSource(source={"USA": ""})
    attempts = []

    async def fail_once(subscription_id: str, price_point_id: str) -> None:
        attempts.append(price_point_id)
        if len(attempts) == 1:
            raise failure

    async def no_wait(_seconds: float) -> None:
        return None

    monkeypatch.setattr(pricing, "create_subscription_price", fail_once)
    monkeypatch.setattr(clone_service.asyncio, "sleep", no_wait)

    result = await _clone(pricing, price_schedule=True)

    assert attempts == ["sub_new-USA"] * posts
    assert _price_step(result)["status"] == status


@pytest.mark.parametrize("product", [SOURCE_ASC_ID, TARGET_ASC_ID])
async def test_unreadable_prices_of_either_product_fail_the_step(monkeypatch, product):
    pricing = _PricedSource(source={"USA": ""})
    real = pricing.get_subscription_prices

    async def fail_for_the_product(asc_id: str, **kwargs):
        if asc_id == product:
            raise ASCAPIError(500, {"errors": [{"detail": "server error"}]})
        return await real(asc_id, **kwargs)

    monkeypatch.setattr(pricing, "get_subscription_prices", fail_for_the_product)

    result = await _clone(pricing, price_schedule=True)

    assert _price_step(result)["status"] == "failed"
    assert pricing.created == []
    assert result["archive_status"] == "skipped"
