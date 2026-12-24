"""Bug 049: a subscription apply is refused when Apple holds a price we never synced."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastmcp.exceptions import ToolError

from app.api.v1 import pricing as pricing_routes
from app.db.session import async_session_factory
from app.mcp import context as mcp_context
from app.mcp.server import mcp
from app.mcp.tools import pricing as mcp_pricing
from app.schemas.pricing import PriceApplyRequest
from app.services.asc.errors import ASC_KEY_REJECTED_DETAIL, ASCAPIError
from app.services.asc.price_point_cache import PricePointCache
from app.services.asc.pricing import next_price_change_date
from tests._async_harness import run_async
from tests.test_price_versions import _cache_sub_price, _seed_subscription
from tests.test_pricing_fixes import _seed_iap_fixture

SUB_ASC_ID = "sub-1"
PRICES_URL = f"/subscriptions/{SUB_ASC_ID}/prices"
LADDER = {"pp-near": 4.99, "pp-far": 99.99}
LIVE_PRICE = 3.99


def _price_page(territories: list[str | None], starts: dict[str, str] = {}) -> dict:
    return {
        "data": [
            {
                "id": f"price-{code}", "type": "subscriptionPrices",
                "attributes": {"startDate": starts.get(code)},
                "relationships": {
                    "territory": {"data": {"type": "territories", "id": code} if code else None},
                    "subscriptionPricePoint": {
                        "data": {"type": "subscriptionPricePoints", "id": "pp-live"},
                    },
                },
            }
            for code in territories
        ],
        "included": [{
            "id": "pp-live", "type": "subscriptionPricePoints",
            "attributes": {"customerPrice": str(LIVE_PRICE), "proceeds": "2.8"},
        }],
        "links": {},
    }


class _FakeApple:
    def __init__(self) -> None:
        self.priced: list[str | None] = []
        self.starts: dict[str, str] = {}
        self.price_reads = 0
        self.read_error: ASCAPIError | None = None
        self.writes: list[tuple[str, dict | None]] = []

    async def __aenter__(self) -> _FakeApple:
        return self

    async def __aexit__(self, *exc) -> bool:
        return False

    async def _get(self, path: str, params: dict | None = None) -> dict:
        if path != PRICES_URL:
            # An offer where Apple has no price: apply deletes it as an orphan.
            return {"data": [{
                "id": "offer-fr",
                "attributes": {"offerMode": "FREE_TRIAL", "duration": "ONE_WEEK", "numberOfPeriods": 1},
                "relationships": {"territory": {"data": {"id": "FRA"}}},
            }]}
        # The free trial reads prices again after the writes; only the check before them counts.
        if not self.writes:
            self.price_reads += 1
        if self.read_error:
            raise self.read_error
        return _price_page(self.priced, self.starts)

    async def _post(self, path: str, json: dict | None = None) -> dict:
        self.writes.append((path, json))
        return {}

    async def _delete(self, path: str, json: dict | None = None) -> None:
        self.writes.append((path, json))

    def submitted_prices(self) -> list[tuple[str, bool]]:
        """(price point, is dated) of every price sent."""
        return [
            (
                body["data"]["relationships"]["subscriptionPricePoint"]["data"]["id"],
                "startDate" in body["data"]["attributes"],
            )
            for path, body in self.writes if path == "/subscriptionPrices"
        ]


@pytest.fixture
def apple(monkeypatch) -> _FakeApple:
    fake = _FakeApple()

    async def _client(app, session):
        return fake

    async def _tiers(self, alpha2, product_asc_id):
        return [
            {"price_point_id": point, "customer_price": price, "proceeds": 1.0, "currency_code": "USD"}
            for point, price in LADDER.items()
        ]

    monkeypatch.setattr(pricing_routes, "_get_asc_client_for_app", _client)
    monkeypatch.setattr(mcp_pricing, "_get_asc_client_for_app", _client)
    monkeypatch.setattr(PricePointCache, "get_with_price_point_ids", _tiers)
    return fake


class _Rest:
    error = HTTPException

    @staticmethod
    async def apply(ids: tuple[int, int, int], request: dict):
        async with async_session_factory() as session:
            return await pricing_routes.apply_subscription_prices(
                app_id=ids[0], subscription_id=ids[1],
                body=PriceApplyRequest.model_validate(request),
                current_user={"user_id": str(ids[2])}, session=session,
            )

    @staticmethod
    async def sync(ids: tuple[int, int, int]):
        async with async_session_factory() as session:
            await pricing_routes.sync_subscription_prices(
                app_id=ids[0], subscription_id=ids[1],
                current_user={"user_id": str(ids[2])}, session=session,
            )
            await session.commit()


class _Mcp:
    error = ToolError

    @staticmethod
    async def apply(ids: tuple[int, int, int], request: dict):
        tool = await mcp.get_tool("pricing_apply_subscription_prices")
        return await tool.fn(app_id=ids[0], subscription_id=ids[1], request=request)

    @staticmethod
    async def sync(ids: tuple[int, int, int]):
        tool = await mcp.get_tool("pricing_sync_subscription_prices")
        await tool.fn(app_id=ids[0], subscription_id=ids[1])


@pytest.fixture(params=[_Rest, _Mcp], ids=["rest", "mcp"])
def surface(request):
    return request.param


async def _seed(monkeypatch, cached: list[str]) -> tuple[int, int, int]:
    app_id, _, user_id = await _seed_iap_fixture()
    monkeypatch.setattr(
        mcp_context, "get_access_token",
        lambda: SimpleNamespace(claims={"user_id": str(user_id)}),
    )
    sub_id = await _seed_subscription(app_id)
    for code in cached:
        await _cache_sub_price(sub_id, code, LIVE_PRICE, f"pp-{code}")
    return app_id, sub_id, user_id


def _request(point: str, *codes: str, force: bool = False) -> dict:
    return {
        "items": [{"territory_code": c, "price_point_id": point, "force": force} for c in codes],
        "intro_offer": {"duration": "ONE_WEEK"},
    }


def _text(error: Exception) -> str:
    return getattr(error, "detail", None) or str(error)


def _refusal(monkeypatch, surface, cached: list[str], request: dict) -> Exception:
    async def go():
        await surface.apply(await _seed(monkeypatch, cached), request)

    with pytest.raises(surface.error) as caught:
        run_async(go())
    return caught.value


@pytest.mark.parametrize("force", [False, True])
@pytest.mark.parametrize("cached", [[], ["US"]], ids=["empty-cache", "one-missing"])
def test_a_price_we_never_synced_refuses_the_whole_apply(
    monkeypatch, apple, surface, cached, force,
):
    apple.priced = ["USA", "DEU"]
    error = _refusal(monkeypatch, surface, cached, _request("pp-far", "US", "DE", force=force))
    assert apple.writes == []
    assert apple.price_reads == 1
    text = _text(error)
    assert "DE" in text and "Sync" in text
    assert ("US" in text) == (cached == [])
    if surface is _Rest:
        assert error.status_code == 409


def test_a_sync_then_the_same_apply_goes_through_the_band(monkeypatch, apple, surface):
    apple.priced = ["USA", "DEU"]

    async def go():
        ids = await _seed(monkeypatch, [])
        with pytest.raises(surface.error):
            await surface.apply(ids, _request("pp-near", "US", "DE"))
        await surface.sync(ids)
        return (
            await surface.apply(ids, _request("pp-near", "US", "DE")),
            await surface.apply(ids, _request("pp-far", "US")),
        )

    near, far = run_async(go())
    assert near.applied == 2
    assert (far.applied, far.skipped) == (0, 1)
    assert apple.submitted_prices() == [("pp-near", True), ("pp-near", True)]


@pytest.mark.parametrize("cached, priced", [([], []), (["US"], ["USA"])], ids=["new", "one-unpriced"])
def test_a_territory_with_no_price_at_apple_applies_undated(
    monkeypatch, apple, surface, cached, priced,
):
    apple.priced = priced

    async def go():
        return await surface.apply(await _seed(monkeypatch, cached), _request("pp-near", "DE"))

    assert run_async(go()).applied == 1
    assert apple.submitted_prices() == [("pp-near", False)]


@pytest.mark.parametrize(("point", "force", "applied"), [
    ("pp-far", False, 0), ("pp-far", True, 1), ("pp-near", False, 1),
])
def test_a_price_that_starts_later_is_what_the_band_compares_with(
    monkeypatch, apple, surface, point, force, applied,
):
    apple.priced = ["USA", "DEU"]
    apple.starts = {"DEU": "2999-01-01"}

    async def go():
        return await surface.apply(
            await _seed(monkeypatch, ["US"]), _request(point, "DE", force=force),
        )

    result = run_async(go())
    assert (result.applied, result.skipped) == (applied, 1 - applied)
    assert apple.submitted_prices() == [(point, False)] * applied
    for item in result.skipped_items:
        assert (item.territory_code, item.current_price) == ("DE", LIVE_PRICE)
        assert "2999-01-01" in item.reason
    if applied:
        assert apple.price_reads == 1


def test_a_planned_change_that_will_replace_the_new_price_is_named(monkeypatch, apple, surface):
    tomorrow = next_price_change_date().isoformat()
    page = _price_page(
        ["USA", "DEU", "FRA", "ITA", "ESP"],
        {"DEU": "2999-03-01", "FRA": tomorrow, "ITA": "2999-03-01", "ESP": "2999-03-01"},
    )
    page["data"] += _price_page(["DEU"], {"DEU": "2999-01-01"})["data"]
    [monthly] = [row for row in page["data"] if row["id"] == "price-ESP"]
    monthly["attributes"]["planType"] = "MONTHLY"
    get = apple._get

    async def _get(path, params=None):
        return page if path == PRICES_URL else await get(path, params)

    monkeypatch.setattr(apple, "_get", _get)

    async def go():
        ids = await _seed(monkeypatch, ["US", "DE", "FR"])
        return await surface.apply(ids, _request("pp-near", "US", "DE", "FR", "ES"))

    result = run_async(go())

    assert result.applied == 4
    [notice] = result.notices
    assert notice.startswith("DE: ") and "2999-01-01" in notice


def test_a_first_price_is_told_about_the_one_planned_later(monkeypatch, apple, surface):
    apple.priced = ["USA", "DEU"]
    apple.starts = {"DEU": "2999-01-01"}

    async def go():
        ids = await _seed(monkeypatch, ["US"])
        return [
            await surface.apply(ids, _request(point, "US", "DE")) for point in ("pp-far", "pp-near")
        ]

    skipped, applied = run_async(go())

    assert skipped.notices == []
    [notice] = applied.notices
    assert notice.startswith("DE: ") and "2999-01-01" in notice


def test_one_read_finds_the_plans_when_every_requested_territory_is_synced(monkeypatch, apple, surface):
    apple.priced = ["USA", "DEU"]

    async def go():
        return await surface.apply(await _seed(monkeypatch, ["US"]), _request("pp-near", "US"))

    assert run_async(go()).applied == 1
    assert apple.price_reads == 1


def test_a_failed_read_writes_nothing(monkeypatch, apple, surface):
    apple.read_error = ASCAPIError(401, {"errors": [{"detail": "bad token"}]})
    error = _refusal(monkeypatch, surface, [], _request("pp-near", "US"))
    assert apple.writes == []
    assert ASC_KEY_REJECTED_DETAIL in _text(error)
    if surface is _Rest:
        assert error.status_code == 502


def test_a_failed_sync_reports_the_apple_error(monkeypatch, apple, surface):
    apple.read_error = ASCAPIError(401, {"errors": [{"detail": "bad token"}]})

    async def go():
        await surface.sync(await _seed(monkeypatch, []))

    with pytest.raises(surface.error) as caught:
        run_async(go())
    assert ASC_KEY_REJECTED_DETAIL in _text(caught.value)
    if surface is _Rest:
        assert caught.value.status_code == 502


def test_an_unknown_territory_code_refuses_the_whole_apply(monkeypatch, apple, surface):
    apple.priced = ["USA", "DEU"]
    codes = ["de", "DEU", "D/E"]
    error = _refusal(monkeypatch, surface, ["US"], _request("pp-near", "US", *codes))
    assert apple.writes == []
    assert all(code in _text(error) for code in codes)
    if surface is _Rest:
        assert error.status_code == 400


def test_a_price_without_a_territory_refuses(monkeypatch, apple, surface):
    apple.priced = [None]
    error = _refusal(monkeypatch, surface, [], _request("pp-near", "US"))
    assert apple.writes == []
    assert "without its territory" in _text(error)
