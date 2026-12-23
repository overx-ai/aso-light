"""Bug 078: a clone must not bring back offers that have ended, or change their plan."""

from __future__ import annotations

import base64
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from app.models.clone_operation import CloneOperation
from app.models.subscription import Subscription
from app.services.asc import clone as clone_module
from app.services.asc.clone import SubscriptionCloner, offers_to_copy
from app.services.asc.errors import ASCNetworkError
from tests.test_clone_archive_gating import (
    ARCHIVE_ONLY_SCOPE,
    SOURCE_ASC_ID,
    _Pricing,
    _Session,
)

APPLE_TODAY = date(2026, 3, 9)


class _Clock(datetime):
    @classmethod
    def now(cls, tz=None) -> datetime:
        # Already the next day in UTC.
        return datetime(2026, 3, 10, 3, tzinfo=timezone.utc).astimezone(tz)


@pytest.fixture(autouse=True)
def _late_evening_at_apple(monkeypatch):
    monkeypatch.setattr(clone_module, "datetime", _Clock)


def _day(offset: int) -> str:
    return (APPLE_TODAY + timedelta(days=offset)).isoformat()


def _offer(
    territory: str | None, start: str | None = None, end: str | None = None, plan: str | None = None,
    related: str | None = None,
) -> dict:
    """``territory`` is the alpha-2 code inside the id, ``related`` the alpha-3 one of the relationship."""
    offer_id = base64.b64encode(json.dumps({"i": territory}).encode()).decode() if territory else "opaque"
    relationships = {"territory": {"data": {"type": "territories", "id": related} if related else None}}
    return {"included": [], "resource": {"id": offer_id, "relationships": relationships, "attributes": {
        "offerMode": "FREE_TRIAL", "duration": "ONE_WEEK", "numberOfPeriods": 1,
        "startDate": start, "endDate": end, "targetSubscriptionPlanType": plan,
    }}}


class _OfferPricing(_Pricing):
    def __init__(self, offers: list[dict], target_offers: list[dict]) -> None:
        super().__init__()
        self.offers = offers
        self.target_offers = target_offers
        self.created: list[tuple] = []

    async def list_subscription_introductory_offers(self, asc_id: str) -> list[dict]:
        return self.offers if asc_id == SOURCE_ASC_ID else self.target_offers

    async def create_subscription_introductory_offer(self, **offer) -> dict:
        self.created.append((offer["territory_id"], offer["start_date"], offer["end_date"]))
        return {}


async def _clone(*offers: dict, on_target: tuple[dict, ...] = ()) -> tuple[_OfferPricing, dict, dict]:
    pricing = _OfferPricing(list(offers), list(on_target))
    cloner = SubscriptionCloner(pricing, session=_Session(), app_id=1, app_asc_id="a", operation=CloneOperation())
    source = Subscription(asc_subscription_id=SOURCE_ASC_ID, group_id=1)
    result = await cloner.clone(source, "new.id", None, scope=ARCHIVE_ONLY_SCOPE | {"intro_offers": True})
    step = next(step for step in result["steps"] if step["name"] == "intro_offers")
    return pricing, result, step


async def test_an_ended_offer_is_not_copied():
    pricing, result, step = await _clone(_offer("DE", _day(-90), _day(-1)), _offer("US", _day(-90)))

    assert pricing.created == [("USA", None, None)]
    assert (step["status"], step["completed"], step["total"]) == ("done", 1, 1)
    assert "1 ended" in step["detail"]
    assert result["archive_status"] == "done"


@pytest.mark.parametrize(("start", "end", "sent"), [
    (-90, 0, (None, 0)), (-90, 30, (None, 30)), (10, 30, (10, 30)), (0, None, (0, None)),
])
async def test_dates_that_still_matter_are_kept(start, end, sent):
    pricing, _, step = await _clone(_offer("US", _day(start), end if end is None else _day(end)))

    assert pricing.created == [("USA", *(day if day is None else _day(day) for day in sent))]
    assert "detail" not in step


async def test_an_unreadable_end_date_is_left_to_apple():
    pricing, _, _ = await _clone(_offer("US", None, "soon"))

    assert pricing.created == [("USA", None, "soon")]


