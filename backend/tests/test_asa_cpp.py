"""Unit tests for the ASA Custom Product Page ad service.

Exercises :mod:`app.services.asa.cpp_ads` against a mocked ASA client
(``httpx.MockTransport`` + the ``__test_with_token__`` factory, mirroring
``tests/test_asa_client.py``). No network — these assert the
endpoint paths, ``X-AP-Context`` org scoping, and request bodies sent to
Apple for the assign / unassign / list flows.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastmcp.exceptions import ToolError

from app.db.session import async_session_factory
from app.mcp import context as mcp_context
from app.mcp.tools import asa as asa_tools
from app.models.asa import ASACampaign
from app.services.asa import cpp_ads
from app.services.asa.client import ASA_API_BASE, ASAClient
from app.services.asa.errors import ASAAPIError
from tests._async_harness import run_async
from tests.test_asa_app_ownership import _seed


def _build_client(handler) -> ASAClient:
    transport = httpx.MockTransport(handler)
    http = httpx.AsyncClient(transport=transport, base_url=ASA_API_BASE)
    return ASAClient.__test_with_token__(http=http, access_token="tok-cpp")


PAGE = "45812c9b-c296-43d3-c6a0-c5a02f74bf6e"


class _Apple:
    """The v5 endpoints an assignment needs: product pages per app, creatives, ads."""

    def __init__(self, *, creatives: list[dict] | None = None) -> None:
        self.creatives = creatives or []
        self.writes: list[tuple[str, dict]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path.removeprefix(httpx.URL(ASA_API_BASE).path)
        body = json.loads(req.content or b"{}")
        if path == "/apps/999/product-pages":
            return httpx.Response(200, json={"data": [{"id": PAGE, "name": "Trip", "adamId": 999}]})
        if path == "/creatives/find":
            # A find body is the selector itself; Apple's own example wraps nothing.
            assert body["conditions"] == [{"field": "adamId", "operator": "EQUALS", "values": ["999"]}]
            assert body["pagination"]["offset"] == 0
            return httpx.Response(200, json={"data": self.creatives})
        self.writes.append((path, body))
        return httpx.Response(200, json={"data": {"id": 7001 if path == "/creatives" else 9001} | body})


def _assign(apple: _Apple, cpp_id: str = PAGE) -> dict:
    async def go() -> dict:
        client = _build_client(apple)
        try:
            return await cpp_ads.assign_cpp(
                client, org_id=42, campaign_id=111, adgroup_id=222, adam_id="999", cpp_id=cpp_id, name="cpp-ad",
            )
        finally:
            await client.aclose()

    return asyncio.run(go())


def test_assigning_a_page_creates_its_creative_and_an_ad_that_uses_it():
    apple = _Apple()

    assert _assign(apple)["id"] == 9001
    assert apple.writes == [
        ("/creatives", {"adamId": 999, "productPageId": PAGE, "name": "Trip", "type": "CUSTOM_PRODUCT_PAGE"}),
        ("/campaigns/111/adgroups/222/ads", {"creativeId": 7001, "name": "cpp-ad", "status": "ENABLED"}),
    ]


def test_a_page_that_has_a_creative_gets_no_second_one():
    apple = _Apple(creatives=[{"id": 1, "productPageId": "other"}, {"id": 5, "productPageId": PAGE}])

    _assign(apple)

    assert [(path, body["creativeId"]) for path, body in apple.writes] == [("/campaigns/111/adgroups/222/ads", 5)]


@pytest.mark.parametrize(("adam_id", "cpp_id", "name", "message"), [
    ("999", "foreign", "n", "not a custom product page of this campaign's app"),
    ("", PAGE, "n", "app of this campaign is unknown"),
    ("999", PAGE, "n" * 256, "at most 255 characters"),
], ids=["page of another app", "campaign without app", "name too long"])
def test_an_impossible_assignment_is_refused_before_any_write(monkeypatch, adam_id, cpp_id, name, message):
    apple = _Apple()

    async def go() -> None:
        owner, _ = await _seed()
        monkeypatch.setattr(mcp_context, "get_access_token", lambda: SimpleNamespace(
            claims={"user_id": str(owner["user_id"])},
        ))
        monkeypatch.setattr(asa_tools.ASAClient, "from_credential", AsyncMock(return_value=_build_client(apple)))
        async with async_session_factory() as session:
            campaign = await session.get_one(ASACampaign, owner["campaign_id"])
            campaign.app_adam_id = adam_id
            await session.commit()
        await asa_tools.assign_cpp(ad_group_id=owner["ad_group_id"], cpp_id=cpp_id, name=name)

    with pytest.raises(ToolError, match=message):
        run_async(go())
    assert apple.writes == []


def test_unassign_cpp_deletes_ad():
    captured: dict = {}

    def handler(req: httpx.Request) -> httpx.Response:
        captured["method"] = req.method
        captured["url"] = str(req.url)
        captured["ctx"] = req.headers.get("x-ap-context")
        return httpx.Response(204)

    async def go() -> None:
        client = _build_client(handler)
        try:
            await cpp_ads.unassign_cpp(
                client,
                org_id=7,
                campaign_id=111,
                adgroup_id=222,
                ad_id=9001,
            )
        finally:
            await client.aclose()

    asyncio.run(go())

    assert captured["method"] == "DELETE"
    assert captured["url"].endswith("/campaigns/111/adgroups/222/ads/9001")
    assert captured["ctx"] == "orgId=7"


def test_list_ads_uses_find_pagination():
    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        return httpx.Response(
            200,
            json={
                "data": [{"id": 1, "creativeId": "cpp-1"}],
                "pagination": {"totalResults": 1},
            },
        )

    async def go() -> list:
        client = _build_client(handler)
        try:
            return await cpp_ads.list_ads(
                client, org_id=5, campaign_id=111, adgroup_id=222,
            )
        finally:
            await client.aclose()

    rows = asyncio.run(go())

    assert rows == [{"id": 1, "creativeId": "cpp-1"}]
    assert calls[0].endswith("/campaigns/111/adgroups/222/ads/find")


def test_assign_cpp_raises_on_api_error():
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text="bad creative")

    async def go() -> None:
        client = _build_client(handler)
        try:
            await cpp_ads.assign_cpp(
                client,
                org_id=1,
                campaign_id=1,
                adgroup_id=1,
                adam_id="1",
                cpp_id="x",
                name="n",
            )
        finally:
            await client.aclose()

    with pytest.raises(ASAAPIError) as ei:
        asyncio.run(go())
    assert ei.value.status == 400
