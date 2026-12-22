"""Bug 078: a clone must not bring back offers that have ended, or change their plan."""

from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta

import pytest

from app.models.subscription import Subscription
from app.services.asc.clone import SubscriptionCloner, offers_to_copy
from app.services.asc.pricing import APPLE_PRICING_TZ
from tests.test_clone_archive_gating import (
    ARCHIVE_ONLY_SCOPE,
    SOURCE_ASC_ID,
    _Pricing,
    _Session,
)


def _day(offset: int) -> str:
    return (datetime.now(APPLE_PRICING_TZ).date() + timedelta(days=offset)).isoformat()


def _offer(territory: str, start: str | None = None, end: str | None = None, plan: str | None = None) -> dict:
    offer_id = base64.b64encode(json.dumps({"i": territory}).encode()).decode()
    return {"included": [], "resource": {"id": offer_id, "attributes": {
        "offerMode": "FREE_TRIAL", "duration": "ONE_WEEK", "numberOfPeriods": 1,
        "startDate": start, "endDate": end, "targetSubscriptionPlanType": plan,
    }}}


class _OfferPricing(_Pricing):
    def __init__(self, offers: list[dict]) -> None:
        super().__init__()
        self.offers = offers
        self.created: list[tuple] = []

    async def list_subscription_introductory_offers(self, asc_id: str) -> list[dict]:
        return self.offers if asc_id == SOURCE_ASC_ID else []

    async def create_subscription_introductory_offer(self, **offer) -> dict:
        self.created.append((offer["territory_id"], offer["start_date"], offer["end_date"]))
        return {}


async def _clone(*offers: dict) -> tuple[_OfferPricing, dict, dict]:
    pricing = _OfferPricing(list(offers))
    cloner = SubscriptionCloner(pricing, session=_Session(), app_id=1, app_asc_id="a")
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


def test_the_preview_counts_only_what_is_copied():
    copied, _ = offers_to_copy([_offer("US"), _offer("DE", end=_day(-1)), _offer("FR", plan="MONTHLY")])

    assert [entry["resource"]["id"] for entry in copied] == [_offer("US")["resource"]["id"]]
