"""A subscription's current price is the schedule row in effect today (docs/bugs/014).

Apple lists every row of a price schedule: the undated initial price,
past changes and changes that have not started yet. The sync used to keep
whichever came last, from the first 200 rows only.
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

TESTS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS_DIR))
sys.path.insert(0, str(TESTS_DIR.parent))

from _async_harness import run_async  # noqa: E402

TODAY = date(2026, 10, 3)


def _row(rid, territory, pp, start):
    return {
        "id": rid, "type": "subscriptionPrices",
        "attributes": {"startDate": start, "preserved": False},
        "relationships": {
            "subscriptionPricePoint": {"data": {"type": "subscriptionPricePoints", "id": pp}},
            "territory": {"data": {"type": "territories", "id": territory}},
        },
    }


def _pp(pp, price):
    return {"type": "subscriptionPricePoints", "id": pp,
            "attributes": {"customerPrice": str(price), "proceeds": "1"}}


PAGES = {
    "first": {
        "data": [
            # The scheduled row is listed last: it must not win.
            _row("r1", "BTN", "pp-btn-old", None),
            _row("r2", "BTN", "pp-btn-new", "2026-10-04"),
            _row("r3", "ZAF", "pp-zaf", None),
        ],
        "included": [_pp("pp-btn-old", 1.99), _pp("pp-btn-new", 2.99),
                     _pp("pp-zaf", 32.99)],
        "links": {"next": "https://api.example/next"},
    },
    "https://api.example/next": {
        "data": [
            _row("r4", "GEO", "pp-geo-change", "2026-10-01"),
            _row("r5", "GEO", "pp-geo-initial", None),
        ],
        "included": [_pp("pp-geo-change", 0.99), _pp("pp-geo-initial", 2.99)],
        "links": {},
    },
}


class _Client:
    async def _get(self, path, params=None):
        return PAGES["first" if path.startswith("/subscriptions/") else path]


def test_the_sync_keeps_the_row_in_effect_on_every_page():
    from app.services.asc.pricing import ASCPricingService

    rows = run_async(
        ASCPricingService(_Client()).get_subscription_prices("sub-1", today=TODAY)
    )
    current = {r["territory_code"]: r["customer_price"] for r in rows}
    assert current == {"BTN": 1.99, "ZAF": 32.99, "GEO": 0.99}
    assert len(rows) == 3


class _OnePage:
    def __init__(self, page):
        self.page = page

    async def _get(self, path, params=None):
        return self.page


def test_a_change_starting_today_is_in_effect_and_a_future_only_territory_is_unpriced():
    from app.services.asc.pricing import ASCPricingService

    page = {
        "data": [
            _row("r1", "BTN", "pp-btn-old", None),
            _row("r2", "BTN", "pp-btn-new", TODAY.isoformat()),
            _row("r3", "NPL", "pp-npl", "2026-10-04"),
        ],
        "included": [_pp("pp-btn-old", 1.99), _pp("pp-btn-new", 2.99),
                     _pp("pp-npl", 4.99)],
        "links": {},
    }
    rows = run_async(
        ASCPricingService(_OnePage(page)).get_subscription_prices("sub-1", today=TODAY)
    )
    assert {r["territory_code"]: r["customer_price"] for r in rows} == {"BTN": 2.99}


class _FailingNextPage:
    async def _get(self, path, params=None):
        from app.services.asc.errors import ASCAPIError

        if path.startswith("/subscriptions/"):
            return PAGES["first"]
        raise ASCAPIError(500, {"errors": [{"detail": "server error"}]})


def test_a_later_page_that_fails_raises_instead_of_truncating():
    from app.services.asc.errors import ASCAPIError
    from app.services.asc.pricing import ASCPricingService

    with pytest.raises(ASCAPIError):
        run_async(
            ASCPricingService(_FailingNextPage()).get_subscription_prices(
                "sub-1", today=TODAY,
            )
        )


def _plan_row(rid, territory, pp, start, plan):
    row = _row(rid, territory, pp, start)
    row["attributes"]["planType"] = plan
    return row


@pytest.mark.parametrize("upfront_plan", ["UPFRONT", None])
@pytest.mark.parametrize("monthly_start", [None, "2026-10-01"])
@pytest.mark.parametrize("monthly_first", [True, False])
def test_the_upfront_price_wins_over_the_monthly_plan(upfront_plan, monthly_start, monthly_first):
    from app.services.asc.pricing import ASCPricingService

    rows = [
        _plan_row("m", "USA", "pp-monthly", monthly_start, "MONTHLY"),
        _plan_row("u", "USA", "pp-upfront", None, upfront_plan),
    ]
    page = {
        "data": [*(rows if monthly_first else rows[::-1]), _plan_row("d", "DEU", "pp-monthly", None, "MONTHLY")],
        "included": [_pp("pp-monthly", 4.99), _pp("pp-upfront", 49.99)],
        "links": {},
    }
    found = run_async(
        ASCPricingService(_OnePage(page)).get_subscription_prices("sub-1", today=TODAY)
    )
    assert {r["territory_code"]: r["customer_price"] for r in found} == {"USA": 49.99}


@pytest.mark.parametrize("monthly_first", [True, False])
def test_the_first_upfront_date_is_found_beside_the_monthly_plan(monthly_first):
    from app.services.asc.pricing import NO_UPFRONT_PRICE, ASCPricingService

    rows = [
        _plan_row("m1", "USA", "pp", None, "MONTHLY"),
        _plan_row("m2", "FRA", "pp", None, "MONTHLY"),
        _plan_row("m3", "DEU", "pp", None, "MONTHLY"),
        _plan_row("u1", "USA", "pp", None, "UPFRONT"),
        _plan_row("u2", "FRA", "pp", "2026-10-04", "UPFRONT"),
    ]
    page = {"data": rows if monthly_first else rows[::-1], "links": {}}
    found = run_async(
        ASCPricingService(_OnePage(page)).get_subscription_price_territories("sub-1")
    )
    assert found == {"USA": "", "FRA": "2026-10-04", "DEU": NO_UPFRONT_PRICE}


@pytest.mark.parametrize("reverse", [False, True])
def test_upcoming_adds_the_first_later_upfront_price_only_where_none_is_in_effect(reverse):
    from app.services.asc.pricing import ASCPricingService

    rows = [
        _row("b1", "BTN", "pp-now", None),
        _row("b2", "BTN", "pp-later", "2026-10-04"),
        _plan_row("d1", "DEU", "pp-monthly", None, "MONTHLY"),
        _plan_row("d2", "DEU", "pp-monthly", "2026-10-04", "MONTHLY"),
        _plan_row("d3", "DEU", "pp-first", "2026-11-01", "UPFRONT"),
        _plan_row("d4", "DEU", "pp-later", "2026-12-01", "UPFRONT"),
        _plan_row("f1", "FRA", "pp-monthly", "2026-10-04", "MONTHLY"),
    ]
    page = {
        "data": rows[::-1] if reverse else rows,
        "included": [_pp("pp-now", 1.99), _pp("pp-first", 39.99), _pp("pp-later", 59.99),
                     _pp("pp-monthly", 4.99)],
        "links": {},
    }
    found = run_async(
        ASCPricingService(_OnePage(page)).get_subscription_prices(
            "sub-1", today=TODAY, with_upcoming=True,
        )
    )
    assert {r["territory_code"]: (r["customer_price"], r.get("starts_on")) for r in found} == {
        "BTN": (1.99, None), "DEU": (39.99, "2026-11-01"),
    }
