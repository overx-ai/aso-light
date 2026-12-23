"""Bug 044: an IAP apply re-submits Apple's live prices, not the local cache."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastmcp.exceptions import ToolError
from pydantic import ValidationError
from sqlalchemy import delete, select, update

from app.api.v1 import pricing as pricing_routes
from app.db.session import async_session_factory
from app.mcp import context as mcp_context
from app.mcp.server import mcp
from app.mcp.tools import pricing as mcp_pricing
from app.models.iap import IAPPrice, InAppPurchase
from app.models.territory import Territory
from app.schemas.pricing import PriceApplyRequest
from app.services.asc.errors import ASCAPIError
from app.services.asc.price_point_cache import PricePointCache, compute_price_point_id
from app.services.asc.pricing import ASCPricingService
from app.services.pricing.sync import (
    _prices_in_effect,
    refresh_iap_prices_for_apply,
    sync_iap_prices,
)
from app.services.pricing.versions import list_versions
from tests._async_harness import run_async
from tests.test_iap_lifecycle import _RecordingClient
from tests.test_iap_price_read_failures import _MANUAL_PRICES_URL, _ScheduleClient
from tests.test_pricing_fixes import _cache_prices, _seed_iap_fixture, _StubClient

LADDER = {"pp-low": 4.99, "pp-mid": 5.99, "pp-high": 19.99}
CACHED_PRICE = 4.99


def _live(code: str, point: str, start: str | None = None, end: str | None = None) -> dict:
    return {
        "territory_code": code, "price_point_id": point,
        "customer_price": LADDER.get(point, CACHED_PRICE), "proceeds": 1.0, "currency_code": "USD",
        "start_date": start, "end_date": end,
    }


class _FakeApple:
    def __init__(self) -> None:
        self.schedule: list[dict] = []
        self.reads = 0
        self.submitted: list[dict[str, str]] = []
        self.base = "USA"
        self.sent_bases: list[str] = []
        self.base_error: ASCAPIError | None = None
        self.read_error: ASCAPIError | None = None
        self.write_error: ASCAPIError | None = None
        self.during_read: Callable[[], Awaitable[None]] | None = None

    def read(self) -> list[dict]:
        self.reads += 1
        if self.read_error:
            raise self.read_error
        return list(self.schedule)

    def replace(self, entries: list[dict]) -> dict:
        # Prices for today only; test_iap_apply_scheduled_changes.py covers the dated ones.
        self.submitted.append(
            {e["territory_code"]: e["price_point_id"] for e in entries if not e.get("start_date")}
        )
        if self.write_error:
            raise self.write_error
        self.schedule = [
            _live(e["territory_code"], e["price_point_id"], e.get("start_date"), e.get("end_date"))
            for e in entries
        ]
        return {}


@pytest.fixture
def apple(monkeypatch) -> _FakeApple:
    fake = _FakeApple()

    async def _client(app, session):
        return _StubClient()

    async def _schedule(self, iap_id, known_amounts=None):
        if fake.during_read:
            await fake.during_read()
        return fake.read()

    async def _base(self, iap_id):
        if fake.base_error:
            raise fake.base_error
        return fake.base

    async def _set(self, iap_id, price_entries, base_territory_alpha3="USA"):
        fake.sent_bases.append(base_territory_alpha3)
        return fake.replace(price_entries)

    async def _tiers(self, alpha2, product_asc_id):
        return [
            {"price_point_id": point, "customer_price": price, "proceeds": 3.5, "currency_code": "USD"}
            for point, price in LADDER.items()
        ]

    monkeypatch.setattr(pricing_routes, "_get_asc_client_for_app", _client)
    monkeypatch.setattr(mcp_pricing, "_get_asc_client_for_app", _client)
    monkeypatch.setattr(ASCPricingService, "get_iap_price_schedule", _schedule)
    monkeypatch.setattr(ASCPricingService, "get_iap_base_territory", _base)
    monkeypatch.setattr(ASCPricingService, "set_iap_price", _set)
    monkeypatch.setattr(PricePointCache, "get_with_price_point_ids", _tiers)
    return fake


class _Rest:
    error = HTTPException

    @staticmethod
    async def apply(ids: tuple[int, int, int], request: dict):
        app_id, iap_id, user_id = ids
        async with async_session_factory() as session:
            return await pricing_routes.apply_iap_prices(
                app_id=app_id, iap_id=iap_id,
                body=PriceApplyRequest.model_validate(request),
                current_user={"user_id": str(user_id)}, session=session,
            )

    @staticmethod
    async def sync(ids: tuple[int, int, int]):
        app_id, iap_id, user_id = ids
        async with async_session_factory() as session:
            result = await pricing_routes.sync_iap_prices(
                app_id=app_id, iap_id=iap_id,
                current_user={"user_id": str(user_id)}, session=session,
            )
            await session.commit()
            return result


class _Mcp:
    error = ToolError

    @staticmethod
    async def apply(ids: tuple[int, int, int], request: dict):
        tool = await mcp.get_tool("pricing_apply_iap_prices")
        return await tool.fn(app_id=ids[0], iap_id=ids[1], request=request)

    @staticmethod
    async def sync(ids: tuple[int, int, int]):
        tool = await mcp.get_tool("pricing_sync_iap_prices")
        return await tool.fn(app_id=ids[0], iap_id=ids[1])


@pytest.fixture(params=[_Rest, _Mcp], ids=["rest", "mcp"])
def surface(request):
    return request.param


async def _seed(monkeypatch, cached: list[str]) -> tuple[int, int, int]:
    """``cached`` territories are stored at 4.99 with the point ``pp-<code>``."""
    ids = await _seed_iap_fixture()
    monkeypatch.setattr(
        mcp_context, "get_access_token",
        lambda: SimpleNamespace(claims={"user_id": str(ids[2])}),
    )
    if cached:
        await _cache_prices(ids[1], cached)
    return ids


async def _rows(iap_id: int) -> dict[str, tuple[str | None, float]]:
    async with async_session_factory() as session:
        result = await session.execute(
            select(Territory.code, IAPPrice.price_point_id, IAPPrice.customer_price)
            .join(IAPPrice, IAPPrice.territory_id == Territory.id)
            .where(IAPPrice.iap_id == iap_id)
        )
        return {code: (point, price) for code, point, price in result}


def _items(point: str, *codes: str) -> dict:
    return {"items": [{"territory_code": c, "price_point_id": point} for c in codes]}


def test_apply_preserves_the_live_point_not_the_cached_one(monkeypatch, apple, surface):
    apple.schedule = [_live("DE", "pp-mid")]

    async def go():
        ids = await _seed(monkeypatch, ["DE"])
        result = await surface.apply(ids, _items("pp-low", "US"))
        async with async_session_factory() as session:
            versions = await list_versions(
                session, app_id=ids[0], product_kind="iap", product_ref_id=ids[1],
            )
        return result, versions[0]

    result, version = run_async(go())
    assert apple.submitted == [{"US": "pp-low", "DE": "pp-mid"}]
    assert result.applied == 1
    assert apple.reads == 1
    recorded = {i["territory_code"]: i for i in version.items}
    assert recorded["DE"]["previous_customer_price"] == 5.99
    assert recorded["US"]["previous_customer_price"] is None


def test_a_territory_apple_dropped_is_not_resubmitted(monkeypatch, apple, surface):
    apple.schedule = [_live("DE", "pp-low")]

    async def go():
        ids = await _seed(monkeypatch, ["DE", "FR"])
        await surface.apply(ids, _items("pp-low", "US"))

    run_async(go())
    assert apple.submitted == [{"US": "pp-low", "DE": "pp-low"}]


def test_sync_deletes_the_row_of_a_territory_apple_dropped(monkeypatch, apple, surface):
    apple.schedule = [_live("DEU", "pp-mid")]

    async def go():
        ids = await _seed(monkeypatch, ["DE", "FR"])
        return await surface.sync(ids), await _rows(ids[1])

    result, rows = run_async(go())
    assert result.prices_synced == 1
    assert rows == {"DE": ("pp-mid", 5.99)}


def test_applied_points_are_stored_and_kept_by_the_next_apply(monkeypatch, apple, surface):
    apple.schedule = [_live("US", "pp-low"), _live("DE", "pp-low")]

    async def go():
        ids = await _seed(monkeypatch, ["US", "DE"])
        await surface.apply(ids, _items("pp-mid", "US"))
        after_first = await _rows(ids[1])
        await surface.apply(ids, _items("pp-mid", "DE"))
        return after_first

    assert run_async(go()) == {"US": ("pp-mid", 5.99), "DE": ("pp-low", 4.99)}
    assert apple.submitted[1] == {"US": "pp-mid", "DE": "pp-mid"}


def test_a_failed_schedule_read_aborts_before_any_write(monkeypatch, apple, surface):
    apple.read_error = ASCAPIError(429, {"errors": [{"detail": "Rate limit exceeded"}]})

    async def go():
        ids = await _seed(monkeypatch, ["DE"])
        with pytest.raises(surface.error):
            await surface.apply(ids, _items("pp-low", "US"))
        with pytest.raises(surface.error):
            await surface.sync(ids)
        return await _rows(ids[1])

    assert run_async(go()) == {"DE": ("pp-de", 4.99)}
    assert apple.submitted == []


def test_a_refused_apply_stores_the_live_prices_only(monkeypatch, apple, surface):
    apple.schedule = [_live("US", "pp-low")]
    apple.write_error = ASCAPIError(409, {"errors": [{"detail": "rejected"}]})

    async def go():
        ids = await _seed(monkeypatch, ["US"])
        return await surface.apply(ids, _items("pp-mid", "US")), await _rows(ids[1])

    result, rows = run_async(go())
    assert (result.applied, result.failed) == (0, 1)
    assert rows == {"US": ("pp-low", 4.99)}


def test_the_safety_band_compares_against_the_live_price(monkeypatch, apple, surface):
    apple.schedule = [_live("US", "pp-high")]

    async def go():
        ids = await _seed(monkeypatch, ["US"])
        return await surface.apply(ids, _items("pp-mid", "US"))

    result = run_async(go())
    assert [s.current_price for s in result.skipped_items] == [19.99]
    assert apple.submitted == []


def test_an_apply_with_nothing_accepted_writes_nothing_but_is_a_version(monkeypatch, apple, surface):
    apple.schedule = [_live("US", "pp-low"), _live("DE", "pp-low")]

    async def go():
        ids = await _seed(monkeypatch, ["US", "DE"])
        result = await surface.apply(ids, {"items": [
            {"territory_code": "US", "price_point_id": "pp-high"},
            {"territory_code": "DE", "price_point_id": "pp-unknown"},
        ]})
        async with async_session_factory() as session:
            versions = await list_versions(
                session, app_id=ids[0], product_kind="iap", product_ref_id=ids[1],
            )
        return result, versions

    result, [version] = run_async(go())
    assert (result.applied, result.skipped, result.failed) == (0, 1, 1)
    assert apple.submitted == []
    assert version.base_territory_code is None


@pytest.mark.parametrize("requested, sent", [
    (None, "FRA"),
    ("DE", "DEU"),
    ("GB", "FRA"),
], ids=["kept", "changed-on-request", "requested-without-a-price"])
def test_the_base_territory_at_apple_is_kept(monkeypatch, apple, surface, requested, sent):
    apple.base = "FRA"
    apple.schedule = [_live("FR", "pp-low"), _live("DE", "pp-low")]

    async def go():
        ids = await _seed(monkeypatch, ["FR", "DE"])
        request = _items("pp-mid", "US") | ({"base_territory_code": requested} if requested else {})
        await surface.apply(ids, request)

    run_async(go())
    assert apple.sent_bases == [sent]


def test_a_first_apply_takes_the_us_as_base_wherever_it_is_listed(monkeypatch, apple, surface):
    apple.base_error = ASCAPIError(404, {"errors": [{"detail": "no schedule"}]})

    async def go():
        await surface.apply(await _seed(monkeypatch, []), _items("pp-mid", "DE", "US"))

    run_async(go())
    assert apple.sent_bases == ["USA"]


def test_an_unreadable_base_territory_stops_the_write(monkeypatch, apple, surface):
    apple.schedule = [_live("DE", "pp-low")]
    apple.base_error = ASCAPIError(500, {"errors": [{"detail": "server error"}]})

    async def go():
        return await surface.apply(await _seed(monkeypatch, ["DE"]), _items("pp-mid", "DE"))

    result = run_async(go())
    assert (result.applied, result.failed) == (0, 1)
    assert apple.submitted == []


def test_a_territory_named_twice_is_refused():
    with pytest.raises(ValidationError, match="US"):
        PriceApplyRequest.model_validate(_items("pp-low", "US", "DE", "US"))


async def test_the_base_territory_is_read_from_the_schedule():
    client = _RecordingClient()
    client.http.responses = {
        "/inAppPurchasePriceSchedules/S1/baseTerritory": (200, {"data": {"type": "territories", "id": "GBR"}}),
        "/iapPriceSchedule": (200, {"data": {"type": "inAppPurchasePriceSchedules", "id": "S1"}}),
    }

    assert await ASCPricingService(client).get_iap_base_territory("IAP_1") == "GBR"  # type: ignore[arg-type]


def test_the_empty_cache_guard_reads_once_and_stores_nothing(monkeypatch, apple, surface):
    apple.schedule = [_live("DE", "pp-low", start="2999-01-01")]

    async def go():
        ids = await _seed(monkeypatch, [])
        with pytest.raises(surface.error, match="Sync IAP prices"):
            await surface.apply(ids, _items("pp-low", "US"))
        return await _rows(ids[1])

    assert run_async(go()) == {}
    assert apple.reads == 1
    assert apple.submitted == []


def test_a_scheduled_price_is_never_submitted_as_the_current_one(monkeypatch, apple, surface):
    apple.schedule = [
        _live("DE", "pp-low", end="2999-01-01"),
        _live("DE", "pp-high", start="2999-01-01"),
        _live("FR", "pp-high", start="2999-01-01"),
    ]

    async def go():
        ids = await _seed(monkeypatch, ["DE"])
        await surface.apply(ids, _items("pp-low", "US"))

    run_async(go())
    assert apple.submitted == [{"US": "pp-low", "DE": "pp-low"}]


def test_two_prices_in_effect_for_one_territory_are_refused(monkeypatch, apple, surface):
    apple.schedule = [_live("DE", "pp-low"), _live("DE", "pp-mid")]

    async def go():
        ids = await _seed(monkeypatch, ["DE"])
        with pytest.raises(surface.error):
            await surface.apply(ids, _items("pp-low", "US"))
        return await _rows(ids[1])

    assert run_async(go()) == {"DE": ("pp-de", 4.99)}
    assert apple.submitted == []


def test_a_later_start_wins_whatever_the_order_of_the_entries():
    entries = [_live("DE", "pp-low"), _live("DE", "pp-mid"), _live("DE", "pp-high", start="2026-01-01")]

    for schedule in (entries, entries[::-1]):
        assert _prices_in_effect(schedule, date(2026, 6, 1)) == {"DE": entries[2]}


def test_an_unknown_territory_blocks_the_apply_but_not_the_sync(monkeypatch, apple, surface):
    apple.schedule = [_live("DE", "pp-mid"), _live("QQQ", "pp-low")]

    async def go():
        ids = await _seed(monkeypatch, ["DE"])
        with pytest.raises(surface.error, match="QQQ"):
            await surface.apply(ids, _items("pp-low", "US"))
        return await surface.sync(ids), await _rows(ids[1])

    result, rows = run_async(go())
    assert apple.submitted == []
    assert result.prices_synced == 1
    assert rows == {"DE": ("pp-mid", 5.99)}


def test_stored_prices_apple_no_longer_reports_need_a_sync_first(monkeypatch, apple, surface):
    async def go():
        ids = await _seed(monkeypatch, ["DE"])
        with pytest.raises(surface.error, match="reports no current prices"):
            await surface.apply(ids, _items("pp-low", "US"))
        kept = await _rows(ids[1])
        await surface.sync(ids)
        await surface.apply(ids, _items("pp-low", "US"))
        return kept

    assert run_async(go()) == {"DE": ("pp-de", 4.99)}
    assert apple.submitted == [{"US": "pp-low"}]


def test_rows_changed_during_the_schedule_read_are_still_mirrored(monkeypatch, apple, surface):
    apple.schedule = [_live("DE", "pp-de"), _live("FR", "pp-fr")]

    async def go():
        ids = await _seed(monkeypatch, ["DE", "FR"])

        def rows_of(code: str):
            territory_id = select(Territory.id).where(Territory.code == code).scalar_subquery()
            return IAPPrice.iap_id == ids[1], IAPPrice.territory_id == territory_id

        async def other_session():
            async with async_session_factory() as session:
                await session.execute(delete(IAPPrice).where(*rows_of("DE")))
                await session.execute(
                    update(IAPPrice).where(*rows_of("FR")).values(price_point_id="pp-old", customer_price=1)
                )
                await session.commit()

        apple.during_read = other_session
        await surface.apply(ids, _items("pp-low", "US"))
        return await _rows(ids[1])

    assert run_async(go()) == {"US": ("pp-low", 4.99), "DE": ("pp-de", 4.99), "FR": ("pp-fr", 4.99)}


@pytest.mark.parametrize("fragment, body", [
    ("/iapPriceSchedule", {"data": {"relationships": {}}}),
    (_MANUAL_PRICES_URL, {"links": {}}),
    (_MANUAL_PRICES_URL, {"data": [{"type": "inAppPurchasePrices", "id": "not-base64-json"}]}),
    ("/iapPriceSchedule", {"data": None}),
    (_MANUAL_PRICES_URL, {"data": None}),
    (_MANUAL_PRICES_URL, {"data": [{"type": "inAppPurchasePrices"}]}),
], ids=[
    "no-prices-link", "page-without-data", "undecodable-price",
    "null-schedule", "null-page", "price-without-id",
])
async def test_an_incomplete_schedule_raises_instead_of_shrinking(fragment, body):
    client = _ScheduleClient((200, {"data": []}))
    client.http.responses[fragment] = (200, body)

    with pytest.raises(ASCAPIError) as err:
        await ASCPricingService(client).get_iap_price_schedule("IAP_1")  # type: ignore[arg-type]
    assert err.value.status_code == 502


ALPHA3 = {"US": "USA", "DE": "DEU", "FR": "FRA"}
TIERS = {"10": "4.99", "20": "5.99"}


class _AppleHTTP(_RecordingClient):
    """Answers the schedule and price-point URLs for ``tiers`` (alpha-3 -> tier)."""

    def set_schedule(self, asc_iap_id: str, tiers: dict[str, str]) -> None:
        self.http.calls.clear()
        self.http.responses = {
            "/iapPriceSchedule": (200, {"data": {"relationships": {
                "manualPrices": {"links": {"related": _MANUAL_PRICES_URL}},
            }}}),
            _MANUAL_PRICES_URL: (200, {"data": [
                {"type": "inAppPurchasePrices", "id": compute_price_point_id(asc_iap_id, code, tier)}
                for code, tier in tiers.items()
            ]}),
        } | {
            f"filter[territory]={code}": (200, {"data": [
                {"id": compute_price_point_id(asc_iap_id, code, tier),
                 "attributes": {"customerPrice": price, "proceeds": "3.5"}}
                for tier, price in TIERS.items()
            ]})
            for code in tiers
        }

    def looked_up(self) -> list[str]:
        return [
            code for _, url, _ in self.http.calls if "/pricePoints" in url
            for code in ALPHA3.values() if f"filter[territory]={code}" in url
        ]


async def _refresh_after_sync(changed: dict[str, str], stored_zero: str | None = None):
    """Sync three territories at tier 10, apply ``changed`` at Apple, refresh."""
    _, iap_id, _ = await _seed_iap_fixture()
    client = _AppleHTTP()
    tiers = dict.fromkeys(ALPHA3.values(), "10")
    async with async_session_factory() as session:
        iap = await session.get(InAppPurchase, iap_id)
        for _ in range(2):
            client.set_schedule(iap.asc_iap_id, tiers)
            await sync_iap_prices(session, client, iap)  # type: ignore[arg-type]
            assert client.looked_up() == list(tiers), "an explicit sync trusts no stored amount"
        if stored_zero:
            territory_id = select(Territory.id).where(Territory.code == stored_zero).scalar_subquery()
            await session.execute(
                update(IAPPrice).where(IAPPrice.territory_id == territory_id).values(customer_price=0)
            )
        await session.commit()
    client.set_schedule(iap.asc_iap_id, tiers | changed)
    async with async_session_factory() as session:
        await refresh_iap_prices_for_apply(session, client, iap)  # type: ignore[arg-type]
    prices = {code: price for code, (_, price) in (await _rows(iap_id)).items()}
    return client.looked_up(), prices


@pytest.mark.parametrize("changed, stored_zero, looked_up, prices", [
    ({}, None, [], {"US": 4.99, "DE": 4.99, "FR": 4.99}),
    ({"DEU": "20"}, None, ["DEU"], {"US": 4.99, "DE": 5.99, "FR": 4.99}),
    ({}, "FR", ["FRA"], {"US": 4.99, "DE": 4.99, "FR": 4.99}),
], ids=["unchanged", "one-changed", "stored-zero"])
def test_the_apply_read_looks_up_only_unknown_amounts(changed, stored_zero, looked_up, prices):
    assert run_async(_refresh_after_sync(changed, stored_zero)) == (looked_up, prices)
