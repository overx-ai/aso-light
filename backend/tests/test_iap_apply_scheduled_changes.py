"""An IAP apply replaces Apple's whole schedule, so it must send scheduled changes back (bug 071)."""

from __future__ import annotations

import json

import pytest

from app.db.session import async_session_factory
from app.services.asc.errors import ASCAPIError
from app.services.asc.pricing import ASCPricingService
from app.services.pricing.versions import list_versions
from tests._async_harness import run_async
from tests.test_iap_apply_stale_cache import _items, _live, _rows, _seed, apple, surface  # noqa: F401

NEXT, LATER = "2999-01-01", "2999-02-01"


@pytest.fixture
def sent(monkeypatch, apple) -> list[tuple]:  # noqa: F811
    """What each apply sends, as (territory, point, start, end).

    Apple then lists exactly that, unless ``apple.after_write(apple, before)`` changes it.
    """
    entries: list[tuple] = []

    async def _set(self, iap_id, price_entries, base_territory_alpha3="USA"):
        entries[:] = [
            (e["territory_code"], e["price_point_id"], e.get("start_date"), e.get("end_date"))
            for e in price_entries
        ]
        before, apple.schedule = apple.schedule, [_live(*entry) for entry in entries]
        apple.after_write(apple, before)
        return {}

    apple.after_write = lambda apple, before: None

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


def _drops_starts(apple, before):  # noqa: F811
    apple.schedule = [entry for entry in apple.schedule if not entry["start_date"]]


def _drops_handover_ends(apple, before):  # noqa: F811
    starts = {entry["start_date"] for entry in apple.schedule}
    apple.schedule = [
        entry | {"end_date": None} if entry["end_date"] in starts else entry for entry in apple.schedule
    ]


def _lists_nothing(apple, before):  # noqa: F811
    apple.schedule = []


def _lists_the_old_schedule(apple, before):  # noqa: F811
    apple.schedule = before


def _fails_with(error: Exception):
    def after_write(apple, before):  # noqa: F811
        apple.read_error = error

    return after_write


def test_a_missing_change_is_named_next_to_the_kept_ones(monkeypatch, apple, surface, sent):  # noqa: F811
    apple.schedule = [
        _live("DEU", "pp-low", None, NEXT), _live("DEU", "pp-high", NEXT), _live("USA", "pp-low", None, LATER),
    ]
    apple.after_write = _drops_starts

    result = _apply(monkeypatch, surface, ["DE", "US"], "DE", "US")

    assert result.applied == 2
    missing, kept = result.notices
    assert missing.count(f"DE on {NEXT}") == 1 and "US" not in missing
    assert kept.startswith("US:") and LATER in kept


def test_an_end_date_the_next_price_makes_redundant_is_not_reported(monkeypatch, apple, surface, sent):  # noqa: F811
    apple.schedule = [_live("DEU", "pp-low", None, NEXT), _live("DEU", "pp-high", NEXT)]
    apple.after_write = _drops_handover_ends

    assert _apply(monkeypatch, surface, ["DE"], "FR").notices == []
    assert ("DE", "pp-low", None, NEXT) in sent


@pytest.mark.parametrize(("after_write", "said"), [
    (_lists_nothing, "does not list the new prices yet"),
    (_lists_the_old_schedule, "does not list the new prices yet"),
    (_fails_with(ASCAPIError(500, {"errors": [{"detail": "Apple is down"}]})), "Apple is down"),
    (_fails_with(json.JSONDecodeError("Expecting value", "<html>", 0)), "could not be read"),
], ids=["empty", "outdated", "apple-error", "malformed"])
def test_an_unreadable_schedule_after_the_write_still_counts_as_applied(
    monkeypatch, apple, surface, sent, after_write, said,  # noqa: F811
):
    apple.schedule = [_live("DEU", "pp-low"), _live("DEU", "pp-high", NEXT)]
    apple.after_write = after_write

    async def go():
        ids = await _seed(monkeypatch, ["DE"])
        result = await surface.apply(ids, _items("pp-mid", "DE"))
        async with async_session_factory() as session:
            versions = await list_versions(session, app_id=ids[0], product_kind="iap", product_ref_id=ids[1])
        return result, versions, await _rows(ids[1])

    result, versions, rows = run_async(go())
    unchecked, kept = result.notices
    assert "could not be checked" in unchecked and said in unchecked
    assert "Expecting value" not in unchecked
    assert kept.startswith("DE:") and NEXT in kept
    assert (result.applied, result.failed, apple.reads) == (1, 0, 2)
    assert len(versions) == 1
    assert rows == {"DE": ("pp-mid", 5.99)}


def test_two_prices_that_start_on_the_same_day_refuse_the_apply(monkeypatch, apple, surface, sent):  # noqa: F811
    apple.schedule = [
        _live("DEU", "pp-low"), _live("DEU", "pp-mid", NEXT), _live("DEU", "pp-high", NEXT),
    ]

    with pytest.raises(surface.error, match=f"two prices for DE that start on {NEXT}"):
        _apply(monkeypatch, surface, ["DE"], "FR")

    assert sent == []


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
