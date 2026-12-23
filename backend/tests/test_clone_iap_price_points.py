"""Bugs 087, 101: a cloned in-app purchase gets the prices Apple holds, with ids of its own."""
from __future__ import annotations

import base64
import json
import uuid

import httpx
import pytest

from app.db.base import Base
from app.db.session import async_session_factory, engine
from app.models.app import App
from app.models.clone_operation import CloneOperation
from app.models.credential import ASCCredential
from app.models.iap import InAppPurchase
from app.models.user import User
from app.services.asc.clone import SCREENSHOT_NOT_COPIED_DETAIL, IAPCloner
from app.services.asc.errors import ASCAPIError
from app.services.asc.price_point_cache import compute_price_point_id
from tests._async_harness import run_async

PRICES_ONLY = {"localizations": False, "price_schedule": True, "screenshot": False}
SCREENSHOT_ONLY = {"localizations": False, "price_schedule": False, "screenshot": True}
SOURCE, TARGET = "1111", "2222"
LATER, LATER_STILL = "2999-01-01", "2999-02-01"
REFUSED = ASCAPIError(500, {"errors": [{"detail": "server error"}]})


def _price(
    territory: str, tier: str, start: str | None = None, end: str | None = None, product: str = SOURCE,
) -> dict:
    return {
        "territory_code": territory, "price_point_id": compute_price_point_id(product, territory, tier),
        "start_date": start, "end_date": end,
    }


class _Pricing:
    def __init__(
        self, schedule: list[dict] | ASCAPIError, base: str | ASCAPIError = "USA",
        on_target: list[dict] | ASCAPIError = [], target_base: str = "USA",
    ) -> None:
        self.schedule = schedule
        self.base = base
        self.on_target = on_target
        self.target_base = target_base
        self.sent: list[dict] = []
        self.target = f"{TARGET}{uuid.uuid4().hex[:8]}"

    async def get_iap_detail(self, _asc_iap_id):
        return {"attributes": {"inAppPurchaseType": "CONSUMABLE"}}

    async def list_iaps(self, _app_id):
        return []

    async def create_iap(self, **_kwargs):
        return {"id": self.target}

    async def list_iap_schedule_entries(self, asc_iap_id):
        schedule = self.on_target if asc_iap_id == self.target else self.schedule
        if isinstance(schedule, ASCAPIError):
            raise schedule
        return schedule

    async def get_iap_base_territory(self, asc_iap_id):
        if asc_iap_id == self.target:
            return self.target_base
        if isinstance(self.base, ASCAPIError):
            raise self.base
        return self.base

    async def set_iap_price(self, **kwargs):
        self.sent.append(kwargs)

    async def get_iap_review_screenshot(self, _asc_iap_id):
        return {"attributes": {"imageAsset": {"templateUrl": "https://apple.test/{w}x{h}.{f}"}}}


def _decoded(price_point_id: str) -> dict:
    return json.loads(base64.b64decode(price_point_id + "=" * (-len(price_point_id) % 4)))


