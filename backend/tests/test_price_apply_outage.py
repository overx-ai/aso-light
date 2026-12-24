"""Bug 154: an Apple outage stops a price apply or a clone instead of being met once per country."""

from __future__ import annotations

import pytest

from app.services.asc import clone as clone_service
from app.services.asc.errors import ASCAPIError, ASCNetworkError, ASCRateLimitError
from app.services.asc.price_point_cache import PricePointCache
from app.services.asc.pricing import ASCPricingService
from tests._async_harness import run_async
from tests.test_clone_archive_gating import _clone
from tests.test_clone_price_source import _price_step, _PricedSource
from tests.test_subscription_apply_unsynced import _request, _seed, apple, surface  # noqa: F401

NO_ANSWER = ASCNetworkError(TimeoutError("read timed out"))
SERVER_ERROR = ASCAPIError(503, {"errors": [{"detail": "unavailable"}]})


def _apply(monkeypatch, surface):  # noqa: F811
    async def go():
        return await surface.apply(await _seed(monkeypatch, []), _request("pp-near", "US", "DE", "FR", "IT"))

    return run_async(go())


@pytest.mark.parametrize(("error", "applied", "attempts"), [(NO_ANSWER, 1, 2), (SERVER_ERROR, 3, 4)])
def test_no_answer_stops_the_apply_and_one_server_error_does_not(
    monkeypatch, apple, surface, error, applied, attempts,  # noqa: F811
):
    tried = []
    send = apple._post

    async def fail_the_second(path, json=None):
        if path == "/subscriptionPrices":
            tried.append(path)
            if len(tried) == 2:
                raise error
        return await send(path, json)

    monkeypatch.setattr(apple, "_post", fail_the_second)

    result = _apply(monkeypatch, surface)

    assert (result.applied, result.failed, len(tried)) == (applied, 4 - applied, attempts)
    assert result.errors[0].startswith("Territory DE: ")
    not_tried = [text for text in result.errors if "Not tried" in text]
    assert [("FR" in text, "IT" in text, "US" in text) for text in not_tried] == (
        [(True, True, False)] if attempts == 2 else []
    )


def test_the_failure_that_stopped_the_apply_is_named_first(monkeypatch, apple, surface):  # noqa: F811
    failures = [SERVER_ERROR, NO_ANSWER]

    async def fail(path, json=None):
        raise failures.pop(0)

    monkeypatch.setattr(apple, "_post", fail)

    stopped_at, not_tried, earlier = _apply(monkeypatch, surface).errors

    assert stopped_at.startswith("Territory DE: ")
    assert "Not tried after that failure" in not_tried
    assert earlier.startswith("Territory US: ")


def test_an_outage_while_price_tiers_are_read_stops_the_apply(monkeypatch, apple, surface):  # noqa: F811
    reads = []

    async def nothing_cached(self, alpha2, product_asc_id):
        return None

    async def rate_limited(self, alpha2, product_asc_id, pricing_service):
        reads.append(alpha2)
        raise ASCRateLimitError({"errors": [{"detail": "rate limited"}]})

    monkeypatch.setattr(PricePointCache, "get_with_price_point_ids", nothing_cached)
    monkeypatch.setattr(PricePointCache, "fetch_and_cache", rate_limited)

    result = _apply(monkeypatch, surface)

    assert reads == ["US"]
    assert (result.applied, result.failed) == (0, 4)


@pytest.mark.parametrize("call", ["get_price_points", "create_subscription_price"])
async def test_an_outage_stops_the_price_copy_of_a_clone(monkeypatch, call):
    pricing = _PricedSource(source={"USA": "", "DEU": "", "FRA": "", "ITA": ""})
    real, calls = getattr(pricing, call), []

    async def fail_the_second(*args, **kwargs):
        calls.append(call)
        if len(calls) == 2:
            raise NO_ANSWER
        return await real(*args, **kwargs)

    monkeypatch.setattr(pricing, call, fail_the_second)

    result = await _clone(pricing, price_schedule=True)

    assert len(calls) == 2
    assert pricing.created == ["sub_new-USA"]
    assert {**_price_step(result), "name": ""} == {"name": "", "status": "partial", "completed": 1, "total": 4}
    assert [("FRA" in e, "ITA" in e) for e in result["errors"] if "Not tried" in e] == [(True, True)]
    assert result["archive_status"] == "skipped"


async def test_a_server_error_on_one_price_does_not_stop_the_clone(monkeypatch):
    pricing = _PricedSource(source={"USA": "", "DEU": "", "FRA": ""})
    real = pricing.create_subscription_price

    async def refuse_germany(subscription_id: str, price_point_id: str) -> None:
        if price_point_id.endswith("DEU"):
            raise SERVER_ERROR
        await real(subscription_id, price_point_id)

    async def no_wait(_seconds: float) -> None:
        return None

    monkeypatch.setattr(pricing, "create_subscription_price", refuse_germany)
    monkeypatch.setattr(clone_service.asyncio, "sleep", no_wait)

    result = await _clone(pricing, price_schedule=True)

    assert pricing.created == ["sub_new-USA", "sub_new-FRA"]
    assert len(result["errors"]) == 1


async def test_an_incomplete_list_for_one_country_does_not_stop_the_clone(monkeypatch):
    pricing = _PricedSource(source={"USA": "", "DEU": "", "FRA": ""})
    real = pricing.get_price_points

    async def no_data_for_germany(asc_id: str, territory_code: str) -> list[dict]:
        if territory_code == "DEU":
            await ASCPricingService(client=None)._all_pages({"links": {}})
        return await real(asc_id, territory_code)

    monkeypatch.setattr(pricing, "get_price_points", no_data_for_germany)

    result = await _clone(pricing, price_schedule=True)

    assert pricing.created == ["sub_new-USA", "sub_new-FRA"]
    [error] = result["errors"]
    assert error.startswith("prices[DEU]: ") and "incomplete list" in error
