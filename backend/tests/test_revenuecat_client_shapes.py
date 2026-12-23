"""Bug 062: the RevenueCat client against a server that follows the published v2 document.

The server answers 404 for a path or method the document does not have, and 400 for a query
parameter, an ``expand`` value or a body field it does not have.
"""

from __future__ import annotations

import json
import re
from functools import partial
from typing import Any

import httpx
import pytest

from app.api.v1.clone import _IAP_TYPE_TO_RC
from app.services.revenuecat import client as client_module
from app.services.revenuecat.client import RevenueCatClient
from app.services.retry_after import retry_after_seconds
from app.services.revenuecat.errors import RevenueCatAPIError, RevenueCatRateLimitError
from app.services.revenuecat.swap import RevenueCatProductSwap

API_HOST = "api.revenuecat.com"
IOS_APP = "app_ios"
PLAY_APP = "app_play"
OLD_STORE_ID = "com.app.old"
NEW_STORE_ID = "com.app.new"
PRODUCT_TYPES = {
    "subscription", "one_time", "consumable", "non_consumable", "non_renewing_subscription",
}
ELIGIBILITY = {"all", "google_sdk_lt_6", "google_sdk_ge_6"}
PAGING = {"limit", "starting_after"}


class _Refused(Exception):
    def __init__(self, status: int, message: str) -> None:
        self.status = status
        self.message = message


def _product(product_id: str, store_identifier: str, app_id: str = IOS_APP) -> dict[str, Any]:
    return {
        "object": "product", "id": product_id, "store_identifier": store_identifier,
        "app_id": app_id, "type": "subscription", "state": "active", "display_name": None,
    }


