"""Bug 045: IAP v2 and availability calls get the ASC client's retry, token refresh and error mapping."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import HTTPException, UploadFile
from fastmcp.exceptions import ToolError

from app.api.v1 import availability as availability_routes
from app.api.v1 import pricing as pricing_routes
from app.mcp.server import mcp
from app.mcp.tools import availability as availability_tools
from app.models.app import App
from app.services.asc import client as client_module
from app.services.asc.availability import ASCAvailabilityService, _encode_territory_availability_id
from app.services.asc.client import ASCClient
from app.services.asc.errors import (
    ASC_ANSWER_UNREADABLE_DETAIL,
    ASC_KEY_REJECTED_DETAIL,
    ASC_UNREACHABLE_DETAIL,
    ASCAPIError,
    ASCNetworkError,
)
from app.services.asc.pricing import ASCPricingService

Answer = httpx.Response | Exception
ALPHA3 = {"US": "USA", "DE": "DEU", "FR": "FRA", "JP": "JPN"}


def _error(status: int, detail: str = "nope") -> httpx.Response:
    return httpx.Response(status, json={"errors": [{"detail": detail}]})


class _Apple:
    """Fake transport under a real ``ASCClient``; records every request and minted token."""

    def __init__(self, monkeypatch, handler: Callable[[httpx.Request], Answer]):
        self.requests: list[httpx.Request] = []
        self.tokens = 0

        def answer(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            result = handler(request)
            if isinstance(result, Exception):
                raise result
            return result

        async def no_wait(*_args):
            return None

        real_async_client = httpx.AsyncClient
        monkeypatch.setattr(client_module.httpx, "AsyncClient", lambda **kwargs: real_async_client(
            transport=httpx.MockTransport(answer), **kwargs,
        ))
        monkeypatch.setattr(client_module.asyncio, "sleep", no_wait)
        self.client = ASCClient("issuer", "key", "unused")

        def mint() -> str:
            self.tokens += 1
            self.client._token_issued_at = time.time()
            return f"token-{self.tokens}"

        monkeypatch.setattr(self.client, "_generate_token", mint)

    @classmethod
    def replaying(cls, monkeypatch, *answers: Answer) -> _Apple:
        remaining = list(answers)
        return cls(monkeypatch, lambda _request: remaining.pop(0))


IAP = {"data": {"id": "IAP_1", "attributes": {"name": "Coins"}}}

IAP_READS = {
    "detail": lambda svc: svc.get_iap_detail("IAP_1"),
    "screenshot": lambda svc: svc.get_iap_review_screenshot("IAP_1"),
}


@pytest.mark.parametrize("read", IAP_READS.values(), ids=IAP_READS.keys())
async def test_a_rate_limited_iap_read_is_retried(monkeypatch, read):
    apple = _Apple.replaying(monkeypatch, _error(429), httpx.Response(200, json=IAP))

    await read(ASCPricingService(apple.client))

    assert [r.url.path for r in apple.requests] == ["/v2/inAppPurchases/IAP_1"] * 2


async def test_a_401_refreshes_the_token_once(monkeypatch):
    apple = _Apple.replaying(monkeypatch, _error(401), httpx.Response(200, json=IAP))

    assert await ASCPricingService(apple.client).get_iap_detail("IAP_1") == IAP["data"]
    assert [r.headers["Authorization"] for r in apple.requests] == ["Bearer token-1", "Bearer token-2"]


@pytest.mark.parametrize("call", [
    lambda client: ASCPricingService(client).get_iap_price_schedule("IAP_1"),
    lambda client: ASCPricingService(client).update_iap("IAP_1", name="Coins"),
    lambda client: ASCAvailabilityService(client).get_app_availability("APP_1"),
], ids=["schedule", "update", "availability"])
async def test_a_transport_error_is_an_asc_network_error(monkeypatch, call):
    apple = _Apple(monkeypatch, lambda _request: httpx.ConnectError("down"))

    with pytest.raises(ASCNetworkError):
        await call(apple.client)


@pytest.mark.parametrize("failure", [_error(503), httpx.ReadTimeout("slow")], ids=["5xx", "timeout"])
async def test_creating_an_iap_is_never_sent_twice(monkeypatch, failure):
    apple = _Apple(monkeypatch, lambda _request: failure)

    with pytest.raises(ASCAPIError):
        await ASCPricingService(apple.client).create_iap("APP_1", "com.x.coins", "Coins", "CONSUMABLE")
    assert len(apple.requests) == 1


async def test_a_failed_screenshot_read_is_not_reported_as_no_screenshot(monkeypatch):
    apple = _Apple.replaying(monkeypatch, _error(403))

    with pytest.raises(ASCAPIError):
        await ASCPricingService(apple.client).get_iap_review_screenshot("IAP_1")


@pytest.mark.parametrize("product", ["iap", "subscription"])
async def test_a_screenshot_upload_whose_first_read_is_refused_uploads_nothing(monkeypatch, product):
    apple = _Apple.replaying(monkeypatch, _error(401), _error(401))

    async def resolve(*_args):
        return SimpleNamespace(id=1, asc_iap_id="IAP_1", asc_subscription_id="SUB_1")

    async def get_client(*_args):
        return apple.client

    monkeypatch.setattr(pricing_routes, "_get_verified_app", resolve)
    monkeypatch.setattr(pricing_routes, f"_get_verified_{product}", resolve)
    monkeypatch.setattr(pricing_routes, "_get_asc_client_for_app", get_client)

    with pytest.raises(HTTPException) as err:
        await getattr(pricing_routes, f"upload_{product}_review_screenshot")(
            app_id=1, **{f"{product}_id": 1}, file=UploadFile(BytesIO(b"png"), filename="a.png"),
            current_user={"user_id": "1"}, session=None,
        )
    assert (err.value.status_code, err.value.detail) == (502, ASC_KEY_REJECTED_DETAIL)
    assert [r.method for r in apple.requests] == ["GET", "GET"]


async def test_a_schedule_that_is_not_json_is_the_fixed_502(monkeypatch):
    apple = _Apple.replaying(monkeypatch, httpx.Response(200, text="<html>edge</html>"))

    with pytest.raises(ASCAPIError) as err:
        await ASCPricingService(apple.client).get_iap_price_schedule("IAP_1")
    assert (err.value.status_code, err.value.message) == (502, ASC_ANSWER_UNREADABLE_DETAIL)


class _Store:
    """An app on sale in ``ALPHA3`` and AE; ``failures`` maps alpha-2 to the PATCH answer."""

    def __init__(self, failures: dict[str, Answer]):
        listed = ALPHA3 | {"AE": "ARE"}
        self.ids = {_encode_territory_availability_id("APP_1", a3): a2 for a2, a3 in listed.items()}
        self.on_sale = dict.fromkeys(listed, True)
        self.sent: list[tuple[str, bool]] = []
        self.failures = failures
        self.applied_anyway: set[str] = set()
        self.unreachable_after_patch = False
        self.patched = False

    def __call__(self, request: httpx.Request) -> Answer:
        if request.method == "PATCH":
            self.patched = True
            code = self.ids[request.url.path.rsplit("/", 1)[1]]
            target = json.loads(request.content)["data"]["attributes"]["available"]
            self.sent.append((code, target))
            if code not in self.failures or code in self.applied_anyway:
                self.on_sale[code] = target
            if code in self.failures:
                return self.failures[code]
            return httpx.Response(200, json={"data": {}})
        if self.patched and self.unreachable_after_patch:
            return httpx.ConnectError("down")
        if request.url.path.endswith("/appAvailabilityV2"):
            return httpx.Response(200, json={"data": {"id": "AV_1", "attributes": {}}})
        assert request.url.path == "/v2/appAvailabilities/AV_1/territoryAvailabilities"
        assert request.url.params["limit"] == "200"
        return httpx.Response(200, json={"data": [
            {"type": "territoryAvailabilities", "id": ta_id, "attributes": {"available": self.on_sale[code]}}
            for ta_id, code in self.ids.items()
        ]})


PARTIAL = {
    "DE": _error(409, "Territory is locked"),
    "FR": _error(403, "Forbidden"),
    "JP": httpx.Response(200, text="<html>edge</html>"),
}


@pytest.fixture(params=["rest", "mcp"])
def disable(request, monkeypatch):
    """Turn ``codes`` off through the REST route or the MCP tool."""
    app = App(id=1, credential_id=1, asc_app_id="APP_1", bundle_id="b", name="n", platform="ios")

    async def resolve(*_args):
        return app

    async def names(_session):
        return {code: code for code in ALPHA3}

    @asynccontextmanager
    async def scope():
        yield None

    async def run(client: ASCClient, codes: list[str]) -> dict:
        async def get_client(*_args):
            return client

        body = {"disabled_territories": codes}
        if request.param == "mcp":
            monkeypatch.setattr(availability_tools, "session_scope", scope)
            monkeypatch.setattr(availability_tools, "resolve_app", resolve)
            monkeypatch.setattr(availability_tools, "resolve_asc_client", get_client)
            monkeypatch.setattr(availability_tools, "_territory_name_map", names)
            tool = await mcp.get_tool("availability_update")
            return (await tool.run({"app_id": 1, "body": body})).structured_content
        monkeypatch.setattr(availability_routes, "_get_verified_app", resolve)
        monkeypatch.setattr(availability_routes, "_get_asc_client_for_app", get_client)
        monkeypatch.setattr(availability_routes, "_territory_name_map", names)
        response = await availability_routes.update_availability(
            app_id=1,
            body=availability_routes.AppAvailabilityUpdateRequest(**body),
            current_user={"user_id": "1"},
            session=None,
        )
        return response.model_dump()

    return run


@pytest.mark.parametrize("read_back_fails", [False, True])
async def test_a_partial_availability_update_reports_every_failed_territory(
    monkeypatch, disable, read_back_fails,
):
    store = _Store(PARTIAL)
    store.unreachable_after_patch = read_back_fails
    apple = _Apple(monkeypatch, store)

    result = await disable(apple.client, list(ALPHA3))

    reasons = {f["territory_code"]: f["reason"] for f in result["failed_territories"]}
    assert reasons.keys() == {"DE", "FR", "JP"}
    assert reasons["DE"] == "Territory is locked"
    assert reasons["FR"] == ASC_KEY_REJECTED_DETAIL
    assert "Expecting value" not in reasons["JP"]
    assert {t["territory_code"]: t["available"] for t in result["territories"]} == {
        "US": False, "DE": True, "FR": True, "JP": True,
    }


@pytest.mark.parametrize("codes", [["DE", "JP"], ["JP"]], ids=["partial", "all"])
async def test_an_unreadable_answer_to_an_applied_change_is_not_a_failure(monkeypatch, disable, codes):
    store = _Store(PARTIAL)
    store.applied_anyway = {"JP"}
    apple = _Apple(monkeypatch, store)

    result = await disable(apple.client, codes)

    assert [f["territory_code"] for f in result["failed_territories"]] == [c for c in codes if c != "JP"]
    assert {t["territory_code"]: t["available"] for t in result["territories"]}["JP"] is False


async def test_an_all_failed_availability_update_raises_the_most_common_reason(monkeypatch, disable):
    failures = {"US": _error(409, "Only US"), **dict.fromkeys(["DE", "FR", "JP"], _error(409, "Locked"))}
    apple = _Apple(monkeypatch, _Store(failures))

    with pytest.raises((HTTPException, ToolError), match="Locked"):
        await disable(apple.client, list(ALPHA3))


@pytest.mark.parametrize("failure, reason", [
    (httpx.ConnectError("down"), ASC_UNREACHABLE_DETAIL),
    (httpx.Response(503, text="<html>edge</html>"), "ASC API error 503"),
], ids=["network", "5xx"])
async def test_an_outage_stops_the_update_instead_of_retrying_every_territory(monkeypatch, failure, reason):
    monkeypatch.setattr("app.services.asc.availability._PATCH_CONCURRENCY", 1)
    apple = _Apple(monkeypatch, _Store({"DE": failure}))

    update = await ASCAvailabilityService(apple.client).set_app_availability("APP_1", ["AE"])

    assert update.failures == dict.fromkeys(["DE", "FR", "JP"], reason)
    patched = {r.url.path for r in apple.requests if r.method == "PATCH"}
    assert len(patched) == 2


async def test_a_save_that_leaves_only_an_unlisted_country_on_is_refused(monkeypatch, disable):
    store = _Store({})
    apple = _Apple(monkeypatch, store)

    with pytest.raises((HTTPException, ToolError), match="off sale everywhere"):
        await disable(apple.client, list(store.on_sale))
    assert store.sent == []


@pytest.mark.parametrize("answer, message", [
    (_error(409, "Locked"), "Nothing was turned off.*Locked"),
    (PARTIAL["JP"], "Nothing was turned off"),
    (httpx.ConnectError("down"), ASC_UNREACHABLE_DETAIL),
], ids=["refused", "unreadable", "outage"])
async def test_nothing_is_turned_off_when_no_country_can_be_turned_on(monkeypatch, disable, answer, message):
    store = _Store({"JP": answer})
    store.on_sale["JP"] = False
    apple = _Apple(monkeypatch, store)

    with pytest.raises((HTTPException, ToolError), match=message):
        await disable(apple.client, [code for code in store.on_sale if code != "JP"])
    assert set(store.sent) == {("JP", True)}


async def test_countries_are_turned_on_before_the_others_are_turned_off(monkeypatch, disable):
    store = _Store({"JP": PARTIAL["JP"]})
    store.on_sale["JP"] = False
    store.applied_anyway = {"JP"}
    apple = _Apple(monkeypatch, store)

    result = await disable(apple.client, [code for code in store.on_sale if code != "JP"])

    assert result["failed_territories"] == []
    assert store.sent[0] == ("JP", True)
    assert store.on_sale == {"US": False, "DE": False, "FR": False, "JP": True, "AE": False}


async def test_a_missing_setting_for_new_countries_is_not_reported_as_on(monkeypatch):
    apple = _Apple(monkeypatch, _Store({}))

    raw = await ASCAvailabilityService(apple.client).get_app_availability("APP_1")

    assert availability_routes._build_response(raw, {}).available_in_new_territories is None
    _, for_new_products = await pricing_routes._resolve_app_target_territories(apple.client, "APP_1")
    assert for_new_products is True


def test_a_country_apple_does_not_list_is_marked():
    listed = {"territory_code": "US", "available": False, "preorder_enabled": False}
    response = availability_routes._build_response(
        {"available_in_new_territories": True, "territories": [listed]}, {"US": "United States", "ZZ": "Nowhere"},
    )
    assert {t.territory_code: t.listed for t in response.territories} == {"US": True, "ZZ": False}


def test_only_the_client_module_touches_the_raw_http_client():
    services = Path(client_module.__file__).parent
    offenders = [
        path.name for path in services.rglob("*.py")
        if path.name != "client.py" and re.search(r"\._(get_client|throttle)\(", path.read_text())
    ]
    assert offenders == []
