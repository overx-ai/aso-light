"""Bug 077: after a subscription price sync the local rows are Apple's prices, no more and no less."""

from __future__ import annotations

import pytest
from sqlalchemy import select

from app.db.session import async_session_factory
from app.models.subscription import SubscriptionPrice
from app.models.territory import Territory
from app.services.asc.errors import ASCAPIError
from app.services.pricing.sync import SUBSCRIPTION_PRICE_TERRITORY_MISSING_DETAIL
from tests._async_harness import run_async
from tests.test_price_versions import _cache_sub_price, _seed_subscription
from tests.test_subscription_apply_unsynced import (  # noqa: F401
    LIVE_PRICE,
    _seed,
    _text,
    apple,
    surface,
)

OLD_PRICE = 1.23


async def _stored(sub_id: int) -> dict[str, tuple[float, str | None]]:
    async with async_session_factory() as session:
        rows = await session.execute(
            select(Territory.code, SubscriptionPrice.customer_price, SubscriptionPrice.price_point_id)
            .join(Territory, Territory.id == SubscriptionPrice.territory_id)
            .where(SubscriptionPrice.subscription_id == sub_id)
        )
        return {code: (price, point) for code, price, point in rows}


async def _seed_old_prices(monkeypatch, *codes: str) -> tuple[int, int, int]:
    ids = await _seed(monkeypatch, [])
    for code in codes:
        await _cache_sub_price(ids[1], code, OLD_PRICE, f"pp-{code}")
    return ids


@pytest.mark.parametrize(("priced", "expected"), [
    (["USA", "FRA", "ZZZ"], {"US": (LIVE_PRICE, "pp-live"), "FR": (LIVE_PRICE, "pp-live")}),
    ([], {}),
], ids=["one-dropped-one-new-one-unknown", "none-left"])
def test_the_rows_become_apples_prices(monkeypatch, apple, surface, priced, expected):  # noqa: F811
    apple.priced = priced

    async def go():
        ids = await _seed_old_prices(monkeypatch, "US", "DE")
        other = await _seed_subscription(ids[0])
        await _cache_sub_price(other, "DE", OLD_PRICE, "pp-DE")
        await surface.sync(ids)
        return await _stored(ids[1]), await _stored(other)

    assert run_async(go()) == (expected, {"DE": (OLD_PRICE, "pp-DE")})


@pytest.mark.parametrize("answer", ["refused", "without-a-territory"])
def test_an_incomplete_read_changes_no_row(monkeypatch, apple, surface, answer):  # noqa: F811
    apple.priced = ["USA", None]
    if answer == "refused":
        apple.read_error = ASCAPIError(500, {"errors": [{"detail": "server error"}]})

    async def go():
        ids = await _seed_old_prices(monkeypatch, "US", "DE")
        with pytest.raises(surface.error) as caught:
            await surface.sync(ids)
        return await _stored(ids[1]), _text(caught.value)

    stored, text = run_async(go())
    assert stored == {"US": (OLD_PRICE, "pp-US"), "DE": (OLD_PRICE, "pp-DE")}
    assert (SUBSCRIPTION_PRICE_TERRITORY_MISSING_DETAIL in text) == (answer == "without-a-territory")
