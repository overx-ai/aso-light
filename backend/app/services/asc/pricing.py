"""Service for managing subscription and IAP prices via ASC API."""

from __future__ import annotations

import base64
import json
from collections.abc import Mapping
from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

from app.services.asc.errors import (
    ASCAnswerUnreadableError,
    ASCAPIError,
    ASCRequestInvalidError,
    ChildResourceNotFoundError,
)
from app.services.asc.price_point_cache import compute_price_point_id

if TYPE_CHECKING:
    from app.services.asc.client import ASCClient

IAP_PRICE_POINT_MISSING_DETAIL = (
    "App Store Connect returned no price point for the {territory} price "
    "of this in-app purchase."
)

SUBSCRIPTION_PRICE_POINT_MISSING_DETAIL = (
    "App Store Connect returned no amount for the {territory} price of this subscription."
)

IAP_SCHEDULE_UNREADABLE_DETAIL = (
    "App Store Connect returned an incomplete price schedule for this "
    "in-app purchase."
)

LISTING_INCOMPLETE_DETAIL = "App Store Connect returned an incomplete list."

# Apple's price schedule runs on US Pacific days, not UTC.
APPLE_PRICING_TZ = ZoneInfo("America/Los_Angeles")


def next_price_change_date(now: datetime | None = None) -> date:
    """The next day on Apple's pricing calendar, the ``startDate`` of a price change."""
    now = now or datetime.now(timezone.utc)
    return now.astimezone(APPLE_PRICING_TZ).date() + timedelta(days=1)


def subscription_price_start_date(current_price: float | None) -> date | None:
    """Date a change to an existing price; leave a territory's first price undated."""
    return next_price_change_date() if current_price is not None else None


def _unreadable_iap_schedule() -> ASCAPIError:
    return ASCAPIError(502, {"errors": [{"detail": IAP_SCHEDULE_UNREADABLE_DETAIL}]})

# A yearly subscription can also be sold as a monthly plan with a 12-month commitment, with
# prices and offers of its own. Everything stored and priced here is the upfront plan.
MONTHLY_PLAN = "MONTHLY"
UPFRONT_PLAN = "UPFRONT"
STANDARD_PLAN_TYPES = frozenset({None, UPFRONT_PLAN})
# Sorts after every real date: a price exists, but no upfront one is in effect.
NO_UPFRONT_PRICE = "9999-12-31"


def _is_upfront(price: dict) -> bool:
    return price.get("attributes", {}).get("planType") in STANDARD_PLAN_TYPES


