"""Bug 041: the RevenueCat swap must not take the old product away from paying subscribers."""
from __future__ import annotations

from typing import Any

from app.services.revenuecat.errors import RevenueCatAPIError
from app.services.revenuecat.swap import RevenueCatProductSwap
from tests._async_harness import run_async

OLD_STORE_ID = "com.app.old"
NEW_STORE_ID = "com.app.new"
OLD_PRODUCT = {"id": "prod_old", "store_identifier": OLD_STORE_ID, "app_id": "app1"}
NEW_PRODUCT = {"id": "prod_new", "store_identifier": NEW_STORE_ID, "app_id": "app1"}
PACKAGES = ["pkg_monthly", "pkg_annual"]


class _FakeClient:
    def __init__(self, failing_package: str | None = None) -> None:
        self.failing_package = failing_package
        self.calls: list[tuple[str, Any]] = []

    async def list_products(self, app_id: str | None, store_identifier: str) -> list[dict]:
        return [OLD_PRODUCT] if store_identifier == OLD_STORE_ID else []

    async def create_product(self, **kwargs: Any) -> dict:
        return NEW_PRODUCT

    async def list_entitlements(self) -> list[dict]:
        return [{"id": "ent_pro", "products": [OLD_PRODUCT]}]

    async def list_offerings(self) -> list[dict]:
        return [{"id": "off_default"}]

    async def list_packages(self, offering_id: str) -> list[dict]:
        return [{"id": pkg, "products": [OLD_PRODUCT]} for pkg in PACKAGES]

    async def attach_products_to_entitlement(self, ent_id: str, product_ids: list[str]) -> None:
        self.calls.append(("attach_entitlement", ent_id))

    async def detach_products_from_entitlement(self, ent_id: str, product_ids: list[str]) -> None:
        self.calls.append(("detach_entitlement", ent_id))

    async def attach_products_to_package(
        self, offering_id: str, package_id: str, product_ids: list[str],
    ) -> None:
        if package_id == self.failing_package:
            raise RevenueCatAPIError(422, "attach rejected")
        self.calls.append(("attach_package", package_id))

    async def detach_products_from_package(
        self, offering_id: str, package_id: str, product_ids: list[str],
    ) -> None:
        self.calls.append(("detach_package", package_id))

    async def archive_product(self, product_id: str) -> None:
        self.calls.append(("archive", product_id))


def _swap(client: _FakeClient) -> dict[str, Any]:
    return run_async(RevenueCatProductSwap(client, "app1").swap(OLD_STORE_ID, NEW_STORE_ID))


def test_swap_keeps_the_old_product_on_its_entitlements():
    client = _FakeClient()
    result = _swap(client)

    assert result["errors"] == []
    assert ("attach_entitlement", "ent_pro") in client.calls
    assert not [c for c in client.calls if c[0] == "detach_entitlement"]
    assert [c[1] for c in client.calls if c[0] == "detach_package"] == PACKAGES
    assert ("archive", OLD_PRODUCT["id"]) in client.calls


def test_failed_package_attach_keeps_the_old_product_there_and_skips_the_archive():
    client = _FakeClient(failing_package="pkg_annual")
    result = _swap(client)

    assert len(result["errors"]) == 1
    assert [c[1] for c in client.calls if c[0] == "detach_package"] == ["pkg_monthly"]
    assert not [c for c in client.calls if c[0] == "archive"]
    assert result["steps"]["archive_old_product"]["status"] == "skipped"
