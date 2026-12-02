"""Bug 043: a failed IAP price read must not become a stored 0.00 price."""

from __future__ import annotations

import base64
import json

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.api.v1 import pricing as pricing_routes
from app.db.session import async_session_factory
from app.models.iap import IAPPrice
from app.services.asc.errors import ASCAPIError, asc_error_detail
from app.services.asc.pricing import IAP_PRICE_POINT_MISSING_DETAIL, ASCPricingService
from app.services.pricing.safety import UNKNOWN_CURRENT_PRICE_REASON, safety_skip_item
from tests._async_harness import run_async
from tests.test_iap_lifecycle import _RecordingClient
from tests.test_pricing_fixes import _seed_iap_fixture

_MANUAL_PRICES_URL = "https://asc.test/manualPrices"


def _manual_price_id(territory_alpha3: str) -> str:
    payload = json.dumps({"t": territory_alpha3, "p": "10"})
    return base64.b64encode(payload.encode()).decode().rstrip("=")


class _ScheduleClient(_RecordingClient):
    """One manual US price; the price-point page answers ``price_points``."""

    def __init__(self, price_points: tuple[int, dict]):
        super().__init__()
        self.http.responses = {
            "/iapPriceSchedule": (200, {"data": {"relationships": {
                "manualPrices": {"links": {"related": _MANUAL_PRICES_URL}},
            }}}),
            _MANUAL_PRICES_URL: (200, {"data": [
                {"type": "inAppPurchasePrices", "id": _manual_price_id("USA")},
            ]}),
            "/pricePoints": price_points,
        }

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


_RATE_LIMITED = (429, {"errors": [{"detail": "Rate limit exceeded"}]})


async def test_rate_limited_price_point_page_raises():
    svc = ASCPricingService(_ScheduleClient(_RATE_LIMITED))  # type: ignore[arg-type]

    with pytest.raises(ASCAPIError) as err:
        await svc.get_iap_price_schedule("IAP_1")
    assert err.value.status_code == 429


async def test_price_point_missing_from_the_ladder_raises():
    other = {"data": [{"id": "another-price-point", "attributes": {"customerPrice": "9.99"}}]}
    svc = ASCPricingService(_ScheduleClient((200, other)))  # type: ignore[arg-type]

    with pytest.raises(ASCAPIError) as err:
        await svc.get_iap_price_schedule("IAP_1")
    assert err.value.status_code == 502
    assert asc_error_detail(err.value) == IAP_PRICE_POINT_MISSING_DETAIL.format(territory="USA")


def test_failed_sync_stores_no_price(monkeypatch):
    async def _client(app, session):
        return _ScheduleClient(_RATE_LIMITED)

    monkeypatch.setattr(pricing_routes, "_get_asc_client_for_app", _client)

    async def _sync_then_count() -> int:
        app_id, iap_id, user_id = await _seed_iap_fixture()
        async with async_session_factory() as session:
            with pytest.raises(HTTPException):
                await pricing_routes.sync_iap_prices(
                    app_id=app_id,
                    iap_id=iap_id,
                    current_user={"user_id": str(user_id)},
                    session=session,
                )
            await session.commit()
            return await session.scalar(
                select(func.count()).select_from(IAPPrice).where(IAPPrice.iap_id == iap_id)
            )

    assert run_async(_sync_then_count()) == 0


@pytest.mark.parametrize("force", [False, True])
def test_zero_current_price_is_skipped_as_unknown(force):
    skip = safety_skip_item("US", current_price=0, new_price=4.99, force=force)

    assert skip is not None
    assert skip.reason == UNKNOWN_CURRENT_PRICE_REASON
    assert skip.diff_percent is None


def test_territory_without_a_current_price_stays_unchecked():
    assert safety_skip_item("US", current_price=None, new_price=4.99, force=False) is None


def test_force_still_overrides_the_band_on_a_known_price():
    assert safety_skip_item("US", current_price=1.0, new_price=9.99, force=True) is None