class ASCPricingService:
    """Service for managing subscription and IAP prices via ASC API.

    Wraps the JSON:API calls for subscription groups, subscriptions,
    price points, IAPs, and price mutations.
    """

    def __init__(self, client: ASCClient):
        self.client = client
        self._sells_monthly_plan: dict[str, bool | ASCAPIError] = {}
        self._upfront_starts: dict[str, list[tuple[str | None, str]]] = {}

    @property
    def base_v2(self) -> str:
        return self.client.BASE_URL.replace("/v1", "/v2")

    # ------------------------------------------------------------------
    # Child-membership guards (IDOR protection)
    #
    # The REST/MCP handlers verify the PARENT (subscription / IAP /
    # group) belongs to the caller's app, then pass a raw child id
    # straight to ASC. Within one Apple team that lets a user owning
    # parent A mutate parent B's child by authorizing against A. Each
    # helper below re-lists the parent's children and asserts the child
    # id is a member before any mutate/delete, raising
    # ``ChildResourceNotFoundError`` (mapped to 404 / ToolError) on a
    # mismatch. The extra ASC GET is acceptable on write paths.
    # ------------------------------------------------------------------

    @staticmethod
    def _assert_member(
        child_id: str, member_ids: set[str], not_found_message: str,
    ) -> None:
        """Raise ``ChildResourceNotFoundError`` unless ``child_id`` is a member.

        Shared core of the four membership guards: each lists its parent's
        children (using the per-child-type list method) and passes the set
        of child ids here. Keeping this tiny and synchronous lets every
        guard read as "list children → assert membership → 404/ToolError".
        """
        if child_id not in member_ids:
            raise ChildResourceNotFoundError(not_found_message)

    async def assert_subscription_localization(
        self, subscription_id: str, localization_id: str,
    ) -> None:
        """Assert ``localization_id`` belongs to ``subscription_id``."""
        existing = await self.list_subscription_localizations(subscription_id)
        self._assert_member(
            localization_id,
            {item["id"] for item in existing},
            "Localization not found for this subscription",
        )

    async def assert_iap_localization(
        self, iap_id: str, localization_id: str,
    ) -> None:
        """Assert ``localization_id`` belongs to ``iap_id``."""
        existing = await self.list_iap_localizations(iap_id)
        self._assert_member(
            localization_id,
            {item["id"] for item in existing},
            "Localization not found for this in-app purchase",
        )

    async def assert_subscription_group_localization(
        self, group_id: str, localization_id: str,
    ) -> None:
        """Assert ``localization_id`` belongs to ``group_id``."""
        existing = await self.list_subscription_group_localizations(group_id)
        self._assert_member(
            localization_id,
            {item["id"] for item in existing},
            "Localization not found for this subscription group",
        )

    async def assert_subscription_intro_offer(
        self, subscription_id: str, offer_id: str,
    ) -> None:
        """Assert ``offer_id`` belongs to ``subscription_id``."""
        existing = await self.list_subscription_introductory_offers(
            subscription_id
        )
        self._assert_member(
            offer_id,
            {entry["resource"]["id"] for entry in existing},
            "Introductory offer not found for this subscription",
        )

    # ------------------------------------------------------------------
    # Subscription Groups
    # ------------------------------------------------------------------

    async def list_subscription_groups(self, app_id: str) -> list[dict]:
        """Fetch subscription groups for an app.

        ``GET /v1/apps/{app_id}/subscriptionGroups``

        Returns:
            List of JSON:API resource objects with id and attributes.referenceName.
        """
        return await self.client._get_all_pages(
            f"/apps/{app_id}/subscriptionGroups",
            params={
                "fields[subscriptionGroups]": "referenceName",
                "limit": 200,
            },
        )

    # ------------------------------------------------------------------
    # Subscriptions
    # ------------------------------------------------------------------

    async def list_subscriptions(self, group_id: str) -> list[dict]:
        """Fetch subscriptions within a group.

        ``GET /v1/subscriptionGroups/{group_id}/subscriptions``

        Returns:
            List of JSON:API resource objects with productId, name,
            state, subscriptionPeriod.
        """
        return await self.client._get_all_pages(
            f"/subscriptionGroups/{group_id}/subscriptions",
            params={
                "fields[subscriptions]": "productId,name,state,subscriptionPeriod",
                "limit": 200,
            },
        )

    # ------------------------------------------------------------------
    # Subscription Prices
    # ------------------------------------------------------------------

    async def get_subscription_prices(
        self, subscription_id: str, today: date | None = None, *, with_upcoming: bool = False,
    ) -> list[dict]:
        """The upfront price in effect today in every territory of a subscription.

        ``GET /v1/subscriptions/{subscription_id}/prices`` lists the whole
        schedule: the undated initial price, past changes and changes not
        started yet. Per territory, the row with the latest ``startDate``
        on or before today (Apple's Pacific day) wins; undated sorts first.
        Prices of the monthly plan with a commitment are left out.
        ``with_upcoming`` adds the first price of a territory that has none in effect yet,
        with its ISO date as ``starts_on``.
        Raises when Apple names a price without its amount.
        """
        today = today or datetime.now(APPLE_PRICING_TZ).date()
        rows, included = await self._subscription_price_schedule(subscription_id)

        today_key = today.isoformat()
        in_effect: dict[str | None, tuple[str, dict]] = {}
        upcoming: dict[str | None, tuple[str, dict]] = {}
        for price in rows:
            start = price.get("attributes", {}).get("startDate") or ""
            if not _is_upfront(price):
                continue
            territory = self._price_territory(price)
            if start > today_key:
                if territory not in upcoming or start < upcoming[territory][0]:
                    upcoming[territory] = (start, price)
            elif territory not in in_effect or start >= in_effect[territory][0]:
                in_effect[territory] = (start, price)

        listed = {**upcoming, **in_effect} if with_upcoming else in_effect

        price_points_map: dict[str, dict] = {}
        territories_map: dict[str, dict] = {}
        for item in included:
            if item["type"] == "subscriptionPricePoints":
                price_points_map[item["id"]] = item
            elif item["type"] == "territories":
                territories_map[item["id"]] = item

        # Enrich each price entry with resolved territory and price point data
        result: list[dict] = []
        for territory_id, (start, price) in listed.items():
            pp_ref = (
                price.get("relationships", {})
                .get("subscriptionPricePoint", {})
                .get("data", {})
            )
            pp_id = pp_ref.get("id") if pp_ref else None

            amounts = price_points_map.get(pp_id, {}).get("attributes", {})
            if amounts.get("customerPrice") is None:
                raise ASCAPIError(502, {"errors": [{
                    "detail": SUBSCRIPTION_PRICE_POINT_MISSING_DETAIL.format(territory=territory_id),
                }]})
            territory_data = territories_map.get(territory_id, {}) if territory_id else {}

            result.append({
                "id": price["id"],
                "price_point_id": pp_id,
                "territory_code": territory_id,
                "customer_price": float(amounts["customerPrice"]),
                "proceeds": float(amounts.get("proceeds", 0)),
                "currency_code": territory_data.get("attributes", {}).get(
                    "currency", ""
                ),
                **({"starts_on": start} if start > today_key else {}),
            })

        return result

    async def monthly_plan_territories(self, subscription_id: str, on: str | None = None) -> set[str]:
        """Alpha-3 codes where Apple sells the monthly plan with a 12-month commitment: both
        priced and available there. With ``on``, an ISO day, a price that starts later does not
        count.

        Raises on an incomplete answer: read as "no plan", it would let a clone take the
        product off sale.
        """
        incomplete = ASCAPIError(502, {"errors": [{"detail": LISTING_INCOMPLETE_DETAIL}]})
        prices, _ = await self._all_pages(await self.client._get(
            f"/subscriptions/{subscription_id}/prices",
            params={"filter[planType]": MONTHLY_PLAN, "include": "territory", "limit": 200},
        ))
        priced = {
            self._price_territory(price) for price in prices
            if on is None or (price.get("attributes", {}).get("startDate") or on) <= on
        }
        if None in priced:
            raise incomplete
        if not priced:
            return set()

        listed, _ = await self._all_pages(await self.client._get(
            f"/subscriptions/{subscription_id}/planAvailabilities", params={"limit": 200},
        ))
        plans = [
            plan["id"] for plan in listed
            if plan.get("attributes", {}).get("planType") == MONTHLY_PLAN
        ]
        if not plans:
            raise incomplete
        available: set[str] = set()
        for plan_id in plans:
            territories, _ = await self._all_pages(await self.client._get(
                f"/subscriptionPlanAvailabilities/{plan_id}/availableTerritories", params={"limit": 200},
            ))
            available |= {territory["id"] for territory in territories}
        return priced & available

    async def get_subscription_price_territories(
        self, subscription_id: str,
    ) -> dict[str | None, str]:
        """Apple's territory code → ISO date of its first upfront price, "" if undated.

        Unlike :meth:`get_subscription_prices` this includes territories whose
        only price starts later, and gives :data:`NO_UPFRONT_PRICE` for one with
        only the monthly plan: callers delete offers where a territory is missing.
        ``None`` stands for a price without a territory.
        """
        rows, _ = await self._subscription_price_schedule(subscription_id)
        first: dict[str | None, str] = {}
        for price in rows:
            start = price.get("attributes", {}).get("startDate") or ""
            if not _is_upfront(price):
                start = NO_UPFRONT_PRICE
            territory = self._price_territory(price)
            first[territory] = min(start, first.get(territory, start))
        return first

    async def _subscription_price_schedule(
        self, subscription_id: str,
    ) -> tuple[list[dict], list[dict]]:
        response = await self.client._get(
            f"/subscriptions/{subscription_id}/prices",
            params={
                "include": "subscriptionPricePoint,territory",
                "fields[subscriptionPricePoints]": "customerPrice,proceeds,proceedsYear2",
                "fields[territories]": "currency",
                "limit": 200,
            },
        )
        prices, included = await self._all_pages(response)
        self._sells_monthly_plan[subscription_id] = any(
            price.get("attributes", {}).get("planType") == MONTHLY_PLAN for price in prices
        )
        self._upfront_starts[subscription_id] = [
            (self._price_territory(price), price.get("attributes", {}).get("startDate") or "")
            for price in prices if _is_upfront(price)
        ]
        return prices, included

    def planned_price_change(self, subscription_id: str, territory: str, after: date) -> str | None:
        """ISO date of the first upfront price that starts after ``after`` in an alpha-3
        territory, from the last price list read by this service. Makes no request.
        """
        return min(
            (
                start for code, start in self._upfront_starts.get(subscription_id, [])
                if code == territory and start > after.isoformat()
            ),
            default=None,
        )

    async def _needs_plan_named(self, subscription_id: str) -> bool:
        """Whether Apple holds monthly prices for it. Apple documents no default plan for a
        request that names none; all other subscriptions are priced without naming one.

        A failed read is remembered: an apply asks once per country, and the client
        already retries each read for half a minute or more.
        """
        if subscription_id not in self._sells_monthly_plan:
            try:
                await self._subscription_price_schedule(subscription_id)
            except ASCAPIError as exc:
                self._sells_monthly_plan[subscription_id] = exc
        known = self._sells_monthly_plan[subscription_id]
        if isinstance(known, ASCAPIError):
            raise known
        return known

    @staticmethod
    def _price_territory(price: dict) -> str | None:
        return (
            price.get("relationships", {}).get("territory", {}).get("data", {}) or {}
        ).get("id")

    # ------------------------------------------------------------------
    # Price Points
    # ------------------------------------------------------------------

    async def _all_pages(self, first_page: dict) -> tuple[list[dict], list[dict]]:
        """``data`` and ``included`` of a listing, following ``links.next``.

        Raises on a page without ``data``: callers delete offers and price
        products by what the list does not contain.
        """
        data: list[dict] = []
        included: list[dict] = []
        page: dict | None = first_page
        while page is not None:
            if not isinstance(page, dict) or not isinstance(page.get("data"), list):
                raise ASCAnswerUnreadableError("GET", LISTING_INCOMPLETE_DETAIL)
            data.extend(page["data"])
            included.extend(page.get("included", []))
            next_url = page.get("links", {}).get("next")
            page = await self.client._get(next_url) if next_url else None
        return data, included

    async def _price_point_ladder(self, first_page: dict) -> list[dict]:
        """Every price point of a listing, enriched with its territory's currency.

        A later page that still fails after the client's retries raises:
        returning what was read so far would pass a truncated price ladder
        off as complete (docs/bugs/011).
        """
        all_data, included = await self._all_pages(first_page)
        territories_map = {
            item["id"]: item for item in included if item["type"] == "territories"
        }

        result: list[dict] = []
        for pp in all_data:
            attrs = pp.get("attributes", {})
            territory_ref = (
                pp.get("relationships", {})
                .get("territory", {})
                .get("data", {})
            )
            territory_id = territory_ref.get("id") if territory_ref else None
            territory_data = territories_map.get(territory_id, {}) if territory_id else {}

            result.append({
                "price_point_id": pp["id"],
                "territory_code": territory_id,
                "customer_price": float(attrs.get("customerPrice", 0)),
                "proceeds": float(attrs.get("proceeds", 0)),
                "currency_code": territory_data.get("attributes", {}).get(
                    "currency", ""
                ),
            })
        return result

    async def get_price_points(
        self,
        subscription_id: str,
        territory_code: str | None = None,
    ) -> list[dict]:
        """Fetch available price points for a subscription.

        ``GET /v1/subscriptions/{subscription_id}/pricePoints``

        Args:
            subscription_id: The ASC subscription identifier.
            territory_code: Optional ISO territory code to filter by.

        Returns:
            List of enriched price point dicts with territory info.
        """
        params: dict[str, str | int] = {
            "include": "territory",
            # `territory` must be in the field spec or Apple omits the
            # relationship from the response (and we lose the currency).
            "fields[subscriptionPricePoints]": "customerPrice,proceeds,proceedsYear2,territory",
            "fields[territories]": "currency",
            "limit": 200,
        }
        if territory_code:
            params["filter[territory]"] = territory_code
        if await self._needs_plan_named(subscription_id):
            params["filter[planType]"] = UPFRONT_PLAN

        response = await self.client._get(
            f"/subscriptions/{subscription_id}/pricePoints",
            params=params,
        )

        return await self._price_point_ladder(response)

    # ------------------------------------------------------------------
    # Price Point Equalizations
    # ------------------------------------------------------------------

    async def get_price_point_equalizations(
        self, price_point_id: str
    ) -> list[dict]:
        """Get equalized price points for other territories.

        ``GET /v1/subscriptionPricePoints/{id}/equalizations``

        Given a reference price point, returns the Apple-equalized
        prices for all other territories.

        Returns:
            List of enriched equalization dicts with territory info.
        """
        response = await self.client._get(
            f"/subscriptionPricePoints/{price_point_id}/equalizations",
            params={
                "include": "territory",
                "fields[subscriptionPricePoints]": "customerPrice,proceeds,proceedsYear2,territory",
                "fields[territories]": "currency",
                "limit": 200,
            },
        )

        return await self._price_point_ladder(response)

    # ------------------------------------------------------------------
    # Create / Update Subscription Price
    # ------------------------------------------------------------------

    async def create_subscription_price(
        self,
        subscription_id: str,
        price_point_id: str,
        preserve_current_price: bool = False,
        start_date: date | None = None,
    ) -> dict:
        """Set a new upfront price for a subscription territory.

        ``POST /v1/subscriptionPrices``

        Args:
            subscription_id: ASC subscription ID.
            price_point_id: ASC price point ID to set.
            preserve_current_price: Whether existing subscribers keep
                their current price.
            start_date: When the price takes effect. Required for every
                price after the first: an undated price is the initial one,
                which Apple refuses to create again once approved.

        Returns:
            The created subscriptionPrice resource dict.
        """
        attributes: dict[str, bool | str] = {"preserveCurrentPrice": preserve_current_price}
        if start_date is not None:
            attributes["startDate"] = start_date.isoformat()
        if await self._needs_plan_named(subscription_id):
            attributes["planType"] = UPFRONT_PLAN
        body = {
            "data": {
                "type": "subscriptionPrices",
                "attributes": attributes,
                "relationships": {
                    "subscription": {
                        "data": {
                            "type": "subscriptions",
                            "id": subscription_id,
                        }
                    },
                    "subscriptionPricePoint": {
                        "data": {
                            "type": "subscriptionPricePoints",
                            "id": price_point_id,
                        }
                    },
                },
            }
        }
        return await self.client._post("/subscriptionPrices", json=body)

    # ------------------------------------------------------------------
    # In-App Purchases
    # ------------------------------------------------------------------

    async def list_iaps(self, app_id: str) -> list[dict]:
        """Fetch in-app purchases for an app.

        ``GET /v1/apps/{app_id}/inAppPurchasesV2``

        Returns:
            List of JSON:API resource objects with name, productId,
            inAppPurchaseType, state.
        """
        return await self.client._get_all_pages(
            f"/apps/{app_id}/inAppPurchasesV2",
            params={
                "fields[inAppPurchases]": "name,productId,inAppPurchaseType,state",
                "limit": 200,
            },
        )

    # ------------------------------------------------------------------
    # Subscription Localizations
    # ------------------------------------------------------------------

    async def list_subscription_localizations(
        self, subscription_id: str
    ) -> list[dict]:
        """Fetch localizations for a subscription.

        ``GET /v1/subscriptions/{subscription_id}/subscriptionLocalizations``

        Returns:
            List of JSON:API resource objects with locale, name, description, state.
            ``state`` is one of: ``PREPARE_FOR_SUBMISSION``, ``WAITING_FOR_REVIEW``,
            ``IN_REVIEW``, ``REJECTED``, ``APPROVED``, ``DEVELOPER_ACTION_NEEDED``.
            Required for clients to filter REJECTED localizations during
            recovery flows (see ``delete_subscription_localization``).
        """
        return await self.client._get_all_pages(
            f"/subscriptions/{subscription_id}/subscriptionLocalizations",
            params={
                "fields[subscriptionLocalizations]": "locale,name,description,state",
                "limit": 200,
            },
        )

    async def create_subscription_localization(
        self,
        subscription_id: str,
        locale: str,
        name: str,
        description: str,
    ) -> dict:
        """Create a localization for a subscription.

        ``POST /v1/subscriptionLocalizations``

        Returns:
            The created subscriptionLocalization resource dict.
        """
        body = {
            "data": {
                "type": "subscriptionLocalizations",
                "attributes": {
                    "locale": locale,
                    "name": name,
                    "description": description,
                },
                "relationships": {
                    "subscription": {
                        "data": {
                            "type": "subscriptions",
                            "id": subscription_id,
                        }
                    },
                },
            }
        }
        return await self.client._post(
            "/subscriptionLocalizations", json=body
        )

    async def update_subscription_localization(
        self,
        localization_id: str,
        name: str,
        description: str,
    ) -> dict:
        """Update a subscription localization (locale is immutable).

        ``PATCH /v1/subscriptionLocalizations/{localization_id}``

        Returns:
            The updated subscriptionLocalization resource dict.
        """
        body = {
            "data": {
                "type": "subscriptionLocalizations",
                "id": localization_id,
                "attributes": {
                    "name": name,
                    "description": description,
                },
            }
        }
        return await self.client._patch(
            f"/subscriptionLocalizations/{localization_id}", json=body
        )

    async def delete_subscription_localization(
        self, localization_id: str
    ) -> None:
        """Delete a subscription localization.

        ``DELETE /v1/subscriptionLocalizations/{localization_id}``

        Apple allows deletion regardless of localization state (including
        ``REJECTED``), unlike PATCH which is blocked on REJECTED with a 409.
        This is the recovery path when a localization is stuck in REJECTED:
        delete and re-create. The new localization is born in
        ``PREPARE_FOR_SUBMISSION`` state, which unblocks the parent
        subscription's "Submit for Review" button.
        """
        await self.client._delete(
            f"/subscriptionLocalizations/{localization_id}"
        )

    # ------------------------------------------------------------------
    # IAP Localizations
    # ------------------------------------------------------------------

    async def list_iap_localizations(self, iap_id: str) -> list[dict]:
        """Every localization of an in-app purchase.

        ``GET /v2/inAppPurchases/{id}/inAppPurchaseLocalizations`` — the list only exists on
        v2. Not ``?include=inAppPurchaseLocalizations``: Apple silently caps included records.

        Returns:
            List of JSON:API resource objects with locale, name, description, state.
        """
        return await self.client._get_all_pages(
            f"{self.base_v2}/inAppPurchases/{iap_id}/inAppPurchaseLocalizations",
            params={
                "fields[inAppPurchaseLocalizations]": "locale,name,description,state",
                "limit": 200,
            },
        )

    async def create_iap_localization(
        self,
        iap_id: str,
        locale: str,
        name: str,
        description: str,
    ) -> dict:
        """Create a localization for an in-app purchase.

        ``POST /v1/inAppPurchaseLocalizations``

        Returns:
            The created inAppPurchaseLocalization resource dict.
        """
        body = {
            "data": {
                "type": "inAppPurchaseLocalizations",
                "attributes": {
                    "locale": locale,
                    "name": name,
                    "description": description,
                },
                "relationships": {
                    "inAppPurchaseV2": {
                        "data": {
                            "type": "inAppPurchases",
                            "id": iap_id,
                        }
                    },
                },
            }
        }
        return await self.client._post(
            "/inAppPurchaseLocalizations", json=body
        )

    async def update_iap_localization(
        self,
        localization_id: str,
        name: str,
        description: str,
    ) -> dict:
        """Update an IAP localization (locale is immutable).

        ``PATCH /v1/inAppPurchaseLocalizations/{localization_id}``

        Returns:
            The updated inAppPurchaseLocalization resource dict.
        """
        body = {
            "data": {
                "type": "inAppPurchaseLocalizations",
                "id": localization_id,
                "attributes": {
                    "name": name,
                    "description": description,
                },
            }
        }
        return await self.client._patch(
            f"/inAppPurchaseLocalizations/{localization_id}", json=body
        )

    # ------------------------------------------------------------------
    # Review Screenshots
    # ------------------------------------------------------------------

    async def get_subscription_review_screenshot(
        self, subscription_id: str
    ) -> dict | None:
        """Get the review screenshot for a subscription (or None)."""
        response = await self.client._get(
            f"/subscriptions/{subscription_id}/appStoreReviewScreenshot",
        )
        return response.get("data")

    async def delete_subscription_review_screenshot(
        self, screenshot_id: str
    ) -> None:
        """Delete a subscription review screenshot."""
        await self.client._delete(
            f"/subscriptionAppStoreReviewScreenshots/{screenshot_id}"
        )

    async def delete_iap_review_screenshot(
        self, screenshot_id: str
    ) -> None:
        """Delete an IAP review screenshot."""
        await self.client._delete(
            f"/inAppPurchaseAppStoreReviewScreenshots/{screenshot_id}"
        )

    async def upload_subscription_review_screenshot(
        self,
        subscription_id: str,
        file_name: str,
        file_bytes: bytes,
    ) -> dict:
        """Upload a review screenshot for a subscription (3-step flow).

        If an existing screenshot is stuck (AWAITING_UPLOAD), deletes it first.
        """
        import hashlib

        # Delete existing screenshot if present (stuck or completed)
        existing = await self.get_subscription_review_screenshot(subscription_id)
        if existing:
            await self.delete_subscription_review_screenshot(existing["id"])

        checksum = hashlib.md5(file_bytes).hexdigest()

        # Step 1: Reserve
        reserve_body = {
            "data": {
                "type": "subscriptionAppStoreReviewScreenshots",
                "attributes": {
                    "fileName": file_name,
                    "fileSize": len(file_bytes),
                },
                "relationships": {
                    "subscription": {
                        "data": {
                            "type": "subscriptions",
                            "id": subscription_id,
                        }
                    },
                },
            }
        }
        reservation = await self.client._post(
            "/subscriptionAppStoreReviewScreenshots", json=reserve_body
        )

        screenshot_id = reservation["data"]["id"]
        operations = reservation["data"]["attributes"].get(
            "uploadOperations", []
        )

        # Step 2: Upload binary (use Apple's requested content type)
        for op in operations:
            content_type = "application/octet-stream"
            for hdr in op.get("requestHeaders", []):
                if hdr.get("name", "").lower() == "content-type":
                    content_type = hdr["value"]
            offset = op.get("offset", 0)
            await self.client._put_binary(
                op["url"],
                file_bytes[offset:offset + op["length"]],
                content_type=content_type,
            )

        # Step 3: Commit
        commit_body = {
            "data": {
                "type": "subscriptionAppStoreReviewScreenshots",
                "id": screenshot_id,
                "attributes": {
                    "uploaded": True,
                    "sourceFileChecksum": checksum,
                },
            }
        }
        return await self.client._patch(
            f"/subscriptionAppStoreReviewScreenshots/{screenshot_id}",
            json=commit_body,
        )

    async def get_iap_review_screenshot(
        self, iap_id: str
    ) -> dict | None:
        """Get the review screenshot for an IAP (or None). Uses v2 API."""
        url = (
            f"{self.base_v2}/inAppPurchases/{iap_id}"
            f"?include=appStoreReviewScreenshot"
            f"&fields[inAppPurchaseAppStoreReviewScreenshots]="
            f"fileName,fileSize,sourceFileChecksum,imageAsset,assetToken"
            f"&fields[inAppPurchases]=name"
        )
        data = await self.client._get(url)
        for item in data.get("included", []):
            if item.get("type") == "inAppPurchaseAppStoreReviewScreenshots":
                return item
        return None

    async def upload_iap_review_screenshot(
        self,
        iap_id: str,
        file_name: str,
        file_bytes: bytes,
    ) -> dict:
        """Upload a review screenshot for an IAP (3-step flow).

        If an existing screenshot is present, deletes it first.
        """
        import hashlib

        # Delete existing screenshot if present
        existing = await self.get_iap_review_screenshot(iap_id)
        if existing:
            await self.delete_iap_review_screenshot(existing["id"])

        checksum = hashlib.md5(file_bytes).hexdigest()

        # Step 1: Reserve
        reserve_body = {
            "data": {
                "type": "inAppPurchaseAppStoreReviewScreenshots",
                "attributes": {
                    "fileName": file_name,
                    "fileSize": len(file_bytes),
                },
                "relationships": {
                    "inAppPurchaseV2": {
                        "data": {
                            "type": "inAppPurchases",
                            "id": iap_id,
                        }
                    },
                },
            }
        }
        reservation = await self.client._post(
            "/inAppPurchaseAppStoreReviewScreenshots", json=reserve_body
        )

        screenshot_id = reservation["data"]["id"]
        operations = reservation["data"]["attributes"].get(
            "uploadOperations", []
        )

        # Step 2: Upload binary (use Apple's requested content type)
        for op in operations:
            content_type = "application/octet-stream"
            for hdr in op.get("requestHeaders", []):
                if hdr.get("name", "").lower() == "content-type":
                    content_type = hdr["value"]
            offset = op.get("offset", 0)
            await self.client._put_binary(
                op["url"],
                file_bytes[offset:offset + op["length"]],
                content_type=content_type,
            )

        # Step 3: Commit
        commit_body = {
            "data": {
                "type": "inAppPurchaseAppStoreReviewScreenshots",
                "id": screenshot_id,
                "attributes": {
                    "uploaded": True,
                    "sourceFileChecksum": checksum,
                },
            }
        }
        return await self.client._patch(
            f"/inAppPurchaseAppStoreReviewScreenshots/{screenshot_id}",
            json=commit_body,
        )

    # ------------------------------------------------------------------
    # IAP Price Points (v2 API)
    # ------------------------------------------------------------------

    async def get_iap_price_points(
        self,
        iap_id: str,
        territory_code: str | None = None,
    ) -> list[dict]:
        """Fetch available price points for an IAP via v2 API.

        ``GET /v2/inAppPurchases/{id}/pricePoints``

        The v1 API does not support IAP price points; must use v2.

        Args:
            iap_id: The ASC in-app purchase identifier.
            territory_code: Optional alpha-3 territory code to filter by.

        Returns:
            List of enriched price point dicts with territory info.
        """
        params_parts = [
            "include=territory",
            "fields[inAppPurchasePricePoints]=customerPrice,proceeds,territory",
            "fields[territories]=currency",
            "limit=200",
        ]
        if territory_code:
            params_parts.append(f"filter[territory]={territory_code}")

        url = f"{self.base_v2}/inAppPurchases/{iap_id}/pricePoints?{'&'.join(params_parts)}"
        response = await self.client._get(url)
        return await self._price_point_ladder(response)

    # ------------------------------------------------------------------
    # Set IAP Prices (via inAppPurchasePriceSchedules)
    # ------------------------------------------------------------------

    async def set_iap_price(
        self,
        iap_id: str,
        price_entries: list[dict],
        base_territory_alpha3: str = "USA",
    ) -> dict:
        """Set manual prices on an IAP via price schedule.

        ``POST /v1/inAppPurchasePriceSchedules``

        Creates a new price schedule that replaces all manual prices.
        All territories must be submitted at once.

        Apple's JSON:API extension requires:
        * ``baseTerritory`` — the alpha-3 territory whose price acts as
          the master fallback for any territory the schedule omits.
        * ``manualPrices`` inline-created entries with **local-id**
          placeholders of the form ``${...}`` (curly braces, not bare).

        Args:
            iap_id: ASC in-app purchase ID.
            price_entries: List of dicts with keys:
                - territory_code: any code of the territory (used only in
                  the local id to keep entries unique within the request)
                - price_point_id: ASC price point ID to set
                - start_date, end_date: optional ISO dates; a territory may
                  have one entry per period
            base_territory_alpha3: alpha-3 (e.g. ``"USA"``) of the
                fallback territory.

        Returns:
            The created inAppPurchasePriceSchedule resource dict.
        """
        included: list[dict] = []
        manual_prices_data: list[dict] = []

        for entry in price_entries:
            code = entry["territory_code"]
            start, end = entry.get("start_date"), entry.get("end_date")
            # Curly-brace local-id format Apple requires for inline creation.
            local_id = "${" + (f"{code}-{start}" if start else code) + "}"
            dates = {k: v for k, v in (("startDate", start), ("endDate", end)) if v}
            manual_prices_data.append({
                "type": "inAppPurchasePrices",
                "id": local_id,
            })
            included.append({
                "type": "inAppPurchasePrices",
                "id": local_id,
                **({"attributes": dates} if dates else {}),
                "relationships": {
                    "inAppPurchasePricePoint": {
                        "data": {
                            "type": "inAppPurchasePricePoints",
                            "id": entry["price_point_id"],
                        }
                    },
                },
            })

        body = {
            "data": {
                "type": "inAppPurchasePriceSchedules",
                "relationships": {
                    "inAppPurchase": {
                        "data": {
                            "type": "inAppPurchases",
                            "id": iap_id,
                        }
                    },
                    "baseTerritory": {
                        "data": {
                            "type": "territories",
                            "id": base_territory_alpha3,
                        }
                    },
                    "manualPrices": {
                        "data": manual_prices_data,
                    },
                },
            },
            "included": included,
        }

        return await self.client._post(
            "/inAppPurchasePriceSchedules", json=body
        )

    # ------------------------------------------------------------------
    # IAP Price Schedule
    # ------------------------------------------------------------------

    async def get_iap_base_territory(self, iap_id: str) -> str:
        """Alpha-3 territory from which Apple derives the prices the schedule leaves out.

        ``GET /v1/inAppPurchasePriceSchedules/{id}/baseTerritory``; the IAP must have prices.
        """
        schedule = await self.client._get(
            f"{self.base_v2}/inAppPurchases/{iap_id}/iapPriceSchedule"
        )
        try:
            schedule_id = schedule["data"]["id"]
            territory = await self.client._get(
                f"/inAppPurchasePriceSchedules/{schedule_id}/baseTerritory"
            )
            return territory["data"]["id"]
        except (KeyError, TypeError) as exc:
            raise _unreadable_iap_schedule() from exc

    async def get_iap_price_schedule(
        self,
        iap_id: str,
        known_amounts: Mapping[str, tuple[float, float]] | None = None,
    ) -> list[dict]:
        """:meth:`list_iap_schedule_entries` with the amount of each price.

        The result is the whole schedule or an ``ASCAPIError``: the price
        sync deletes the local row of every territory missing from it.

        Resolving an amount costs at least one request per price.
        ``known_amounts`` (price_point_id → customer_price, proceeds) skips it
        for those ids; their entries have an empty ``currency_code``.

        Returns:
            List of enriched price dicts with territory_code, customer_price,
            proceeds, currency_code, price_point_id, start_date and end_date.
            A territory with a scheduled change has several entries.
        """
        result: list[dict] = []
        for entry in await self.list_iap_schedule_entries(iap_id):
            terr_a3, pp_id = entry["territory_code"], entry["price_point_id"]
            if known_amounts and pp_id in known_amounts:
                customer_price, proceeds = known_amounts[pp_id]
                result.append(entry | {
                    "customer_price": customer_price,
                    "proceeds": proceeds,
                    "currency_code": "",
                })
                continue

            # Fetch all price points for this territory via v2
            # and find the one matching our pp_num
            pp_url = (
                f"{self.base_v2}/inAppPurchases/{iap_id}/pricePoints"
                f"?filter[territory]={terr_a3}"
                f"&include=territory"
                f"&fields[inAppPurchasePricePoints]=customerPrice,proceeds,territory"
                f"&fields[territories]=currency"
                f"&limit=200"
            )

            # Paginate until we find our price point
            customer_price = 0.0
            proceeds = 0.0
            currency_code = ""
            found = False

            while pp_url and not found:
                pp_data = await self.client._get(pp_url)

                # Extract currency from included territories
                if not currency_code:
                    for inc in pp_data.get("included", []):
                        if inc.get("type") == "territories":
                            currency_code = inc.get("attributes", {}).get(
                                "currency", ""
                            )
                            break

                for pp in pp_data.get("data", []):
                    if pp["id"] == pp_id:
                        attrs = pp.get("attributes", {})
                        customer_price = float(
                            attrs.get("customerPrice", 0)
                        )
                        proceeds = float(attrs.get("proceeds", 0))
                        found = True
                        break

                pp_url = pp_data.get("links", {}).get("next")

            # No row for an unresolved price: a territory missing from the
            # result is left out of the apply's preserve padding and reset.
            if not found:
                raise ASCAPIError(502, {"errors": [{
                    "detail": IAP_PRICE_POINT_MISSING_DETAIL.format(territory=terr_a3),
                }]})

            result.append(entry | {
                "customer_price": customer_price,
                "proceeds": proceeds,
                "currency_code": currency_code,
            })

        return result

    async def list_iap_schedule_entries(self, iap_id: str) -> list[dict]:
        """The IAP's whole price schedule without amounts.

        Entries hold territory_code (alpha-3), price_point_id, start_date and end_date.

        Apple's ``?include=manualPrices`` parameter silently caps the
        included resources at ~10 entries — for IAPs with more manual
        prices we have to follow the ``relationships.manualPrices.related``
        link and paginate it explicitly.

        An IAP that has never been priced has no ``iapPriceSchedule`` at all
        and Apple 404s. That is "no prices yet", not an error, so it returns
        ``[]`` — otherwise a product created through the API could never be
        read or priced through it.
        """
        # 1. Fetch the parent schedule to get the manualPrices related link.
        try:
            schedule = await self.client._get(
                f"{self.base_v2}/inAppPurchases/{iap_id}/iapPriceSchedule"
            )
        except ASCAPIError as exc:
            if exc.status_code != 404:
                raise
            # Apple sends a byte-identical NOT_FOUND whether the IAP exists
            # without a schedule or does not exist at all — both name
            # 'inAppPurchasePriceSchedules' and echo the IAP id. Verified
            # live; do not try to tell them apart from the error body. Ask
            # about the IAP instead: it answers, so there is no schedule yet.
            await self.get_iap_detail(iap_id)
            return []
        try:
            manual_prices = schedule["data"]["relationships"]["manualPrices"]
            related = manual_prices["links"]["related"]
        except (KeyError, TypeError) as exc:
            raise _unreadable_iap_schedule() from exc
        if not related:
            raise _unreadable_iap_schedule()

        # 2. Paginate the related endpoint to collect every manual price.
        manual_items: list[dict] = []
        next_url = f"{related}?limit=200"
        while next_url:
            page = await self.client._get(next_url)
            try:
                manual_items.extend(page["data"])
            except (KeyError, TypeError) as exc:
                raise _unreadable_iap_schedule() from exc
            next_url = (page.get("links") or {}).get("next")

        # 3. Decode base64 ids → {t: territory_alpha3, p: price_point_num}
        entries: list[dict] = []
        for item in manual_items:
            try:
                pid = item["id"]
                padded = pid + "=" * (4 - len(pid) % 4)
                info = json.loads(base64.b64decode(padded))
                territory, point = info["t"], info["p"]
            except (ValueError, KeyError, TypeError) as exc:
                raise _unreadable_iap_schedule() from exc
            attributes = item.get("attributes") or {}
            entries.append({
                "territory_code": territory,
                "price_point_id": compute_price_point_id(iap_id, territory, point),
                "start_date": attributes.get("startDate"),
                "end_date": attributes.get("endDate"),
            })
        return entries

    # ------------------------------------------------------------------
    # Subscription Groups — create / update
    # ------------------------------------------------------------------

    async def create_subscription_group(
        self, app_id: str, reference_name: str
    ) -> dict:
        """``POST /v1/subscriptionGroups`` — create a subscription group."""
        body = {
            "data": {
                "type": "subscriptionGroups",
                "attributes": {"referenceName": reference_name},
                "relationships": {
                    "app": {"data": {"type": "apps", "id": app_id}},
                },
            }
        }
        return await self.client._post("/subscriptionGroups", json=body)

    async def update_subscription_group(
        self, group_id: str, reference_name: str
    ) -> dict:
        """``PATCH /v1/subscriptionGroups/{group_id}`` — rename a group."""
        body = {
            "data": {
                "type": "subscriptionGroups",
                "id": group_id,
                "attributes": {"referenceName": reference_name},
            }
        }
        return await self.client._patch(
            f"/subscriptionGroups/{group_id}", json=body
        )

    # ------------------------------------------------------------------
    # Subscription Group Localizations
    # ------------------------------------------------------------------

    async def list_subscription_group_localizations(
        self, group_id: str
    ) -> list[dict]:
        """``GET /v1/subscriptionGroups/{group_id}/subscriptionGroupLocalizations``"""
        return await self.client._get_all_pages(
            f"/subscriptionGroups/{group_id}/subscriptionGroupLocalizations",
            params={
                "fields[subscriptionGroupLocalizations]":
                    "locale,name,customAppName,state",
                "limit": 200,
            },
        )

    async def create_subscription_group_localization(
        self,
        group_id: str,
        locale: str,
        name: str,
        custom_app_name: str | None = None,
    ) -> dict:
        """``POST /v1/subscriptionGroupLocalizations``"""
        attributes: dict[str, str] = {"locale": locale, "name": name}
        if custom_app_name is not None:
            attributes["customAppName"] = custom_app_name
        body = {
            "data": {
                "type": "subscriptionGroupLocalizations",
                "attributes": attributes,
                "relationships": {
                    "subscriptionGroup": {
                        "data": {"type": "subscriptionGroups", "id": group_id},
                    },
                },
            }
        }
        return await self.client._post(
            "/subscriptionGroupLocalizations", json=body
        )

    async def update_subscription_group_localization(
        self,
        localization_id: str,
        name: str,
        custom_app_name: str | None = None,
    ) -> dict:
        """``PATCH /v1/subscriptionGroupLocalizations/{localization_id}``"""
        attributes: dict[str, str] = {"name": name}
        if custom_app_name is not None:
            attributes["customAppName"] = custom_app_name
        body = {
            "data": {
                "type": "subscriptionGroupLocalizations",
                "id": localization_id,
                "attributes": attributes,
            }
        }
        return await self.client._patch(
            f"/subscriptionGroupLocalizations/{localization_id}", json=body
        )

    async def delete_subscription_group_localization(
        self, localization_id: str
    ) -> None:
        """Delete a subscription group localization.

        ``DELETE /v1/subscriptionGroupLocalizations/{localization_id}``

        Apple allows deletion regardless of state (including ``REJECTED``).
        Recreate via ``create_subscription_group_localization`` to land
        the new row in ``PREPARE_FOR_SUBMISSION`` instead.
        """
        await self.client._delete(
            f"/subscriptionGroupLocalizations/{localization_id}"
        )

    # ------------------------------------------------------------------
    # Subscriptions — create / update
    # ------------------------------------------------------------------

    async def create_subscription(
        self,
        group_id: str,
        product_id: str,
        name: str,
        period: str,
        family_sharable: bool = False,
        available_in_all_territories: bool = True,
        group_level: int = 1,
        review_note: str | None = None,
    ) -> dict:
        """``POST /v1/subscriptions``

        ``period`` is one of ONE_WEEK, ONE_MONTH, TWO_MONTHS, THREE_MONTHS,
        SIX_MONTHS, ONE_YEAR. ``available_in_all_territories=False`` lets
        the caller set per-territory availability later via
        ``subscriptionAvailabilities``.
        """
        # ``availableInAllTerritories`` is NOT a valid attribute on the
        # ``subscriptions`` resource — Apple rejects POSTs that include it.
        # Per-territory availability is controlled via the separate
        # ``subscriptionAvailabilities`` resource (set after creation).
        attributes: dict[str, object] = {
            "name": name,
            "productId": product_id,
            "subscriptionPeriod": period,
            "familySharable": family_sharable,
            "groupLevel": group_level,
        }
        if review_note is not None:
            attributes["reviewNote"] = review_note
        body = {
            "data": {
                "type": "subscriptions",
                "attributes": attributes,
                "relationships": {
                    "group": {
                        "data": {"type": "subscriptionGroups", "id": group_id},
                    },
                },
            }
        }
        return await self.client._post("/subscriptions", json=body)

    async def create_subscription_availability(
        self,
        subscription_id: str,
        available_alpha3_codes: list[str],
        available_in_new_territories: bool = True,
    ) -> dict:
        """``POST /v1/subscriptionAvailabilities``

        Required follow-up to ``create_subscription`` — Apple ships new
        subs with **zero territories enabled**, which causes every
        ``subscriptionPrices`` POST to fail with the unhelpful generic
        message "An error occurred while processing the pricing
        information." Calling this immediately after create makes the
        sub available in the supplied territories.

        Args:
            subscription_id: ASC subscription id (the value returned by
                ``create_subscription``).
            available_alpha3_codes: Alpha-3 territory ids
                (use ``ALPHA2_TO_ALPHA3`` to convert from our DB).
            available_in_new_territories: When True, future App Store
                territories Apple adds are auto-included.
        """
        body = {
            "data": {
                "type": "subscriptionAvailabilities",
                "attributes": {
                    "availableInNewTerritories": available_in_new_territories,
                },
                "relationships": {
                    "subscription": {
                        "data": {
                            "type": "subscriptions", "id": subscription_id,
                        },
                    },
                    "availableTerritories": {
                        "data": [
                            {"type": "territories", "id": code}
                            for code in available_alpha3_codes
                        ],
                    },
                },
            }
        }
        return await self.client._post(
            "/subscriptionAvailabilities", json=body
        )

    async def list_subscription_availability(
        self, subscription_id: str
    ) -> list[str]:
        """Return alpha-3 territory ids the sub is currently available in.

        Reads ``/v1/subscriptionAvailabilities/{id}/availableTerritories``.
        The availability resource id matches the subscription id 1:1
        (Apple's convention — verified empirically).
        """
        pages = await self.client._get_all_pages(
            f"/subscriptionAvailabilities/{subscription_id}/availableTerritories",
        )
        return [
            t["id"]
            for t in pages
            if t.get("type") == "territories" and t.get("id")
        ]

    async def update_subscription_availability(
        self,
        subscription_id: str,
        available_alpha3_codes: list[str],
        available_in_new_territories: bool = True,
    ) -> dict:
        """``PATCH /v1/subscriptionAvailabilities/{id}``

        Replace the territory list on a sub's availability. Used by the
        clone-and-version-bump flow to "archive" the source sub by
        setting the territory list to ``[]`` — Apple keeps existing
        subscribers but stops new sign-ups, achieving the same end
        result as a soft-archive.
        """
        body = {
            "data": {
                "type": "subscriptionAvailabilities",
                "id": subscription_id,
                "attributes": {
                    "availableInNewTerritories": available_in_new_territories,
                },
                "relationships": {
                    "availableTerritories": {
                        "data": [
                            {"type": "territories", "id": code}
                            for code in available_alpha3_codes
                        ],
                    },
                },
            }
        }
        return await self.client._patch(
            f"/subscriptionAvailabilities/{subscription_id}", json=body,
        )

    async def get_subscription_detail(self, subscription_id: str) -> dict:
        """``GET /v1/subscriptions/{id}`` with full attributes for cloning.

        Returns Apple's ``subscriptions`` resource attributes including
        ``productId``, ``name``, ``subscriptionPeriod``, ``familySharable``,
        ``groupLevel``, ``reviewNote``, ``state``.
        """
        response = await self.client._get(
            f"/subscriptions/{subscription_id}",
            params={
                "fields[subscriptions]": (
                    "productId,name,state,subscriptionPeriod,"
                    "familySharable,groupLevel,reviewNote"
                ),
            },
        )
        return response.get("data", {})

    async def create_iap(
        self,
        app_id: str,
        product_id: str,
        name: str,
        iap_type: str,
        review_note: str | None = None,
        family_sharable: bool = False,
    ) -> dict:
        """``POST /v2/inAppPurchases`` — create a new IAP.

        ``iap_type`` is one of ``CONSUMABLE``, ``NON_CONSUMABLE``,
        ``NON_RENEWING_SUBSCRIPTION``. ``familySharable`` is only
        meaningful for non-consumables.
        """
        attributes: dict[str, object] = {
            "name": name,
            "productId": product_id,
            "inAppPurchaseType": iap_type,
        }
        if review_note is not None:
            attributes["reviewNote"] = review_note
        if iap_type == "NON_CONSUMABLE":
            attributes["familySharable"] = family_sharable

        body = {
            "data": {
                "type": "inAppPurchases",
                "attributes": attributes,
                "relationships": {
                    "app": {"data": {"type": "apps", "id": app_id}},
                },
            }
        }
        # IAP create is a v2-only endpoint
        response = await self.client._post(
            f"{self.base_v2}/inAppPurchases", json=body
        )
        return response.get("data", {})

    async def update_iap(
        self,
        iap_id: str,
        name: str | None = None,
        review_note: str | None = None,
        family_sharable: bool | None = None,
    ) -> dict:
        """``PATCH /v2/inAppPurchases/{iap_id}``

        ``productId`` and ``inAppPurchaseType`` are immutable per Apple once
        the IAP exists, and are intentionally absent from this method — the
        same rule :meth:`update_subscription` applies to ``productId`` and
        ``subscriptionPeriod``.
        """
        attributes: dict[str, object] = {}
        if name is not None:
            attributes["name"] = name
        if review_note is not None:
            attributes["reviewNote"] = review_note
        if family_sharable is not None:
            attributes["familySharable"] = family_sharable
        if not attributes:
            raise ASCRequestInvalidError(
                "No fields to update — pass at least one of name, "
                "review_note or family_sharable."
            )

        body = {
            "data": {
                "type": "inAppPurchases",
                "id": iap_id,
                "attributes": attributes,
            }
        }
        response = await self.client._patch(
            f"{self.base_v2}/inAppPurchases/{iap_id}", json=body
        )
        return response.get("data", {})

    async def delete_iap(self, iap_id: str) -> None:
        """``DELETE /v2/inAppPurchases/{iap_id}``

        State-dependent on Apple's side: an IAP that has been approved or has
        ever been purchasable will be refused. The error is surfaced verbatim
        rather than retried — there is no force-delete, and inventing one would
        mean deleting something a customer may already own.
        """
        await self.client._delete(f"{self.base_v2}/inAppPurchases/{iap_id}")

    async def delete_iap_localization(self, localization_id: str) -> None:
        """``DELETE /v1/inAppPurchaseLocalizations/{localization_id}``

        Unlike the IAP itself this is a v1 resource. Callers must first prove
        the localization belongs to the IAP via
        :meth:`assert_iap_localization` — deleting by bare child id is exactly
        the cross-parent IDOR shape fixed in ``9025647``.
        """
        await self.client._delete(
            f"/inAppPurchaseLocalizations/{localization_id}"
        )

    async def get_iap_detail(self, iap_id: str) -> dict:
        """``GET /v2/inAppPurchases/{id}`` — full IAP attributes for cloning."""
        response = await self.client._get(
            f"{self.base_v2}/inAppPurchases/{iap_id}"
            "?fields[inAppPurchases]=name,productId,inAppPurchaseType,"
            "state,reviewNote,familySharable"
        )
        return response.get("data", {})

    async def update_subscription(
        self,
        subscription_id: str,
        name: str | None = None,
        group_level: int | None = None,
        family_sharable: bool | None = None,
        review_note: str | None = None,
    ) -> dict:
        """``PATCH /v1/subscriptions/{subscription_id}``

        ``productId`` and ``subscriptionPeriod`` are immutable per Apple
        and intentionally absent from this method.
        """
        attributes: dict[str, object] = {}
        if name is not None:
            attributes["name"] = name
        if group_level is not None:
            attributes["groupLevel"] = group_level
        if family_sharable is not None:
            attributes["familySharable"] = family_sharable
        if review_note is not None:
            attributes["reviewNote"] = review_note
        if not attributes:
            raise ValueError(
                "update_subscription called with no fields to update"
            )
        body = {
            "data": {
                "type": "subscriptions",
                "id": subscription_id,
                "attributes": attributes,
            }
        }
        return await self.client._patch(
            f"/subscriptions/{subscription_id}", json=body
        )

    async def delete_subscription(self, subscription_id: str) -> None:
        """``DELETE /v1/subscriptions/{subscription_id}``

        Apple permits deletion only when the sub is in DRAFT state and
        has never been submitted for review. Used by the clone flow's
        cleanup mode to remove accidental version-bump shells.
        """
        await self.client._delete(f"/subscriptions/{subscription_id}")

    # ------------------------------------------------------------------
    # Introductory Offers
    # ------------------------------------------------------------------

    async def list_subscription_introductory_offers(
        self, subscription_id: str
    ) -> list[dict]:
        """``GET /v1/subscriptions/{subscription_id}/introductoryOffers``

        Returns the raw JSON:API list of every page. Callers shape it via
        the accompanying ``included`` block (territory + price point).
        """
        response = await self.client._get(
            f"/subscriptions/{subscription_id}/introductoryOffers",
            params={
                "include": "territory,subscriptionPricePoint",
                # JSON:API drops a relationship that ``fields`` does not name.
                "fields[subscriptionIntroductoryOffers]":
                    "startDate,endDate,duration,offerMode,numberOfPeriods,"
                    "targetSubscriptionPlanType,territory,subscriptionPricePoint",
                "limit": 200,
            },
        )
        offers, included = await self._all_pages(response)
        return [{"resource": item, "included": included} for item in offers]

    async def create_subscription_introductory_offer(
        self,
        subscription_id: str,
        offer_mode: str,
        duration: str,
        number_of_periods: int,
        territory_id: str,
        price_point_id: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict:
        """``POST /v1/subscriptionIntroductoryOffers``

        ``territory_id`` is Apple's alpha-3 territory code (e.g. ``USA``).
        Caller is responsible for converting from our alpha-2 storage
        codes via ``ALPHA2_TO_ALPHA3``. Apple's schema lets it be left out but
        does not say what that means, so an offer always names its territory.
        """
        attributes: dict[str, object] = {
            "offerMode": offer_mode,
            "duration": duration,
            "numberOfPeriods": number_of_periods,
        }
        if start_date is not None:
            attributes["startDate"] = start_date
        if end_date is not None:
            attributes["endDate"] = end_date

        relationships: dict[str, dict] = {
            "subscription": {
                "data": {"type": "subscriptions", "id": subscription_id},
            },
            "territory": {
                "data": {"type": "territories", "id": territory_id},
            },
        }
        if price_point_id is not None:
            relationships["subscriptionPricePoint"] = {
                "data": {
                    "type": "subscriptionPricePoints",
                    "id": price_point_id,
                },
            }

        body = {
            "data": {
                "type": "subscriptionIntroductoryOffers",
                "attributes": attributes,
                "relationships": relationships,
            }
        }
        return await self.client._post(
            "/subscriptionIntroductoryOffers", json=body
        )

    async def delete_subscription_introductory_offer(
        self, offer_id: str
    ) -> None:
        """``DELETE /v1/subscriptionIntroductoryOffers/{offer_id}``"""
        await self.client._delete(
            f"/subscriptionIntroductoryOffers/{offer_id}"
        )