async def _clone(pricing: _Pricing, scope: dict = PRICES_ONLY) -> dict:
    """Clones a purchase that has no prices stored locally."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as session:
        user = User(email=f"clone-iap-{suffix}@example.com", password_hash="x", name="Owner")
        session.add(user)
        await session.flush()
        cred = ASCCredential(
            user_id=user.id, name="ASC", issuer_id=suffix, key_id=suffix, private_key_encrypted="enc",
        )
        session.add(cred)
        await session.flush()
        app = App(
            credential_id=cred.id, asc_app_id=suffix, bundle_id=f"ai.overx.{suffix}", name="App", platform="ios",
        )
        session.add(app)
        await session.flush()
        source = InAppPurchase(
            app_id=app.id, asc_iap_id=f"{SOURCE}{suffix}", name="Coins", product_id="coins", iap_type="CONSUMABLE",
        )
        session.add(source)
        await session.flush()
        result = await IAPCloner(pricing, session, app.id, suffix, CloneOperation()).clone(
            source, f"coins.{suffix}", None, scope,
        )
        await session.rollback()
    return result


def _step(result: dict) -> tuple[str, str]:
    return result["steps"][-1]["name"], result["steps"][-1]["status"]


def test_the_prices_at_apple_are_copied_with_ids_of_the_new_product():
    pricing = _Pricing([_price("USA", "10020"), _price("DEU", "10035")], base="DEU")

    result = run_async(_clone(pricing))

    assert result["errors"] == []
    assert _step(result) == ("price_schedule", "done")
    [call] = pricing.sent
    assert (call["iap_id"], call["base_territory_alpha3"]) == (pricing.target, "DEU")
    assert [_decoded(e["price_point_id"]) for e in call["price_entries"]] == [
        {"s": pricing.target, "t": "USA", "p": "10020"},
        {"s": pricing.target, "t": "DEU", "p": "10035"},
    ]


def test_planned_changes_are_copied_and_past_prices_are_not():
    pricing = _Pricing([
        _price("USA", "1", None, "2001-01-01"),
        _price("USA", "2", "2001-01-01", LATER),
        _price("USA", "3", LATER, None),
        _price("FRA", "4", LATER, LATER_STILL),
    ])

    run_async(_clone(pricing))

    [call] = pricing.sent
    assert [
        (e["territory_code"], _decoded(e["price_point_id"])["p"], e.get("start_date"), e.get("end_date"))
        for e in call["price_entries"]
    ] == [("USA", "2", None, LATER), ("USA", "3", LATER, None), ("FRA", "4", LATER, LATER_STILL)]


def test_a_retry_sends_nothing_when_the_new_product_has_the_same_prices():
    """Bug 156."""
    pricing = _Pricing(
        [_price("USA", "1", "2001-01-01", LATER), _price("USA", "2", LATER), _price("DEU", "3")],
        on_target=[
            _price("DEU", "3", product=TARGET), _price("USA", "2", LATER, product=TARGET),
            _price("USA", "1", product=TARGET),
        ],
    )

    result = run_async(_clone(pricing))

    assert _step(result) == ("price_schedule", "done")
    assert result["errors"] == pricing.sent == []


@pytest.mark.parametrize(("on_target", "base", "named"), [
    ([_price("USA", "1", product=TARGET), _price("DEU", "9", product=TARGET)], "USA", "DEU"),
    ([_price("USA", "1", product=TARGET)], "USA", "DEU"),
    ([_price(c, t, product=TARGET) for c, t in (("USA", "1"), ("DEU", "3"), ("FRA", "3"))], "USA", "FRA"),
    ([_price("USA", "1", product=TARGET), _price("DEU", "3", end=LATER, product=TARGET)], "USA", "DEU"),
    ([_price("USA", "1", product=TARGET), _price("DEU", "3", product=TARGET)], "DEU", "base country DEU"),
], ids=["other-price", "missing", "added", "end-date", "base"])
def test_prices_set_by_hand_on_the_new_product_are_named_and_kept(on_target, base, named):
    pricing = _Pricing([_price("USA", "1"), _price("DEU", "3")], on_target=on_target, target_base=base)

    result = run_async(_clone(pricing))

    assert pricing.sent == []
    assert _step(result) == ("price_schedule", "failed")
    [error] = result["errors"]
    assert f": {named}" in error


@pytest.mark.parametrize("pricing", [
    _Pricing(REFUSED), _Pricing([_price("USA", "1")], base=REFUSED), _Pricing([_price("USA", "1")], on_target=REFUSED),
], ids=["schedule", "base-territory", "new-product"])
def test_unreadable_prices_fail_the_step_and_send_nothing(pricing):
    result = run_async(_clone(pricing))

    assert _step(result) == ("price_schedule", "failed")
    assert result["errors"] == ["price_schedule: server error"]
    assert pricing.sent == []


def test_two_planned_prices_for_one_day_fail_the_step_and_send_nothing():
    pricing = _Pricing([_price("USA", "1"), _price("USA", "2", LATER), _price("USA", "3", LATER)])

    result = run_async(_clone(pricing))

    assert _step(result) == ("price_schedule", "failed")
    assert pricing.sent == []


def test_a_source_without_prices_at_apple_is_skipped_without_an_error():
    pricing = _Pricing([])

    result = run_async(_clone(pricing))

    assert _step(result) == ("price_schedule", "skipped")
    assert result["errors"] == pricing.sent == []


@pytest.mark.parametrize("answer", [httpx.Response(403), httpx.ConnectError("down")], ids=["refused", "network"])
def test_a_screenshot_that_cannot_be_downloaded_fails_the_step(monkeypatch, answer):
    def handler(_request: httpx.Request) -> httpx.Response:
        if isinstance(answer, Exception):
            raise answer
        return answer

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw),
    )

    result = run_async(_clone(_Pricing([]), SCREENSHOT_ONLY))

    assert _step(result) == ("screenshot", "failed")
    assert result["errors"] == [f"screenshot: {SCREENSHOT_NOT_COPIED_DETAIL}"]
