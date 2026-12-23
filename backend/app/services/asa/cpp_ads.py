"""Apple Search Ads Campaign Management API helpers — Custom Product Page ads.

Wires an App Store Connect Custom Product Page (CPP) to an Apple Search Ads
ad group by creating an **Ad** inside the ad group whose creative references
the CPP id. Once an Ad referencing a CPP is enabled, the ad group serves that
tailored page instead of the default product page.

Resource hierarchy (ASA v5 Campaign Management API):

    /campaigns/{campaignId}/adgroups/{adGroupId}/ads

Each function takes an :class:`ASAClient` and returns the parsed ``data`` from
Apple. No DB access here; the MCP tool layer owns auth + persistence.

An Ad points to a *creative*, never to the page: ``assign_cpp`` finds or creates the
creative of the page first. Apple allows one creative per page and organization, and one
Custom Product Page per ad group.
https://developer.apple.com/documentation/apple_ads/create-an-ad
"""
from __future__ import annotations

from typing import Any

from app.services.asa.client import ASAClient
from app.services.asa.errors import ProductPageNotFoundError

CUSTOM_PRODUCT_PAGE = "CUSTOM_PRODUCT_PAGE"
AD_NAME_MAX_LENGTH = 255


def _ads_path(campaign_id: int, adgroup_id: int) -> str:
    """Build the ASA ads collection path for an ad group."""
    return f"/campaigns/{campaign_id}/adgroups/{adgroup_id}/ads"


async def list_ads(
    client: ASAClient, *, org_id: int, campaign_id: int, adgroup_id: int,
) -> list[dict[str, Any]]:
    """List the Ads in an ad group.

    ``POST /campaigns/{campaignId}/adgroups/{adGroupId}/ads/find`` — uses the
    paginated ``find`` selector like the other ASA listings (campaigns /
    ad groups). Each returned Ad carries the creative reference identifying
    which Custom Product Page (if any) it serves.
    """
    return await client.get_all_pages(
        "POST", f"{_ads_path(campaign_id, adgroup_id)}/find", org_id=org_id,
    )


async def _creative_id(
    client: ASAClient, *, org_id: int, adam_id: str, page: dict[str, Any],
) -> int:
    existing = await client.get_all_pages(
        "POST", "/creatives/find", org_id=org_id,
        conditions=[{"field": "adamId", "operator": "EQUALS", "values": [adam_id]}],
    )
    for creative in existing:
        if creative.get("productPageId") == page["id"]:
            return creative["id"]
    created = await client.request(
        "POST", "/creatives", org_id=org_id,
        json={
            "adamId": int(adam_id),
            "productPageId": page["id"],
            "name": page["name"],
            "type": CUSTOM_PRODUCT_PAGE,
        },
    )
    return created["data"]["id"]


async def assign_cpp(
    client: ASAClient,
    *,
    org_id: int,
    campaign_id: int,
    adgroup_id: int,
    adam_id: str,
    cpp_id: str,
    name: str,
) -> dict[str, Any]:
    """Create an Ad in the ad group that serves a Custom Product Page; returns the Ad.

    ``adam_id`` is the App Store id of the campaign's app. Raises
    :class:`ProductPageNotFoundError` when that app has no page ``cpp_id``.
    """
    pages = await client.request("GET", f"/apps/{adam_id}/product-pages", org_id=org_id)
    page = next((p for p in pages.get("data") or [] if p["id"] == cpp_id), None)
    if page is None:
        raise ProductPageNotFoundError(cpp_id)
    payload = await client.request(
        "POST",
        _ads_path(campaign_id, adgroup_id),
        org_id=org_id,
        json={
            "creativeId": await _creative_id(
                client, org_id=org_id, adam_id=adam_id, page=page,
            ),
            "name": name,
            "status": "ENABLED",
        },
    )
    return payload.get("data") or {}


async def unassign_cpp(
    client: ASAClient,
    *,
    org_id: int,
    campaign_id: int,
    adgroup_id: int,
    ad_id: int,
) -> None:
    """Remove a Custom Product Page Ad from the ad group.

    ``DELETE /campaigns/{campaignId}/adgroups/{adGroupId}/ads/{adId}``

    Deleting the Ad stops the ad group from serving the CPP; the ad group
    falls back to the default product page (or another remaining Ad). Apple
    returns ``204 No Content`` on success.
    """
    await client.request(
        "DELETE",
        f"{_ads_path(campaign_id, adgroup_id)}/{ad_id}",
        org_id=org_id,
    )
