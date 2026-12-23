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

    def __init__(self, *, source: dict[str | None, str], target: dict[str | None, str] | None = None) -> None:
        super().__init__()
        self.first_dates = {SOURCE_ASC_ID: source, TARGET_ASC_ID: target or {}}
        self.created: list[str] = []

    async def get_subscription_prices(self, asc_id: str) -> list[dict]:
        return [
            {"territory_code": code, "customer_price": 9.99}
            for code, start in self.first_dates[asc_id].items() if not start
        ]

    async def get_subscription_price_territories(self, asc_id: str) -> dict[str, str]:
        return self.first_dates[asc_id]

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


@pytest.mark.parametrize("read", ["get_subscription_prices", "get_subscription_price_territories"])
async def test_unreadable_source_prices_fail_the_step(monkeypatch, read):
    pricing = _PricedSource(source={"USA": ""})
    real = getattr(pricing, read)

    async def fail_for_the_source(asc_id: str):
        if asc_id == SOURCE_ASC_ID:
            raise ASCAPIError(500, {"errors": [{"detail": "server error"}]})
        return await real(asc_id)

    monkeypatch.setattr(pricing, read, fail_for_the_source)

    result = await _clone(pricing, price_schedule=True)

    assert _price_step(result)["status"] == "failed"
    assert pricing.created == []
    assert result["archive_status"] == "skipped"