async def test_an_offer_for_another_plan_is_named_not_copied():
    pricing, result, step = await _clone(_offer("DE", plan="MONTHLY"), _offer("US", plan="UPFRONT"))

    assert pricing.created == [("USA", None, None)]
    assert "DE" in step["detail"] and "US" not in step["detail"]
    assert step["status"] == "done"
    assert (result["errors"], result["archive_status"]) == ([], "done")


@pytest.mark.parametrize("on_target", [
    _offer("US", _day(-5), _day(5)), _offer("US", plan="MONTHLY"),
], ids=["the-offer-before-it", "a-monthly-plan-offer-made-by-hand"])
async def test_a_retry_copies_an_offer_the_target_still_lacks(on_target):
    current, following = _offer("US", _day(-90), _day(5)), _offer("US", _day(6))

    pricing, _, _ = await _clone(current, following, on_target=(on_target,))

    assert ("USA", _day(6), None) in pricing.created


async def test_a_retry_does_not_repeat_offers_the_target_has():
    offers = (_offer("US", _day(-90), _day(5)), _offer("US", _day(6)))
    on_target = (_offer("US", _day(-5), _day(5)), _offer("US", _day(6)))

    pricing, _, step = await _clone(*offers, on_target=on_target)

    assert pricing.created == []
    assert (step["status"], step["completed"]) == ("done", 2)


def test_the_preview_counts_only_what_is_copied():
    copied, _ = offers_to_copy([_offer("US"), _offer("DE", end=_day(-1)), _offer("FR", plan="MONTHLY")])

    assert [entry["resource"]["id"] for entry in copied] == [_offer("US")["resource"]["id"]]


@pytest.mark.parametrize("in_id", ["DE", None, "ZZ"], ids=["another-in-the-id", "opaque-id", "unknown-in-the-id"])
async def test_the_country_apple_names_wins_over_the_one_in_the_id(in_id):
    pricing, result, step = await _clone(_offer(in_id, related="FRA"))

    assert pricing.created == [("FRA", None, None)]
    assert (step["status"], result["errors"]) == ("done", [])


@pytest.mark.parametrize("in_id", [None, "ZZ"], ids=["opaque-id", "unknown-in-the-id"])
async def test_a_trial_without_a_readable_country_is_an_error_and_not_created(in_id):
    pricing, result, step = await _clone(_offer(in_id), _offer("US"))

    assert pricing.created == [("USA", None, None)]
    assert (step["status"], step["completed"], step["total"]) == ("partial", 1, 2)
    [error] = result["errors"]
    assert "country" in error and "FREE_TRIAL" in error
    assert result["archive_status"] == "skipped"


async def test_a_paid_offer_gets_the_price_point_of_the_country_apple_names(monkeypatch):
    looked_up, sent = [], []

    async def get_price_points(self, asc_id, territory_code):
        looked_up.append(territory_code)
        return [{"customer_price": "4.99", "price_point_id": "pp"}]

    async def create(self, **offer):
        sent.append((offer["territory_id"], offer["price_point_id"]))

    monkeypatch.setattr(_OfferPricing, "get_price_points", get_price_points, raising=False)
    monkeypatch.setattr(_OfferPricing, "create_subscription_introductory_offer", create)
    paid = _offer(None, related="FRA")
    paid["resource"]["id"] = base64.b64encode(json.dumps({"p": "4.99"}).encode()).decode()
    paid["resource"]["attributes"]["offerMode"] = "PAY_UP_FRONT"

    _, result, _ = await _clone(paid)

    assert (looked_up, sent, result["errors"]) == (["FRA"], [("FRA", "pp")], [])


async def test_a_retry_knows_the_offers_of_the_target_by_the_country_apple_names():
    pricing, _, step = await _clone(_offer("US"), on_target=(_offer(None, related="USA"),))

    assert pricing.created == []
    assert (step["status"], step["completed"]) == ("done", 1)


async def test_an_outage_stops_the_offers(monkeypatch):
    """Bug 154."""
    calls = []

    async def no_answer(self, **offer):
        calls.append(offer["territory_id"])
        raise ASCNetworkError(TimeoutError("read timed out"))

    monkeypatch.setattr(_OfferPricing, "create_subscription_introductory_offer", no_answer)

    _, result, step = await _clone(_offer("US"), _offer("DE"), _offer("FR"))

    assert calls == ["USA"]
    assert (step["status"], step["completed"], step["total"]) == ("partial", 0, 3)
    assert "DEU, FRA" in result["errors"][-1]
