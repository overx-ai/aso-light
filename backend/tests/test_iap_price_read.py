"""Spec 037 and bug 073: reading in-app purchase prices stores what the sync stores."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException
from fastmcp.exceptions import ToolError
from sqlalchemy import select

from app.api.v1 import pricing as pricing_routes
from app.db.session import async_session_factory
from app.mcp.server import mcp
from app.models.iap import IAPPrice, InAppPurchase
from app.models.subscription import Subscription, SubscriptionPrice
from app.models.territory import Territory
from app.services.asc.errors import ASCAPIError
from app.services.asc.pricing import APPLE_PRICING_TZ, ASCPricingService
from app.services.pricing.sync import sync_iap_prices, sync_subscription_prices
from tests._async_harness import run_async
from tests.test_iap_apply_stale_cache import (  # noqa: F401
    CACHED_PRICE,
    LADDER,
    _live,
    _seed,
    apple,
)
from tests.test_price_versions import _seed_subscription
from tests.test_pricing_fixes import _seed_iap_fixture, _StubClient

NEXT_MONTH = (datetime.now(APPLE_PRICING_TZ).date() + timedelta(days=30)).isoformat()


async def _read_rest(ids: tuple[int, int, int]):
    async with async_session_factory() as session:
        result = await pricing_routes.get_iap_prices(
            app_id=ids[0], iap_id=ids[1], current_user={"user_id": str(ids[2])}, session=session,
        )
        await session.commit()
        return result


async def _read_mcp(ids: tuple[int, int, int]):
    return await (await mcp.get_tool("pricing_get_iap_prices")).fn(app_id=ids[0], iap_id=ids[1])


@pytest.fixture(params=[(_read_rest, HTTPException), (_read_mcp, ToolError)], ids=["rest", "mcp"])
def reader(request):
    return request.param


async def _stored(model, column, product_id: int) -> dict[str, tuple[float, str | None]]:
    async with async_session_factory() as session:
        rows = await session.execute(
            select(Territory.code, model.customer_price, model.price_point_id)
            .join(Territory, Territory.id == model.territory_id).where(column == product_id)
        )
        return {code: (price, point) for code, price, point in rows}


def test_a_scheduled_price_is_neither_shown_nor_stored(monkeypatch, apple, reader):  # noqa: F811
    # Apple's currency wins over the one we list for the territory, which fills in a missing one.
    apple.schedule = [
        _live("USA", "pp-low", end=NEXT_MONTH) | {"currency_code": ""},
        _live("USA", "pp-high", start=NEXT_MONTH),
        _live("FRA", "pp-mid") | {"currency_code": "CHF"},
        _live("ZZZ", "pp-mid"),
    ]

    async def go():
        ids = await _seed(monkeypatch, ["US", "DE"])
        return await reader[0](ids), await _stored(IAPPrice, IAPPrice.iap_id, ids[1])

    answer, stored = run_async(go())
    assert {(p.territory_code, p.customer_price, p.price_point_id, p.currency_code) for p in answer.prices} == {
        ("US", LADDER["pp-low"], "pp-low", "USD"), ("FR", LADDER["pp-mid"], "pp-mid", "CHF"),
    }
    assert stored == {"US": (LADDER["pp-low"], "pp-low"), "FR": (LADDER["pp-mid"], "pp-mid")}


def test_a_failed_read_changes_no_row(monkeypatch, apple, reader):  # noqa: F811
    apple.read_error = ASCAPIError(500, {"errors": [{"detail": "server error"}]})

    async def go():
        ids = await _seed(monkeypatch, ["US"])
        with pytest.raises(reader[1]):
            await reader[0](ids)
        return await _stored(IAPPrice, IAPPrice.iap_id, ids[1])

    assert run_async(go()) == {"US": (CACHED_PRICE, "pp-us")}


def test_both_syncs_run_without_a_request_or_an_mcp_context(monkeypatch):
    listed = [_live("USA", "pp-low"), _live("ZZZ", "pp-low")]

    async def answer(self, product_id, known_amounts=None):
        return listed

    monkeypatch.setattr(ASCPricingService, "get_iap_price_schedule", answer)
    monkeypatch.setattr(ASCPricingService, "get_subscription_prices", answer)

    async def go():
        app_id, iap_id, _ = await _seed_iap_fixture()
        sub_id = await _seed_subscription(app_id)
        async with async_session_factory() as session:
            for price in (LADDER["pp-low"], LADDER["pp-mid"]):  # insert, then update
                listed[0] = listed[0] | {"customer_price": price}
                iap, sub = await session.get(InAppPurchase, iap_id), await session.get(Subscription, sub_id)
                assert len(await sync_iap_prices(session, _StubClient(), iap)) == 1
                assert len(await sync_subscription_prices(session, _StubClient(), sub)) == 1
            await session.commit()
        return (
            await _stored(IAPPrice, IAPPrice.iap_id, iap_id),
            await _stored(SubscriptionPrice, SubscriptionPrice.subscription_id, sub_id),
        )

    assert run_async(go()) == ({"US": (LADDER["pp-mid"], "pp-low")},) * 2
