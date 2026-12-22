"""Bug 041: the RevenueCat swap must not take the old product away from paying subscribers."""
from __future__ import annotations

from typing import Any

from app.services.revenuecat.errors import RevenueCatAPIError
from app.services.revenuecat.swap import (
    PACKAGES_WITHOUT_ACCESS_DETAIL,
    PACKAGES_WITHOUT_ENTITLEMENT_DETAIL,
    RevenueCatProductSwap,
)
from tests._async_harness import run_async

OLD_STORE_ID = "com.app.old"
NEW_STORE_ID = "com.app.new"
OLD_PRODUCT = {"id": "prod_old", "store_identifier": OLD_STORE_ID, "app_id": "app1"}
NEW_PRODUCT = {"id": "prod_new", "store_identifier": NEW_STORE_ID, "app_id": "app1"}
ENTITLEMENT = "ent_pro"
PACKAGES = ["pkg_monthly", "pkg_annual"]
ARCHIVE_CALL = ("archive", OLD_PRODUCT["id"])


class _FakeClient:
    """Keeps RevenueCat's state between runs and rejects a repeated attach."""

    def __init__(self, failing_call: tuple[str, str] | None = None) -> None:
        self.failing_call = failing_call
        self.calls: list[tuple[str, str]] = []
        self.products = [OLD_PRODUCT]
        self.attached: dict[str, list[dict]] = {
            holder: [OLD_PRODUCT] for holder in (ENTITLEMENT, *PACKAGES)
        }

    def _record(self, action: str, target: str) -> None:
        if (action, target) == self.failing_call:
            raise RevenueCatAPIError(422, f"{action} rejected")
        self.calls.append((action, target))

    def _attach(self, action: str, holder: str) -> None:
        if NEW_PRODUCT in self.attached[holder]:
            raise RevenueCatAPIError(409, "product already attached")
        self._record(action, holder)
        self.attached[holder].append(NEW_PRODUCT)

    def _detach(self, action: str, holder: str) -> None:
        self._record(action, holder)
        self.attached[holder].remove(OLD_PRODUCT)

    async def list_products(self, app_id: str | None, store_identifier: str) -> list[dict]:
        return [p for p in self.products if p["store_identifier"] == store_identifier]

    async def create_product(self, **kwargs: Any) -> dict:
        self.products.append(NEW_PRODUCT)
        return NEW_PRODUCT

    async def list_entitlements(self) -> list[dict]:
        return [{"id": ENTITLEMENT, "products": list(self.attached[ENTITLEMENT])}]

    async def list_offerings(self) -> list[dict]:
        return [{"id": "off_default"}]

    async def list_packages(self, offering_id: str) -> list[dict]:
        return [{"id": pkg, "products": list(self.attached[pkg])} for pkg in PACKAGES]

    async def attach_products_to_entitlement(self, ent_id: str, product_ids: list[str]) -> None:
        self._attach("attach_entitlement", ent_id)

    async def detach_products_from_entitlement(self, ent_id: str, product_ids: list[str]) -> None:
        self._detach("detach_entitlement", ent_id)

    async def attach_products_to_package(
        self, offering_id: str, package_id: str, product_ids: list[str],
    ) -> None:
        self._attach("attach_package", package_id)

    async def detach_products_from_package(
        self, offering_id: str, package_id: str, product_ids: list[str],
    ) -> None:
        self._detach("detach_package", package_id)

    async def archive_product(self, product_id: str) -> None:
        self._record("archive", product_id)


def _swap(client: _FakeClient) -> dict[str, Any]:
    return run_async(RevenueCatProductSwap(client, "app1").swap(
        OLD_STORE_ID, NEW_STORE_ID, new_product_approved=True,
    ))


def test_swap_keeps_the_old_product_on_its_entitlements():
    client = _FakeClient()
    result = _swap(client)

    assert result["errors"] == []
    assert ("attach_entitlement", ENTITLEMENT) in client.calls
    assert not [c for c in client.calls if c[0] == "detach_entitlement"]
    assert [c[1] for c in client.calls if c[0] == "detach_package"] == PACKAGES
    assert ARCHIVE_CALL not in client.calls
    assert result["steps"]["archive_old_product"]["status"] == "skipped"


def test_failed_package_attach_keeps_the_old_product_there():
    client = _FakeClient(failing_call=("attach_package", "pkg_annual"))
    result = _swap(client)

    assert len(result["errors"]) == 1
    assert [c[1] for c in client.calls if c[0] == "detach_package"] == ["pkg_monthly"]


def _package_calls(client: _FakeClient) -> list[tuple[str, str]]:
    return [c for c in client.calls if c[0].endswith("_package")]


def _assert_packages_held(result: dict[str, Any], detail: str) -> None:
    for name in ("attach_to_packages", "detach_old_from_packages"):
        assert result["steps"][name]["status"] == "skipped"
        assert result["steps"][name]["detail"] == detail.format(count=len(PACKAGES))
    assert result["packages_waiting"] == len(PACKAGES)


def test_packages_stay_until_every_entitlement_grants_the_new_product():
    client = _FakeClient(failing_call=("attach_entitlement", ENTITLEMENT))

    held = _swap(client)

    assert _package_calls(client) == []
    _assert_packages_held(held, PACKAGES_WITHOUT_ACCESS_DETAIL)
    assert len(held["errors"]) == 1

    client.failing_call = None
    retried = _swap(client)

    assert retried["errors"] == []
    assert [client.attached[pkg] for pkg in PACKAGES] == [[NEW_PRODUCT], [NEW_PRODUCT]]


def test_packages_stay_when_no_entitlement_grants_either_product():
    client = _FakeClient()
    client.attached[ENTITLEMENT] = []

    result = _swap(client)

    assert _package_calls(client) == []
    _assert_packages_held(result, PACKAGES_WITHOUT_ENTITLEMENT_DETAIL)


def test_retry_after_a_partial_swap_finishes_it_without_repeating_an_attach():
    client = _FakeClient(failing_call=("detach_package", "pkg_monthly"))
    _swap(client)
    client.failing_call = None
    client.calls.clear()

    result = _swap(client)

    assert result["errors"] == []
    assert client.calls == [("detach_package", "pkg_monthly")]
