"""An IAP apply replaces Apple's whole schedule, so it must send scheduled changes back (bug 071)."""

from __future__ import annotations

import pytest

from app.services.asc.errors import ASCAPIError
from app.services.asc.pricing import ASCPricingService
from tests._async_harness import run_async
from tests.test_iap_apply_stale_cache import _items, _live, _seed, apple, surface  # noqa: F401

NEXT, LATER = "2999-01-01", "2999-02-01"


@pytest.fixture
def sent(monkeypatch, apple) -> list[tuple]:  # noqa: F811
    """What each apply sends, as (territory, point, start, end). Apple keeps it unless told otherwise."""
    entries: list[tuple] = []

    async def _set(self, iap_id, price_entries, base_territory_alpha3="USA"):
        entries[:] = [
            (e["territory_code"], e["price_point_id"], e.get("start_date"), e.get("end_date"))
            for e in price_entries
        ]
        apple.schedule = [
            _live(*entry) for entry in entries if not (getattr(apple, "drops_dates", False) and entry[2])
        ]
        if getattr(apple, "fails_after_write", False):
            apple.read_error = ASCAPIError(500, {"errors": [{"detail": "Apple is down"}]})
        return {}

    monkeypatch.setattr(ASCPricingService, "set_iap_price", _set)
    return entries


def _apply(monkeypatch, surface, cached: list[str], *codes: str):  # noqa: F811
    async def go():
        return await surface.apply(await _seed(monkeypatch, cached), _items("pp-mid", *codes))

    return run_async(go())


def test_untouched_territories_keep_their_dates(monkeypatch, apple, surface, sent):  # noqa: F811
    apple.schedule = [
        _live("DEU", "pp-low", None, NEXT), _live("DEU", "pp-high", NEXT),
        _live("USA", "pp-low", "2020-01-01", LATER),
        _live("FRA", "pp-high", NEXT, LATER),
    ]

    result = _apply(monkeypatch, surface, ["DE", "US"], "FR")

    assert sorted(sent, key=str) == sorted([
        ("FR", "pp-mid", None, None),
        ("DE", "pp-low", None, NEXT), ("DE", "pp-high", NEXT, None),
        ("US", "pp-low", None, LATER),
        ("FR", "pp-high", NEXT, LATER),
    ], key=str)
    assert (result.applied, result.failed) == (1, 0)
    assert [notice[:3] for notice in result.notices] == ["FR:"], "only the changed territory is named"


def test_a_changed_territory_keeps_its_scheduled_change_and_says_so(monkeypatch, apple, surface, sent):  # noqa: F811
    apple.schedule = [
        _live("DEU", "pp-low", None, NEXT), _live("DEU", "pp-high", NEXT), _live("USA", "pp-low", None, LATER),
    ]

    result = _apply(monkeypatch, surface, ["DE", "US"], "DE", "US")

    assert set(sent) == {
        ("DE", "pp-mid", None, NEXT), ("DE", "pp-high", NEXT, None), ("US", "pp-mid", None, LATER),
    }
    assert len(result.notices) == 2
    assert "DE" in result.notices[0] and "19.99" in result.notices[0] and NEXT in result.notices[0]
    assert "US" in result.notices[1] and LATER in result.notices[1]


@pytest.mark.parametrize(("problem", "said"), [("drops_dates", NEXT), ("fails_after_write", "Apple is down")])
def test_a_change_apple_did_not_keep_is_reported(monkeypatch, apple, surface, sent, problem, said):  # noqa: F811
    apple.schedule = [_live("DEU", "pp-low"), _live("DEU", "pp-high", NEXT)]
    setattr(apple, problem, True)

    result = _apply(monkeypatch, surface, ["DE"], "FR")

    assert result.applied == 1
    assert len(result.notices) == 1 and said in result.notices[0]


def test_a_later_price_in_an_unknown_territory_refuses_the_apply(monkeypatch, apple, surface, sent):  # noqa: F811
    apple.schedule = [_live("DEU", "pp-low"), _live("XKX_NEW", "pp-high", NEXT)]

    with pytest.raises(surface.error) as refused:
        _apply(monkeypatch, surface, ["DE"], "FR")

    assert "XKX_NEW" in str(getattr(refused.value, "detail", refused.value))
    assert sent == []


def test_the_request_carries_dates_and_unique_ids():
    class _Client:
        async def _post(self, path, json):
            return json

    body = run_async(ASCPricingService(_Client()).set_iap_price("iap", [  # type: ignore[arg-type]
        {"territory_code": "DE", "price_point_id": "now", "end_date": NEXT},
        {"territory_code": "DE", "price_point_id": "then", "start_date": NEXT, "end_date": LATER},
        {"territory_code": "FR", "price_point_id": "plain"},
    ]))

    assert [price.get("attributes") for price in body["included"]] == [
        {"endDate": NEXT}, {"startDate": NEXT, "endDate": LATER}, None,
    ]
    ids = [price["id"] for price in body["included"]]
    assert len(set(ids)) == 3
    assert ids == [link["id"] for link in body["data"]["relationships"]["manualPrices"]["data"]]
