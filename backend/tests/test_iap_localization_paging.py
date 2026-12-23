"""Bug 096: an in-app purchase's texts are read in full, whatever Apple includes by default."""
from __future__ import annotations

import json
from types import SimpleNamespace

import httpx

import app.api.v1.pricing as pricing_routes
from app.schemas.pricing import BulkLocalizationRequest, LocalizationCreate
from app.services.asc.pricing import ASCPricingService
from tests.test_asc_raw_http_removed import _Apple

PAGE = 10
LOCALES = ["en-US", "de-DE", "fr-FR", "es-ES", "it", "ja", "ko", "pt-BR", "ru", "sv", "tr", "uk"]
TEXTS = [
    {"type": "inAppPurchaseLocalizations", "id": f"loc-{locale}",
     "attributes": {"locale": locale, "name": "Coins", "description": "d"}}
    for locale in LOCALES
]


def _answer(request: httpx.Request) -> httpx.Response:
    """Includes the first ten texts with the purchase and pages the list by ten."""
    if request.method != "GET":
        sent = json.loads(request.content)["data"]
        return httpx.Response(200, json={"data": {"id": sent.get("id", "new"), **sent}})
    if request.url.path.endswith("/IAP_1"):
        return httpx.Response(200, json={"data": {"id": "IAP_1"}, "included": TEXTS[:PAGE]})
    if "cursor" in request.url.params:
        return httpx.Response(200, json={"data": TEXTS[PAGE:], "links": {}})
    return httpx.Response(200, json={
        "data": TEXTS[:PAGE], "links": {"next": f"{request.url.copy_set_param('cursor', 'x')}"},
    })


async def test_every_text_is_read(monkeypatch):
    apple = _Apple(monkeypatch, _answer)
    found = await ASCPricingService(apple.client).list_iap_localizations("IAP_1")
    assert [item["attributes"]["locale"] for item in found] == LOCALES
    # The v1 path does not exist at Apple; the fake would answer it all the same.
    assert [r.url.path for r in apple.requests] == ["/v2/inAppPurchases/IAP_1/inAppPurchaseLocalizations"] * 2
    assert "state" in apple.requests[0].url.params["fields[inAppPurchaseLocalizations]"].split(",")


async def test_a_bulk_save_updates_a_text_from_the_second_page(monkeypatch):
    apple = _Apple(monkeypatch, _answer)

    async def resolve(*_args):
        return SimpleNamespace(id=1, asc_iap_id="IAP_1")

    async def get_client(*_args):
        return apple.client

    monkeypatch.setattr(pricing_routes, "_get_verified_app", resolve)
    monkeypatch.setattr(pricing_routes, "_get_verified_iap", resolve)
    monkeypatch.setattr(pricing_routes, "_get_asc_client_for_app", get_client)

    out = await pricing_routes.bulk_sync_iap_localizations(
        app_id=1, iap_id=1, current_user={"user_id": "1"}, session=None,
        body=BulkLocalizationRequest(localizations=[
            LocalizationCreate(locale="uk", name="Монети", description="опис"),
        ]),
    )

    assert (out.created, out.updated, out.failed) == (0, 1, 0)
    writes = [(r.method, r.url.path) for r in apple.requests if r.method != "GET"]
    assert writes == [("PATCH", "/v1/inAppPurchaseLocalizations/loc-uk")]
