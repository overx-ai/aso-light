"""Bug 076: a free-trial apply never deletes an offer in a territory Apple prices."""

from __future__ import annotations

import asyncio
import base64
import json as jsonlib

import pytest

from app.api.v1 import pricing as pricing_routes
from app.mcp.tools import pricing as mcp_pricing
from app.services.asc.errors import (
    ASC_ANSWER_UNREADABLE_DETAIL,
    ASC_KEY_REJECTED_DETAIL,
    ASCAnswerUnreadableError,
    ASCAPIError,
    ASCNetworkError,
    ASCRateLimitError,
)
from app.services.asc.price_point_cache import PricePointCache
from app.services.pricing.intro_offers import OFFER_WRITE_CONCURRENCY
from tests._async_harness import run_async
from tests.test_subscription_apply_unsynced import (
    PRICES_URL,
    _price_page,
    _seed,
    surface,  # noqa: F401
)

OFFERS_URL = "/subscriptionIntroductoryOffers"
NEXT_OFFERS_URL = "https://apple.test/offers?cursor=2"
FAR_FUTURE = "2999-01-01"
LONG_PAST = "2001-01-01"
REFUSED = "Apple refused this offer"
UNREADABLE = ASCAnswerUnreadableError("POST")
UNCONFIRMED = [ASCNetworkError(TimeoutError()), ASCAPIError(500, {}), UNREADABLE]
UNCONFIRMED_IDS = ["timeout", "server-error", "unreadable"]


def _offer(offer_id: str, territory: str | None, **attributes) -> dict:
    return {
        "id": offer_id,
        "attributes": {
            "offerMode": "FREE_TRIAL", "duration": "ONE_WEEK", "numberOfPeriods": 1,
            **attributes,
        },
        "relationships": {"territory": {"data": {"id": territory}}} if territory else {},
    }


class _FakeApple:
    def __init__(self) -> None:
        self.priced: dict[str | None, str | None] = {}
        self.only_monthly: set[str] = set()
        self.offers: list[dict] = []
        self.second_page: list[dict] = []
        self.failing_reads: set[str] = set()
        self.read_error: Exception = ASCAPIError(401, {"errors": [{"detail": "bad token"}]})
        self.price_error: Exception | None = None
        self.create_error: Exception | None = None
        self.delete_error: Exception | None = None
        self.refuses_create = False
        self.refuses_delete = False
        self.calls: list[tuple[str, str]] = []

    async def __aenter__(self) -> _FakeApple:
        return self

    async def __aexit__(self, *exc) -> bool:
        return False

    def price(self, *territories: str) -> None:
        self.priced = dict.fromkeys(territories)

    async def _get(self, path: str, params: dict | None = None) -> dict:
        if path in self.failing_reads:
            raise self.read_error
        if path == PRICES_URL:
            page = _price_page(list(self.priced))
            for row, (territory, start) in zip(page["data"], self.priced.items(), strict=True):
                row["attributes"]["startDate"] = start
                if territory in self.only_monthly:
                    row["attributes"]["planType"] = "MONTHLY"
            return page
        if path == NEXT_OFFERS_URL:
            return {"data": list(self.second_page)}
        links = {"next": NEXT_OFFERS_URL} if self.second_page else {}
        return {"data": list(self.offers), "links": links}

    async def _post(self, path: str, json: dict | None = None) -> dict:
        if path != OFFERS_URL:
            if self.price_error:
                raise self.price_error
            return {}
        await asyncio.sleep(0)
        territory = json["data"]["relationships"]["territory"]["data"]["id"]
        self.calls.append(("create", territory))
        if self.create_error:
            raise self.create_error
        if self.refuses_create:
            raise ASCAPIError(409, {"errors": [{"detail": REFUSED}]})
        self.offers.append(_offer(f"new-{territory}", territory, **json["data"]["attributes"]))
        return {}

    async def _delete(self, path: str, json: dict | None = None) -> None:
        await asyncio.sleep(0)
        offer_id = path.rsplit("/", 1)[-1]
        self.calls.append(("delete", offer_id))
        if self.delete_error:
            raise self.delete_error
        if self.refuses_delete:
            raise ASCAPIError(409, {"errors": [{"detail": REFUSED}]})
        self.offers = [o for o in self.offers if o["id"] != offer_id]

    def deleted(self) -> list[str]:
        return [target for call, target in self.calls if call == "delete"]