class _RevenueCat:
    def __init__(self, page_size: int = 100) -> None:
        self.page_size = page_size
        self.products = [_product("prod_old", OLD_STORE_ID)]
        self.entitlements: dict[str, list[str]] = {"ent_pro": ["prod_old"]}
        self.offerings: dict[str, list[str]] = {"off_main": ["pkg_month"]}
        self.packages: dict[str, list[str]] = {"pkg_month": ["prod_old"]}
        self.archived: set[str] = set()
        self.current_offering: str | None = None
        self.refused_paths: set[str] = set()
        self.silent_paths: set[str] = set()
        self.without_products: set[str] = set()
        self.next_page: str | None = None
        self.page_host = ""
        self.created_answer: httpx.Response | None = None
        self.hosts: list[str] = []
        self.writes: list[tuple[str, str, Any]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.hosts.append(request.url.host)
        if request.url.host != API_HOST or request.url.scheme != "https":
            return httpx.Response(200, json={"object": "list", "items": [], "next_page": None})
        body = json.loads(request.content) if request.content else None
        try:
            prefix = "/v2/projects/proj1/"
            if not request.url.path.startswith(prefix):
                raise _Refused(404, f"no endpoint {request.url.path}")
            path = request.url.path.removeprefix(prefix)
            if path in self.refused_paths:
                raise _Refused(500, "server error")
            if path in self.silent_paths:
                raise httpx.ReadTimeout("no answer", request=request)
            answer = self._route(request.method, path, dict(request.url.params), body)
        except _Refused as exc:
            return httpx.Response(
                exc.status, json={"object": "error", "message": exc.message, "retryable": False},
            )
        if request.method != "GET":
            self.writes.append((request.method, path, body))
            if path == "products" and self.created_answer is not None:
                return self.created_answer
        return httpx.Response(200, json=answer)

    def _route(self, method: str, path: str, query: dict[str, str], body: Any) -> dict:
        for route_method, pattern, handler in (
            ("GET", r"products", self._list_products),
            ("POST", r"products", self._create_product),
            ("GET", r"entitlements", self._list_entitlements),
            ("GET", r"entitlements/(\w+)", self._get_entitlement),
            ("POST", r"entitlements/(\w+)", self._update_entitlement),
            ("GET", r"entitlements/(\w+)/products", self._entitlement_products),
            ("POST", r"entitlements/(\w+)/actions/(attach|detach)_products", self._entitle),
            ("GET", r"offerings", self._list_offerings),
            ("POST", r"offerings", self._create_offering),
            ("POST", r"offerings/(\w+)", self._update_offering),
            ("GET", r"offerings/(\w+)/packages", self._list_packages),
            ("GET", r"packages/(\w+)/products", self._package_products),
            ("DELETE", r"packages/(\w+)", self._delete_package),
            ("POST", r"packages/(\w+)/actions/attach_products", self._attach_to_package),
            ("POST", r"packages/(\w+)/actions/detach_products", self._detach_from_package),
        ):
            match = re.fullmatch(pattern, path)
            if match and method == route_method:
                return handler(*match.groups(), query if method == "GET" else body)
        raise _Refused(404, f"no endpoint {method} {path}")

    @staticmethod
    def _allow(given: dict | None, allowed: set[str], required: set[str] = frozenset()) -> None:
        unknown, missing = set(given or {}) - allowed, required - set(given or {})
        if unknown or missing:
            raise _Refused(400, f"unknown {sorted(unknown)} missing {sorted(missing)}")

    def _expands(self, query: dict, value: str) -> bool:
        if query.get("expand", value) != value:
            raise _Refused(400, f"cannot expand {query['expand']}")
        return "expand" in query

    def _page(self, path: str, items: list[dict], query: dict, id_of=lambda i: i["id"]) -> dict:
        ids = [id_of(i) for i in items]
        start = ids.index(query["starting_after"]) + 1 if "starting_after" in query else 0
        size = min(int(query.get("limit", 20)), self.page_size)
        page = items[start:start + size]
        url = f"/v2/projects/proj1/{path}"
        more = start + size < len(items)
        next_page = f"{self.page_host}{url}?starting_after={id_of(page[-1])}" if more else None
        return {"object": "list", "items": page, "next_page": self.next_page or next_page, "url": url}

    def _by_id(self, product_id: str) -> dict:
        for product in self.products:
            if product["id"] == product_id:
                return product
        raise _Refused(404, f"no product {product_id}")

    def _list_products(self, query: dict) -> dict:
        self._allow(query, PAGING | {"app_id", "expand"})
        app_id = query.get("app_id")
        return self._page(
            "products", [p for p in self.products if app_id in (None, p["app_id"])], query,
        )

    def _create_product(self, body: dict) -> dict:
        self._allow(
            body, {"store_identifier", "app_id", "type", "display_name", "subscription"},
            {"store_identifier", "app_id", "type"},
        )
        if body["type"] not in PRODUCT_TYPES or "subscription" in body:
            raise _Refused(400, "type unknown, or a duration outside the test store")
        name = body.get("display_name")
        if name and any((p["app_id"], p["display_name"]) == (body["app_id"], name) for p in self.products):
            raise _Refused(409, "display_name must be unique within an app")
        created = _product("prod_new", body["store_identifier"], body["app_id"]) | {"display_name": name}
        self.products.append(created)
        return created

    def _entitlement(self, ent_id: str, expand: bool) -> dict:
        if ent_id not in self.entitlements:
            raise _Refused(404, f"no entitlement {ent_id}")
        entity = {
            "object": "entitlement", "id": ent_id, "lookup_key": ent_id,
            "state": "inactive" if ent_id in self.archived else "active",
        }
        if expand and ent_id not in self.without_products:
            entity["products"] = self._entitlement_products(ent_id, {})
        return entity

    def _entitlement_products(self, ent_id: str, query: dict) -> dict:
        self._allow(query, PAGING)
        items = [self._by_id(p) for p in self.entitlements[ent_id]]
        return self._page(f"entitlements/{ent_id}/products", items, query)

    def _list_entitlements(self, query: dict) -> dict:
        self._allow(query, PAGING | {"expand"})
        expand = self._expands(query, "items.product")
        return self._page(
            "entitlements", [self._entitlement(e, expand) for e in self.entitlements], query,
        )

    def _get_entitlement(self, ent_id: str, query: dict) -> dict:
        self._allow(query, {"expand"})
        return self._entitlement(ent_id, self._expands(query, "product"))

    def _update_entitlement(self, ent_id: str, body: dict) -> dict:
        self._allow(body, {"display_name"}, {"display_name"})
        return self._entitlement(ent_id, expand=False)

    def _entitle(self, ent_id: str, action: str, body: dict) -> dict:
        self._allow(body, {"product_ids"}, {"product_ids"})
        for product_id in body["product_ids"]:
            getattr(self.entitlements[ent_id], {"attach": "append", "detach": "remove"}[action])(product_id)
        return self._entitlement(ent_id, expand=False)

    def _offering(self, off_id: str) -> dict:
        if off_id not in self.offerings:
            raise _Refused(404, f"no offering {off_id}")
        return {
            "object": "offering", "id": off_id, "lookup_key": off_id, "state": "active",
            "is_current": off_id == self.current_offering,
        }

    def _list_offerings(self, query: dict) -> dict:
        self._allow(query, PAGING | {"expand"})
        self._expands(query, "items.package")
        return self._page("offerings", [self._offering(o) for o in self.offerings], query)

    def _create_offering(self, body: dict) -> dict:
        self._allow(body, {"lookup_key", "display_name", "metadata"}, {"lookup_key", "display_name"})
        self.offerings["off_new"] = []
        return self._offering("off_new")

    def _update_offering(self, off_id: str, body: dict) -> dict:
        self._allow(body, {"display_name", "is_current", "metadata"})
        if body.get("is_current"):
            self.current_offering = off_id
        return self._offering(off_id)

    def _package_products(self, pkg_id: str, query: dict) -> dict:
        self._allow(query, PAGING)
        items = [
            {"product": self._by_id(p), "eligibility_criteria": "all"} for p in self.packages[pkg_id]
        ]
        return self._page(f"packages/{pkg_id}/products", items, query, lambda i: i["product"]["id"])

    def _package(self, pkg_id: str, expand: bool = False) -> dict:
        if pkg_id not in self.packages:
            raise _Refused(404, f"no package {pkg_id}")
        entity = {"object": "package", "id": pkg_id, "lookup_key": pkg_id, "position": 1}
        if expand and pkg_id not in self.without_products:
            entity["products"] = self._package_products(pkg_id, {})
        return entity

    def _list_packages(self, off_id: str, query: dict) -> dict:
        self._allow(query, PAGING | {"expand"})
        expand = self._expands(query, "items.product")
        packages = [self._package(p, expand) for p in self.offerings[off_id]]
        return self._page(f"offerings/{off_id}/packages", packages, query)

    def _delete_package(self, pkg_id: str, _body: None) -> dict:
        self._package(pkg_id)
        del self.packages[pkg_id]
        return {"object": "package", "id": pkg_id, "deleted_at": 1}

    def _attach_to_package(self, pkg_id: str, body: dict) -> dict:
        self._allow(body, {"products"}, {"products"})
        package = self._package(pkg_id)
        for association in body["products"]:
            fields = {"product_id", "eligibility_criteria"}
            self._allow(association, fields, fields)
            if association["eligibility_criteria"] not in ELIGIBILITY:
                raise _Refused(400, "eligibility_criteria")
            self.packages[pkg_id].append(association["product_id"])
        return package

    def _detach_from_package(self, pkg_id: str, body: dict) -> dict:
        self._allow(body, {"product_ids"}, {"product_ids"})
        package = self._package(pkg_id)
        for product_id in body["product_ids"]:
            self.packages[pkg_id].remove(product_id)
        return package


@pytest.fixture
def connect(monkeypatch):
    def _connect(server: _RevenueCat) -> RevenueCatClient:
        monkeypatch.setattr(client_module, "_MIN_REQUEST_INTERVAL", 0)
        monkeypatch.setattr(
            httpx, "AsyncClient",
            partial(httpx.AsyncClient, transport=httpx.MockTransport(server)),
        )
        return RevenueCatClient("sk_test", "proj1")

    return _connect


def _ids(entities: list[dict]) -> list[str]:
    return [e["id"] for e in entities]


@pytest.mark.parametrize("page_host", ["", f"https://{API_HOST}"], ids=["relative", "absolute"])
async def test_every_page_of_a_list_is_read(connect, page_host):
    server = _RevenueCat(page_size=2)
    server.page_host = page_host
    server.products = [_product(f"prod{n}", f"com.app.{n}") for n in range(5)]
    server.products.insert(3, _product("prod_play", "com.app.play", PLAY_APP))

    products = await connect(server).list_products(app_id=IOS_APP)

    assert _ids(products) == [f"prod{n}" for n in range(5)]


@pytest.mark.parametrize(
    "next_page", ["https://evil.example/v2/projects/proj1/products", "//evil.example/v2", "http://api.revenuecat.com/v2"],
)
async def test_the_key_is_sent_only_to_revenuecat(connect, next_page):
    server = _RevenueCat()
    server.next_page = next_page

    with pytest.raises(RevenueCatAPIError):
        await connect(server).list_products()

    assert server.hosts == [API_HOST]


@pytest.mark.parametrize(
    ("header", "delay"),
    [("7", 7.0), ("Wed, 23 Dec 2026 12:00:00 GMT", 2.0)],
    ids=["seconds", "http-date"],
)
def test_the_wait_after_a_429(header, delay):
    answer = httpx.Response(429, headers={"Retry-After": header})

    assert retry_after_seconds(answer, default=2.0) == delay


async def test_a_long_rate_limit_fails_at_once_and_stops_the_next_request_too(connect):
    asked: list[httpx.Request] = []

    def limited(request: httpx.Request) -> httpx.Response:
        asked.append(request)
        return httpx.Response(429, headers={"Retry-After": "3600"})

    client = connect(limited)
    for _ in range(2):
        with pytest.raises(RevenueCatRateLimitError, match="RevenueCat: Too many requests.*60 minutes"):
            await client.list_apps()
    assert len(asked) == 1


async def test_holders_expose_their_products_as_a_plain_list(connect):
    server = _RevenueCat(page_size=2)
    server.products = [_product(f"prod{n}", f"com.app.{n}") for n in range(5)]
    all_ids = _ids(server.products)
    server.entitlements = {"ent_a": [], "ent_b": [], "ent_pro": all_ids}
    server.archived = {"ent_a"}
    server.packages["pkg_month"] = all_ids
    client = connect(server)

    entitlements = await client.list_entitlements()
    entitlement = await client.get_entitlement("ent_pro")
    [package] = await client.list_packages("off_main")

    assert [_ids(e["products"]) for e in entitlements] == [[], [], all_ids]
    assert [e["is_archived"] for e in entitlements] == [True, False, False]
    assert _ids(entitlement["products"]) == all_ids
    assert _ids(package["products"]) == all_ids
    assert {p["eligibility_criteria"] for p in package["products"]} == {"all"}


async def test_package_writes(connect):
    server = _RevenueCat()
    server.products.append(_product("prod_new", NEW_STORE_ID))
    client = connect(server)

    await client.attach_products_to_package("off_main", "pkg_month", ["prod_new"])
    assert server.packages["pkg_month"] == ["prod_old", "prod_new"]
    await client.detach_products_from_package("off_main", "pkg_month", ["prod_old"])
    assert server.packages["pkg_month"] == ["prod_new"]
    await client.delete_package("off_main", "pkg_month")
    assert server.packages == {}


async def test_updates(connect):
    server = _RevenueCat()
    client = connect(server)

    await client.update_entitlement("ent_pro", "Pro")
    await client.update_offering("off_main", is_current=True)

    assert server.writes == [
        ("POST", "entitlements/ent_pro", {"display_name": "Pro"}),
        ("POST", "offerings/off_main", {"is_current": True}),
    ]


async def test_a_new_offering_is_made_current_by_a_second_call(connect):
    server = _RevenueCat()

    offering = await connect(server).create_offering("new", "New", is_current=True)

    assert offering["id"] == server.current_offering == "off_new"
    assert offering["is_current"] is True


async def test_an_offering_that_could_not_be_made_current_is_still_reported(connect):
    server = _RevenueCat()
    server.refused_paths = {"offerings/off_new"}

    offering = await connect(server).create_offering("new", "New", is_current=True)

    assert offering["id"] == "off_new"
    assert offering["is_current"] is False
    assert "server error" in offering["make_current_error"]


async def test_a_product_is_found_by_its_store_id(connect):
    server = _RevenueCat()
    server.products.append(_product("prod_other", "com.app.other"))

    found = await connect(server).list_products(store_identifier=OLD_STORE_ID)

    assert _ids(found) == ["prod_old"]


async def test_a_non_renewing_product_is_created(connect):
    server = _RevenueCat()

    await connect(server).create_product(
        NEW_STORE_ID, IOS_APP, _IAP_TYPE_TO_RC["NON_RENEWING_SUBSCRIPTION"],
    )

    assert server.writes[0][2]["type"] == "non_renewing_subscription"


async def test_a_full_swap(connect):
    server = _RevenueCat(page_size=1)
    server.products.append(_product("prod_play", OLD_STORE_ID, PLAY_APP))
    server.entitlements = {"ent_pro": ["prod_play", "prod_old"], "ent_play": ["prod_play"]}
    server.offerings = {"off_main": ["pkg_year", "pkg_month"], "off_play": ["pkg_play"]}
    server.packages = {
        "pkg_year": [], "pkg_month": ["prod_play", "prod_old"], "pkg_play": ["prod_play"],
    }

    result = await RevenueCatProductSwap(connect(server), IOS_APP).swap(
        OLD_STORE_ID, NEW_STORE_ID, new_product_approved=True,
    )

    assert result["errors"] == []
    assert server.entitlements == {
        "ent_pro": ["prod_play", "prod_old", "prod_new"], "ent_play": ["prod_play"],
    }
    assert server.packages == {
        "pkg_year": [], "pkg_month": ["prod_play", "prod_new"], "pkg_play": ["prod_play"],
    }
    assert [path for _, path, _ in server.writes] == [
        "products", "entitlements/ent_pro/actions/attach_products",
        "packages/pkg_month/actions/attach_products", "packages/pkg_month/actions/detach_products",
    ]


@pytest.mark.parametrize(
    "answer",
    [httpx.Response(204), httpx.Response(201), httpx.Response(201, json={"object": "product"})],
    ids=["204", "empty-body", "no-id"],
)
async def test_a_created_product_without_an_id_stops_the_swap(connect, answer):
    server = _RevenueCat()
    server.created_answer = answer

    result = await RevenueCatProductSwap(connect(server), IOS_APP).swap(
        OLD_STORE_ID, NEW_STORE_ID, new_product_approved=True,
    )

    assert result["steps"]["create_new_product"]["status"] == "failed"
    assert len(result["errors"]) == 1
    assert [path for _, path, _ in server.writes] == ["products"]


async def test_an_archived_new_product_is_not_reused(connect):
    server = _RevenueCat()
    archived = {**_product("prod_archived", NEW_STORE_ID), "state": "inactive"}
    server.products.append(archived)
    swap = RevenueCatProductSwap(connect(server), IOS_APP)

    stopped = await swap.swap(OLD_STORE_ID, NEW_STORE_ID, new_product_approved=True)

    assert "prod_archived is archived" in stopped["steps"]["create_new_product"]["detail"]
    assert server.writes == []

    server.products.append(_product("prod_new", NEW_STORE_ID))
    await swap.swap(OLD_STORE_ID, NEW_STORE_ID, new_product_approved=True)

    assert server.packages["pkg_month"] == ["prod_new"]


def _packages_unreadable(server: _RevenueCat) -> None:
    server.refused_paths = {"offerings/off_b/packages"}


def _packages_time_out(server: _RevenueCat) -> None:
    server.silent_paths = {"offerings/off_b/packages"}


def _entitlement_without_products(server: _RevenueCat) -> None:
    server.without_products = {"ent_pro"}


def _package_without_products(server: _RevenueCat) -> None:
    server.without_products = {"pkg_b"}


def _old_store_id_in_two_apps(server: _RevenueCat) -> None:
    server.products.append(_product("prod_play", OLD_STORE_ID, PLAY_APP))


@pytest.mark.parametrize(
    "break_server",
    [
        _packages_unreadable, _packages_time_out, _entitlement_without_products,
        _package_without_products, _old_store_id_in_two_apps,
    ],
    ids=lambda fn: fn.__name__.lstrip("_"),
)
async def test_a_swap_that_cannot_read_everything_writes_nothing(connect, break_server):
    server = _RevenueCat()
    server.offerings["off_b"] = ["pkg_b"]
    server.packages["pkg_b"] = ["prod_old"]
    break_server(server)

    result = await RevenueCatProductSwap(connect(server), None).swap(
        OLD_STORE_ID, NEW_STORE_ID, new_product_approved=True,
    )

    assert len(result["errors"]) == 1
    assert "failed" in {step["status"] for step in result["steps"].values()}
    assert server.writes == []
