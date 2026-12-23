"""Bug 067: a subscription price whose amount Apple left out must not become a stored 0.00."""

from __future__ import annotations

import pytest

from app.services.asc.errors import ASCAPIError, asc_error_detail
from app.services.asc.pricing import ASCPricingService
from tests.test_subscription_price_sync_schedule import TODAY, _OnePage, _pp, _row


def _page(*included: dict) -> dict:
    return {"data": [_row("r1", "USA", "pp-usa", None)], "included": list(included), "links": {}}


@pytest.mark.parametrize(
    "included",
    [[], [_pp("another", 9.99)], [{"type": "subscriptionPricePoints", "id": "pp-usa", "attributes": {}}]],
    ids=["nothing-included", "another-point", "a-point-without-amount"],
)
async def test_a_price_without_an_amount_raises(included):
    with pytest.raises(ASCAPIError) as caught:
        await ASCPricingService(_OnePage(_page(*included))).get_subscription_prices("sub-1", today=TODAY)
    assert "USA" in asc_error_detail(caught.value)


async def test_a_price_of_zero_at_apple_is_kept():
    [price] = await ASCPricingService(_OnePage(_page(_pp("pp-usa", 0)))).get_subscription_prices(
        "sub-1", today=TODAY,
    )
    assert price["customer_price"] == 0