@pytest.fixture
def apple(monkeypatch) -> _FakeApple:
    fake = _FakeApple()

    async def _client(app, session):
        return fake

    async def _tiers(self, alpha2, product_asc_id):
        return [{"price_point_id": "pp", "customer_price": 3.99, "proceeds": 1.0, "currency_code": "USD"}]

    monkeypatch.setattr(pricing_routes, "_get_asc_client_for_app", _client)
    monkeypatch.setattr(mcp_pricing, "_get_asc_client_for_app", _client)
    monkeypatch.setattr(PricePointCache, "get_with_price_point_ids", _tiers)
    return fake


@pytest.fixture
def apply(monkeypatch, apple, surface):  # noqa: F811
    def _apply(*codes: str, cached: tuple[str, ...] = (), duration: str = "ONE_WEEK"):
        async def go():
            return await surface.apply(await _seed(monkeypatch, list(cached)), {
                "items": [{"territory_code": c, "price_point_id": "pp"} for c in codes],
                "intro_offer": {"duration": duration},
            })
        return run_async(go())
    return _apply


@pytest.mark.parametrize(
    "cached, codes, priced",
    [
        ((), (), ("USA", "FRA")),
        (("US",), ("US",), ("USA", "FRA")),
        ((), ("DE",), ("USA", "FRA")),
    ],
    ids=["empty-cache", "partly-synced", "item-for-an-unpriced-territory"],
)
def test_offers_in_priced_territories_survive(apple, apply, cached, codes, priced):
    apple.price(*priced)
    apple.offers = [_offer("us", "USA"), _offer("fr", "FRA")]
    result = apply(*codes, cached=cached)
    assert apple.deleted() == []
    assert result.intro_offer_synced
    assert result.intro_offer_error is None


@pytest.mark.parametrize("path", [PRICES_URL, f"{PRICES_URL.rsplit('/', 1)[0]}/introductoryOffers"])
def test_a_failed_read_changes_no_offer(apple, apply, path):
    apple.price("USA", "FRA")
    apple.offers = [_offer("fr", "FRA")]
    apple.failing_reads = {path}
    result = apply()
    assert apple.calls == []
    assert result.intro_offer_error == ASC_KEY_REJECTED_DETAIL
    assert not result.intro_offer_synced


@pytest.mark.parametrize("path", [PRICES_URL, f"{PRICES_URL.rsplit('/', 1)[0]}/introductoryOffers"])
def test_an_unreadable_read_changes_no_offer(apple, apply, path):
    apple.price("USA")
    apple.offers = [_offer("us", "USA"), _offer("fr", "FRA")]
    apple.failing_reads, apple.read_error = {path}, ASCAnswerUnreadableError("GET")
    result = apply()
    assert apple.calls == []
    assert result.intro_offer_error == ASC_ANSWER_UNREADABLE_DETAIL


def test_a_page_without_data_is_not_a_complete_list(monkeypatch, apple, apply):
    apple.offers = [_offer("us", "USA"), _offer("fr", "FRA")]
    read = apple._get

    async def _get(path, params=None):
        if path == "https://apple.test/prices?cursor=2":
            return {}
        if path == PRICES_URL:
            return _price_page(["USA"]) | {"links": {"next": "https://apple.test/prices?cursor=2"}}
        return await read(path, params)

    monkeypatch.setattr(apple, "_get", _get)
    result = apply()
    assert apple.calls == []
    assert "incomplete list" in result.intro_offer_error


def test_a_price_write_without_an_answer_proves_no_orphan(apple, apply):
    apple.price("USA")
    apple.offers = [_offer("us", "USA"), _offer("fr", "FRA")]
    apple.price_error = ASCNetworkError(TimeoutError())
    result = apply("FR")
    assert (result.applied, result.failed) == (0, 1)
    assert apple.calls == []
    assert "FR" in result.intro_offer_error


def test_an_offer_where_apple_has_no_price_is_removed(apple, apply):
    apple.price("USA")
    apple.offers = [_offer("us", "USA"), _offer("fr", "FRA")]
    result = apply(cached=("US",))
    assert apple.calls == [("delete", "fr")]
    assert result.intro_offer_error is None


def test_no_prices_at_apple_deletes_nothing_and_says_so(apple, apply):
    apple.offers = [_offer("fr", "FRA")]
    result = apply()
    assert apple.calls == []
    assert "no prices" in result.intro_offer_error


@pytest.mark.parametrize("missing", ["price", "offer"])
def test_an_answer_without_a_territory_changes_nothing(apple, apply, missing):
    apple.price("USA", *([None] if missing == "price" else []))
    apple.offers = [_offer("fr", "FRA")]
    if missing == "offer":
        apple.offers.append(_offer("opaque", None))
    result = apply()
    assert apple.calls == []
    assert "without its territory" in result.intro_offer_error


