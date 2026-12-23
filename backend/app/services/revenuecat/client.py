"""Async client for the RevenueCat v2 Developer REST API.

Only the endpoints needed for product/entitlement/offering/package
read+write are wrapped here. Paths, bodies and response shapes follow the
published OpenAPI documents
(https://www.revenuecat.com/docs/redocusaurus/openapi-v2-<name>.yaml).

Mirrors the rate-limit / token-refresh / pagination patterns from
:class:`app.services.asc.client.ASCClient`.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from typing import TYPE_CHECKING, Any

import httpx
from cryptography.fernet import InvalidToken

from app.services.revenuecat.errors import (
    RevenueCatAPIError,
    RevenueCatKeyUnreadableError,
    RevenueCatRateLimitError,
    RevenueCatResponseError,
)
from app.services.retry_after import (
    MAX_RATE_LIMIT_WAIT_SECONDS,
    rate_limited_detail,
    retry_after_seconds,
)

if TYPE_CHECKING:
    from app.models.revenuecat_credential import RevenueCatCredential

logger = logging.getLogger(__name__)

_MAX_RETRIES = 6
_BACKOFF_BASE = 1.0
_MIN_REQUEST_INTERVAL = 0.15
_PAGE_LIMIT = 50
# The product applies to every SDK version; the other values are for Google only.
_ELIGIBLE_FOR_ALL = "all"
# httpx refuses any other key with an error that quotes the whole header, key included.
_SENDABLE_KEY = re.compile(r"[!-~]+")


class RevenueCatClient:
    """Async wrapper around RevenueCat v2 Developer API."""

    BASE_URL = "https://api.revenuecat.com/v2"

    def __init__(self, secret_key: str, project_id: str):
        self.secret_key = secret_key
        self.project_id = project_id
        self._client: httpx.AsyncClient | None = None
        self._rate_lock = asyncio.Lock()
        self._last_request_at: float = 0.0
        self._backoff_until: float = 0.0

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.BASE_URL,
                headers={
                    "Authorization": f"Bearer {self.secret_key}",
                    "Content-Type": "application/json",
                    "Accept": "application/json",
                },
                timeout=30.0,
            )
        return self._client

    async def _throttle(self) -> None:
        async with self._rate_lock:
            now = time.time()
            if now < self._backoff_until:
                self._raise_if_too_long(self._backoff_until - now)
                await asyncio.sleep(self._backoff_until - now)
            elapsed = time.time() - self._last_request_at
            if elapsed < _MIN_REQUEST_INTERVAL:
                await asyncio.sleep(_MIN_REQUEST_INTERVAL - elapsed)
            self._last_request_at = time.time()

    @staticmethod
    def _raise_if_too_long(wait: float) -> None:
        if wait > MAX_RATE_LIMIT_WAIT_SECONDS:
            raise RevenueCatRateLimitError({"message": rate_limited_detail(wait)}, retry_after=wait)

    async def _request(
        self, method: str, path: str, **kwargs: Any
    ) -> dict:
        client = await self._get_client()
        for attempt in range(_MAX_RETRIES):
            await self._throttle()
            try:
                response = await client.request(method, path, **kwargs)
            except httpx.HTTPError as exc:
                logger.warning("RevenueCat %s %s unreachable: %r", method, path, exc)
                raise RevenueCatResponseError(
                    f"no answer ({type(exc).__name__})", status_code=504,
                ) from exc

            if response.status_code == 429:
                retry_after = retry_after_seconds(response, _BACKOFF_BASE * (2 ** attempt))
                self._backoff_until = max(self._backoff_until, time.time() + retry_after)
                logger.warning(
                    "RevenueCat rate limited, backing off %.1fs (attempt %d/%d)",
                    retry_after, attempt + 1, _MAX_RETRIES,
                )
                self._raise_if_too_long(retry_after)
                await asyncio.sleep(retry_after)
                continue

            if not response.is_success:
                try:
                    body = response.json()
                except Exception:
                    body = response.text or ""
                error = RevenueCatAPIError(response.status_code, body)
                logger.warning(
                    "RevenueCat %s %s answered %d: %s",
                    method, path, error.status_code, error.message,
                )
                raise error

            if response.status_code == 204 or not response.content:
                return {}
            try:
                answer = response.json()
            except ValueError as exc:
                raise RevenueCatResponseError("the answer is not JSON") from exc
            if not isinstance(answer, dict):
                raise RevenueCatResponseError("the answer is not an object")
            return answer

        try:
            body = response.json()  # type: ignore[possibly-undefined]
        except Exception:
            body = ""
        raise RevenueCatRateLimitError(body, retry_after=0)

    async def _get(self, path: str, params: dict | None = None) -> dict:
        return await self._request("GET", path, params=params)

    async def _post(self, path: str, json: dict | None = None) -> dict:
        return await self._request("POST", path, json=json)

    async def _delete(self, path: str) -> dict:
        return await self._request("DELETE", path)

    async def _list_all(
        self, path: str, params: dict | None = None,
    ) -> list[dict]:
        query = {"limit": _PAGE_LIMIT, **(params or {})}
        items = await self._read_pages(await self._get(path, params=query), query)
        return [
            {**item, "is_archived": item["state"] == "inactive"}
            if "state" in item else item
            for item in map(self._require_id, items)
        ]

    @staticmethod
    def _require_id(entity: dict) -> dict:
        if not entity.get("id"):
            raise RevenueCatResponseError("an answer came without its id")
        return entity

    async def _read_pages(self, page: dict, query: dict[str, Any]) -> list[dict]:
        """Items of a RevenueCat list object and of every page after it."""
        items: list[dict] = []
        seen: set[str] = set()
        while True:
            page_items = page.get("items")
            if not isinstance(page_items, list) or not all(
                isinstance(item, dict) for item in page_items
            ):
                raise RevenueCatResponseError("a list came without its items")
            items.extend(page_items)
            if not page.get("next_page"):
                return items
            url = self._next_page_url(page["next_page"], query)
            if url in seen:
                raise RevenueCatResponseError("a list repeats the same page")
            seen.add(url)
            page = await self._get(url)

    def _next_page_url(self, next_page: Any, query: dict[str, Any]) -> str:
        base = httpx.URL(self.BASE_URL)
        try:
            url = base.join(next_page)
        except (httpx.InvalidURL, TypeError) as exc:
            raise RevenueCatResponseError("a list has an invalid next page") from exc
        # Every request carries the secret key, so a next page may only point at RevenueCat.
        if (url.scheme, url.netloc) != (base.scheme, base.netloc):
            raise RevenueCatResponseError("a list has its next page on another host")
        # The documented next_page carries only the cursor: without ``expand`` and the
        # filters, later pages would hold other items than the first.
        return str(httpx.URL(url, params={**query, **url.params}))

    async def _with_products(self, holder: dict) -> dict:
        """Turn the expanded ``products`` list object into a plain list of products.

        ``None`` means RevenueCat sent no products field, which is not the same as
        an empty list: a caller about to write must not read it as "carries nothing".
        """
        page = holder.get("products")
        if page is None:
            return {**holder, "products": None}
        if not isinstance(page, dict):
            raise RevenueCatResponseError("a products field is not a list object")
        items = await self._read_pages(page, {"limit": _PAGE_LIMIT})
        return {**holder, "products": [self._plain_product(item) for item in items]}

    @staticmethod
    def _plain_product(item: dict) -> dict:
        # An entitlement lists products; a package lists {product, eligibility_criteria}.
        product = item.get("product", item)
        if not isinstance(product, dict) or not product.get("id"):
            raise RevenueCatResponseError("a product came without its id")
        if product is item:
            return product
        return {**product, "eligibility_criteria": item.get("eligibility_criteria")}

    # ------------------------------------------------------------------
    # Project / App
    # ------------------------------------------------------------------

    async def list_apps(self) -> list[dict]:
        return await self._list_all(f"/projects/{self.project_id}/apps")

    # ------------------------------------------------------------------
    # Products
    # ------------------------------------------------------------------

    async def list_products(
        self,
        app_id: str | None = None,
        store_identifier: str | None = None,
    ) -> list[dict]:
        params: dict[str, Any] = {}
        if app_id:
            params["app_id"] = app_id
        products = await self._list_all(
            f"/projects/{self.project_id}/products", params=params or None,
        )
        if store_identifier:
            return [
                p for p in products if p.get("store_identifier") == store_identifier
            ]
        return products

    async def create_product(
        self,
        store_identifier: str,
        app_id: str,
        product_type: str = "subscription",
        display_name: str | None = None,
    ) -> dict:
        """``POST /projects/{p}/products`` — create a product mirror.

        ``product_type`` is one of ``subscription``, ``consumable``,
        ``non_consumable``, ``non_renewing_subscription``. RevenueCat accepts a
        subscription duration for test store products only, so none is sent.
        """
        body: dict[str, Any] = {
            "store_identifier": store_identifier,
            "app_id": app_id,
            "type": product_type,
        }
        if display_name is not None:
            body["display_name"] = display_name
        return self._require_id(await self._post(
            f"/projects/{self.project_id}/products", json=body,
        ))

    async def archive_product(self, product_id: str) -> dict:
        return await self._post(
            f"/projects/{self.project_id}/products/{product_id}/actions/archive",
        )

    # ------------------------------------------------------------------
    # Entitlements
    # ------------------------------------------------------------------

    async def list_entitlements(self) -> list[dict]:
        entitlements = await self._list_all(
            f"/projects/{self.project_id}/entitlements",
            params={"expand": "items.product"},
        )
        return [await self._with_products(ent) for ent in entitlements]

    async def get_entitlement(self, entitlement_id: str) -> dict:
        return await self._with_products(await self._get(
            f"/projects/{self.project_id}/entitlements/{entitlement_id}",
            params={"expand": "product"},
        ))

    async def create_entitlement(
        self, lookup_key: str, display_name: str,
    ) -> dict:
        return await self._post(
            f"/projects/{self.project_id}/entitlements",
            json={
                "lookup_key": lookup_key,
                "display_name": display_name,
            },
        )

    async def update_entitlement(
        self, entitlement_id: str, display_name: str,
    ) -> dict:
        return await self._post(
            f"/projects/{self.project_id}/entitlements/{entitlement_id}",
            json={"display_name": display_name},
        )

    async def archive_entitlement(self, entitlement_id: str) -> dict:
        return await self._post(
            f"/projects/{self.project_id}/entitlements/"
            f"{entitlement_id}/actions/archive",
        )

    async def attach_products_to_entitlement(
        self, entitlement_id: str, product_ids: list[str],
    ) -> dict:
        return await self._post(
            f"/projects/{self.project_id}/entitlements/"
            f"{entitlement_id}/actions/attach_products",
            json={"product_ids": product_ids},
        )

    async def detach_products_from_entitlement(
        self, entitlement_id: str, product_ids: list[str],
    ) -> dict:
        return await self._post(
            f"/projects/{self.project_id}/entitlements/"
            f"{entitlement_id}/actions/detach_products",
            json={"product_ids": product_ids},
        )

    # ------------------------------------------------------------------
    # Offerings
    # ------------------------------------------------------------------

    async def list_offerings(self) -> list[dict]:
        return await self._list_all(
            f"/projects/{self.project_id}/offerings",
            params={"expand": "items.package"},
        )

    async def get_offering(self, offering_id: str) -> dict:
        return await self._get(
            f"/projects/{self.project_id}/offerings/{offering_id}",
        )

    async def create_offering(
        self,
        lookup_key: str,
        display_name: str,
        is_current: bool = False,
        metadata: dict | None = None,
    ) -> dict:
        body: dict[str, Any] = {
            "lookup_key": lookup_key,
            "display_name": display_name,
        }
        if metadata:
            body["metadata"] = metadata
        offering = self._require_id(await self._post(
            f"/projects/{self.project_id}/offerings", json=body,
        ))
        if not is_current:
            return offering
        # RevenueCat takes ``is_current`` only on update. The offering exists by now, so
        # a refusal is reported in the result: raising would invite a second create.
        try:
            return await self.update_offering(offering["id"], is_current=True)
        except RevenueCatAPIError as exc:
            logger.warning(
                "RevenueCat offering %s created but not made current: %s",
                offering["id"], exc,
            )
            return {**offering, "make_current_error": str(exc)}

    async def update_offering(
        self,
        offering_id: str,
        display_name: str | None = None,
        is_current: bool | None = None,
        metadata: dict | None = None,
    ) -> dict:
        body: dict[str, Any] = {}
        if display_name is not None:
            body["display_name"] = display_name
        if is_current is not None:
            body["is_current"] = is_current
        if metadata is not None:
            body["metadata"] = metadata
        return await self._post(
            f"/projects/{self.project_id}/offerings/{offering_id}", json=body,
        )

    async def archive_offering(self, offering_id: str) -> dict:
        return await self._post(
            f"/projects/{self.project_id}/offerings/"
            f"{offering_id}/actions/archive",
        )

    # ------------------------------------------------------------------
    # Packages
    #
    # RevenueCat addresses an existing package by its id alone; ``offering_id``
    # stays in the signatures for the routes and tools that already pass it.
    # ------------------------------------------------------------------

    async def list_packages(self, offering_id: str) -> list[dict]:
        packages = await self._list_all(
            f"/projects/{self.project_id}/offerings/{offering_id}/packages",
            params={"expand": "items.product"},
        )
        return [await self._with_products(pkg) for pkg in packages]

    async def create_package(
        self,
        offering_id: str,
        lookup_key: str,
        display_name: str,
        position: int | None = None,
    ) -> dict:
        body: dict[str, Any] = {
            "lookup_key": lookup_key,
            "display_name": display_name,
        }
        if position is not None:
            body["position"] = position
        return await self._post(
            f"/projects/{self.project_id}/offerings/{offering_id}/packages",
            json=body,
        )

    async def delete_package(
        self, offering_id: str, package_id: str,
    ) -> None:
        await self._delete(
            f"/projects/{self.project_id}/packages/{package_id}",
        )

    async def attach_products_to_package(
        self,
        offering_id: str,
        package_id: str,
        product_ids: list[str],
    ) -> dict:
        return await self._post(
            f"/projects/{self.project_id}/packages/"
            f"{package_id}/actions/attach_products",
            json={
                "products": [
                    {"product_id": pid, "eligibility_criteria": _ELIGIBLE_FOR_ALL}
                    for pid in product_ids
                ],
            },
        )

    async def detach_products_from_package(
        self,
        offering_id: str,
        package_id: str,
        product_ids: list[str],
    ) -> dict:
        return await self._post(
            f"/projects/{self.project_id}/packages/"
            f"{package_id}/actions/detach_products",
            json={"product_ids": product_ids},
        )

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()
        self._client = None

    async def __aenter__(self) -> RevenueCatClient:
        await self._get_client()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:  # noqa: ANN001
        await self.close()

    @classmethod
    def from_credential(
        cls, credential: RevenueCatCredential,
    ) -> RevenueCatClient:
        from app.core.security import decrypt_value

        try:
            secret = decrypt_value(credential.secret_key_encrypted)
        except InvalidToken as exc:
            raise RevenueCatKeyUnreadableError from exc
        if not _SENDABLE_KEY.fullmatch(secret):
            raise RevenueCatKeyUnreadableError
        return cls(secret_key=secret, project_id=credential.project_id)