def test_a_changed_offer_is_replaced_one_territory_at_a_time(apple, apply):
    apple.price("USA", "FRA", "DEU")
    apple.offers = [_offer(code, code) for code in apple.priced]
    result = apply(duration="ONE_MONTH")
    first_three = apple.calls[:3]
    assert {call for call, _ in first_three} == {"delete", "create"}
    for code in apple.priced:
        assert apple.calls.index(("delete", code)) < apple.calls.index(("create", code))
    assert {o["attributes"]["duration"] for o in apple.offers} == {"ONE_MONTH"}
    assert (result.intro_offer_applied, result.intro_offer_error) == (3, None)


def test_a_refused_replacement_is_named_and_stops_further_deletes(apple, apply):
    apple.price("USA", "FRA", "DEU", "JPN", "ITA")
    apple.offers = [_offer(code, code) for code in apple.priced]
    apple.refuses_create = True
    result = apply(duration="ONE_MONTH")
    lost = result.intro_offer_lost_territories
    assert 1 <= len(lost) <= 2
    assert len(apple.offers) == 5 - len(lost)
    assert all(code in result.intro_offer_error for code in [*lost, REFUSED])
    assert result.intro_offer_failed == len(lost)


@pytest.mark.parametrize("write", ["create_error", "delete_error"])
@pytest.mark.parametrize("error", UNCONFIRMED, ids=UNCONFIRMED_IDS)
def test_an_unconfirmed_replacement_is_named_and_stops_further_deletes(apple, apply, write, error):
    apple.price("USA", "FRA", "DEU", "JPN", "ITA")
    apple.offers = [_offer(code, code) for code in apple.priced]
    setattr(apple, write, error)
    result = apply(duration="ONE_MONTH")
    lost = result.intro_offer_lost_territories
    assert 1 <= len(lost) <= 2
    assert len(apple.deleted()) == result.intro_offer_failed == len(lost)
    assert "May be left without an offer" in result.intro_offer_error
    assert "Left without" not in result.intro_offer_error
    assert all(code in result.intro_offer_error for code in lost)
    assert not result.intro_offer_synced


def test_an_unconfirmed_new_trial_does_not_stop_the_others(apple, apply):
    apple.price("USA", "FRA", "DEU")
    apple.create_error = UNREADABLE
    result = apply()
    assert len(apple.calls) == result.intro_offer_failed == 3
    assert "Not confirmed" in result.intro_offer_error
    assert result.intro_offer_lost_territories == []


OUTAGES = [ASCNetworkError(ConnectionError()), ASCRateLimitError({"errors": [{"detail": "slow down"}]})]
MANY = ("AUS", "BRA", "CAN", "DEU", "ESP", "FRA")


@pytest.mark.parametrize("outage", OUTAGES, ids=["network", "rate-limit"])
def test_an_outage_stops_new_trials_and_removals_and_names_the_rest(apple, apply, outage):
    apple.price(*MANY)
    apple.offers = [_offer("us", "USA")]
    apple.create_error = outage
    result = apply()
    assert len(apple.calls) == result.intro_offer_failed == OFFER_WRITE_CONCURRENCY
    assert apple.deleted() == []
    assert "Not tried after that failure" in result.intro_offer_error
    assert all(code in result.intro_offer_error for code in ("CA", "DE", "ES", "FR", "US"))


@pytest.mark.parametrize("outage", [*OUTAGES, ASCAPIError(503, {})], ids=["network", "rate-limit", "5xx"])
def test_an_outage_stops_the_removals(apple, apply, outage):
    apple.price("USA")
    apple.offers = [_offer("us", "USA"), *(_offer(code, code) for code in MANY)]
    apple.delete_error = outage
    result = apply()
    assert len(apple.calls) == OFFER_WRITE_CONCURRENCY
    assert "Not tried after that failure" in result.intro_offer_error


def test_an_outage_during_replacements_finishes_only_the_one_under_way(monkeypatch, apple, apply):
    apple.price("DEU", "ESP", "FRA", "USA")
    apple.offers = [_offer(code, code) for code in ("DEU", "ESP", "FRA")]
    delete = apple._delete

    async def _delete(path, json=None):
        if path.endswith("/DEU"):
            await asyncio.sleep(0)
            raise OUTAGES[1]
        await delete(path, json)

    monkeypatch.setattr(apple, "_delete", _delete)
    result = apply(duration="ONE_MONTH")
    assert apple.calls == [("delete", "ESP"), ("create", "ESP")]
    assert (result.intro_offer_applied, result.intro_offer_failed) == (1, 1)
    assert result.intro_offer_lost_territories == []
    assert "Kept the old offer after that failure: FR." in result.intro_offer_error
    assert "Not tried after that failure, apply again later: US." in result.intro_offer_error


@pytest.mark.parametrize("error", [ASCAPIError(409, {}), ASCAPIError(500, {})], ids=["refused", "one-5xx"])
def test_a_single_failed_create_does_not_stop_the_others(apple, apply, error):
    apple.price(*MANY)
    apple.create_error = error
    result = apply()
    assert len(apple.calls) == result.intro_offer_failed == len(MANY)


def test_a_failed_delete_creates_nothing_and_is_counted(apple, apply):
    apple.price("USA")
    apple.offers = [_offer("us", "USA"), _offer("fr", "FRA")]
    apple.refuses_delete = True
    result = apply(duration="ONE_MONTH")
    assert not [c for c in apple.calls if c[0] == "create"]
    assert result.intro_offer_failed == 2
    assert result.intro_offer_lost_territories == []
    assert "US" in result.intro_offer_error and "FR" in result.intro_offer_error


@pytest.mark.parametrize(
    "offers",
    [
        [_offer("a", "FRA"), _offer("b", "FRA", startDate=FAR_FUTURE)],
        [_offer("a", "FRA", startDate=FAR_FUTURE)],
        [_offer("a", "FRA", offerMode=None)],
        [_offer("a", "FRA", targetSubscriptionPlanType="MONTHLY")],
        [_offer("a", "ZZZ")],
        # Apple names the territory only inside the id: enough to avoid a second offer, not to delete.
        [_offer(base64.b64encode(jsonlib.dumps({"i": "FR"}).encode()).decode(), None)],
    ],
    ids=["two-offers", "not-started", "no-mode", "monthly-plan", "unknown-territory", "territory-only-in-id"],
)
def test_an_offer_it_does_not_understand_is_left_alone_and_named(apple, apply, offers):
    apple.price("USA", "FRA")
    apple.offers = list(offers)
    result = apply(duration="ONE_MONTH")
    assert apple.deleted() == []
    assert ("create", "USA") in apple.calls
    assert ("ZZZ" if offers[0] == _offer("a", "ZZZ") else "FR") in result.intro_offer_error


def test_the_wanted_trial_beside_a_monthly_plan_offer_is_kept(apple, apply):
    apple.price("FRA")
    apple.offers = [_offer("a", "FRA"), _offer("b", "FRA", targetSubscriptionPlanType="MONTHLY")]
    result = apply()
    assert apple.calls == []
    assert (result.intro_offer_kept, result.intro_offer_error) == (1, None)


def test_an_offer_where_the_price_starts_later_is_left_alone(apple, apply):
    apple.priced = {"USA": None, "FRA": FAR_FUTURE}
    apple.offers = [_offer("us", "USA"), _offer("fr", "FRA")]
    result = apply()
    assert apple.calls == []
    assert result.intro_offer_error is None


def test_a_country_with_only_the_monthly_price_gets_and_loses_no_trial(apple, apply):
    apple.price("USA", "FRA", "DEU")
    apple.only_monthly = {"FRA", "DEU"}
    apple.offers = [_offer("fr", "FRA", duration="ONE_MONTH")]
    result = apply()
    assert apple.calls == [("create", "USA")]
    assert "Left unchanged" in result.intro_offer_error and "FR" in result.intro_offer_error


def test_a_monthly_price_does_not_confirm_an_upfront_write(apple, apply):
    apple.price("USA", "FRA")
    apple.only_monthly = {"FRA"}
    apple.price_error = ASCNetworkError(TimeoutError())
    apple.offers = [_offer("us", "USA"), _offer("de", "DEU")]
    result = apply("FR")
    assert (result.applied, result.failed) == (0, 1)
    assert apple.deleted() == []


def test_an_expired_offer_does_not_count_as_the_trial(apple, apply):
    apple.price("USA")
    apple.offers = [_offer("old", "USA", startDate=LONG_PAST, endDate=LONG_PAST)]
    apply()
    assert apple.calls == [("create", "USA")]


def test_offers_on_a_second_page_are_seen(apple, apply):
    apple.price("USA", "FRA")
    apple.offers = [_offer("us", "USA")]
    apple.second_page = [_offer("fr", "FRA")]
    result = apply()
    assert apple.calls == []
    assert result.intro_offer_kept == 2
