"""Swap an old ASC productId for a new one across RevenueCat.

Entitlements gain the new product and keep the old one: subscribers go on
billing on the old productId for months and must keep their access. Packages
are re-pointed, so new purchases get the new product while the mobile app's
offering and package identifiers stay the same. The old RevenueCat product is
left active.

The entitlements can gain the new product at any time. Packages feed live
paywalls, so they wait until Apple has approved it.

Everything is read before the first write, and any read that fails stops the
swap: a holder that could not be read must not be taken for one that does not
carry the old product.
"""

from __future__ import annotations

import logging
from typing import Any

from app.services.revenuecat.client import RevenueCatClient
from app.services.revenuecat.errors import (
    RevenueCatAPIError,
    RevenueCatResponseError,
)

logger = logging.getLogger(__name__)

OLD_PRODUCT_LEFT_ACTIVE_DETAIL = (
    "left active: existing subscribers still bill on it; archive it by hand "
    "once none remain"
)
PACKAGES_WAITING_DETAIL = (
    "{count} package(s) still point to the old product: submit the new product "
    "for review, and once Apple has approved it run the retry for this operation"
)


class RevenueCatProductSwap:
    def __init__(self, client: RevenueCatClient, rc_app_id: str | None):
        self.client = client
        self.rc_app_id = rc_app_id

    async def find_products_by_store_id(
        self, store_identifier: str, app_id: str | None,
    ) -> list[dict]:
        products = await self.client.list_products(
            app_id=app_id, store_identifier=store_identifier,
        )
        return [
            p for p in products if p.get("store_identifier") == store_identifier
        ]

    @staticmethod
    def _carries(holder: dict, product_id: str | None) -> bool:
        products = holder.get("products")
        if products is None:
            raise RevenueCatResponseError(f"{holder['id']} came without its products")
        return any(prod.get("id") == product_id for prod in products)

    @staticmethod
    def _close_counted_step(step: dict[str, Any]) -> None:
        step["status"] = (
            "done" if step["completed"] == step["total"] else "partial"
        )

    async def swap(
        self,
        old_store_id: str,
        new_store_id: str,
        product_type: str = "subscription",
        display_name: str | None = None,
        *,
        new_product_approved: bool,
    ) -> dict[str, Any]:
        """Run the swap; without Apple's approval, everything but the packages.

        Returns:
            Dict with per-step status (used by the orchestrator to write
            progress into the CloneOperation row).
        """
        steps: dict[str, Any] = {
            "find_old_product": {"status": "pending"},
            "create_new_product": {"status": "pending"},
            "attach_to_entitlements": {"status": "pending", "completed": 0, "total": 0},
            "attach_to_packages": {"status": "pending", "completed": 0, "total": 0},
            "detach_old_from_packages": {"status": "pending", "completed": 0, "total": 0},
            "archive_old_product": {"status": "pending"},
        }
        errors: list[str] = []

        # 1. Find the old product
        steps["find_old_product"]["status"] = "running"
        try:
            old_products = await self.find_products_by_store_id(
                old_store_id, self.rc_app_id,
            )
        except RevenueCatAPIError as exc:
            steps["find_old_product"].update(status="failed", detail=str(exc))
            errors.append(f"find_old_product: {exc}")
            return {"steps": steps, "errors": errors}
        if not old_products:
            steps["find_old_product"].update(
                status="skipped",
                detail=f"No RC product matches store_id={old_store_id!r}",
            )
            return {"steps": steps, "errors": errors}
        if len(old_products) > 1:
            detail = (
                f"{len(old_products)} RC products match store_id={old_store_id!r}; "
                f"set rc_app_id on the credential"
            )
            steps["find_old_product"].update(status="failed", detail=detail)
            errors.append(f"find_old_product: {detail}")
            return {"steps": steps, "errors": errors}
        [old_product] = old_products
        steps["find_old_product"].update(
            status="done", detail=f"product_id={old_product['id']}",
        )

        old_product_id = old_product["id"]
        old_app_id = old_product.get("app_id") or self.rc_app_id
        if old_app_id is None:
            steps["create_new_product"].update(
                status="failed",
                detail="No RC app_id available; set rc_app_id on the credential",
            )
            errors.append("create_new_product: missing rc_app_id")
            return {"steps": steps, "errors": errors}

        # 2. Read the new product (if a previous run made it) and every holder.
        # A holder that already carries the new product is not attached again:
        # a retry after a partial run must not depend on RevenueCat accepting a
        # repeated attach.
        attached_entitlement_ids: list[str] = []
        entitlements_to_attach: list[str] = []
        attached_packages: list[tuple[str, str]] = []  # (offering_id, package_id)
        packages_to_attach: list[tuple[str, str]] = []
        repointed_packages: list[tuple[str, str]] = []
        reading = "create_new_product"
        try:
            new_product = next(
                iter(await self.find_products_by_store_id(new_store_id, old_app_id)),
                None,
            )
            existing_new_id = new_product["id"] if new_product else None

            reading = "attach_to_entitlements"
            for ent in await self.client.list_entitlements():
                if not self._carries(ent, old_product_id):
                    continue
                attached_entitlement_ids.append(ent["id"])
                if not self._carries(ent, existing_new_id):
                    entitlements_to_attach.append(ent["id"])

            reading = "attach_to_packages"
            for off in await self.client.list_offerings():
                for pkg in await self.client.list_packages(off["id"]):
                    if not self._carries(pkg, old_product_id):
                        continue
                    package = (off["id"], pkg["id"])
                    attached_packages.append(package)
                    if self._carries(pkg, existing_new_id):
                        repointed_packages.append(package)
                    else:
                        packages_to_attach.append(package)
        except RevenueCatAPIError as exc:
            steps[reading].update(status="failed", detail=str(exc))
            errors.append(f"{reading}: {exc}")
            return {"steps": steps, "errors": errors}

        # 3. Create new product mirror
        steps["create_new_product"]["status"] = "running"
        if new_product:
            steps["create_new_product"].update(
                status="done",
                detail=(
                    f"existing product_id={new_product['id']} "
                    f"(reused — idempotent re-run)"
                ),
            )
        else:
            try:
                new_product = await self.client.create_product(
                    store_identifier=new_store_id,
                    app_id=old_app_id,
                    product_type=product_type,
                    display_name=display_name or old_product.get("display_name"),
                )
            except RevenueCatAPIError as exc:
                steps["create_new_product"].update(status="failed", detail=str(exc))
                errors.append(f"create_new_product: {exc}")
                return {"steps": steps, "errors": errors}
            steps["create_new_product"].update(
                status="done", detail=f"product_id={new_product['id']}",
            )
        new_product_id = new_product["id"]

        # 4. Attach new product to those entitlements
        steps["attach_to_entitlements"].update(
            total=len(entitlements_to_attach), status="running",
        )
        for ent_id in entitlements_to_attach:
            try:
                await self.client.attach_products_to_entitlement(
                    ent_id, [new_product_id],
                )
                steps["attach_to_entitlements"]["completed"] += 1
            except RevenueCatAPIError as exc:
                errors.append(
                    f"attach_to_entitlements[{ent_id}]: {exc}"
                )
        self._close_counted_step(steps["attach_to_entitlements"])

        # 5. Move the packages, or leave every one of them as it is
        packages_waiting = 0 if new_product_approved else len(attached_packages)
        if packages_waiting:
            for name in ("attach_to_packages", "detach_old_from_packages"):
                steps[name].update(
                    status="skipped", total=packages_waiting,
                    detail=PACKAGES_WAITING_DETAIL.format(count=packages_waiting),
                )
        else:
            await self._repoint_packages(
                old_product_id, new_product_id, packages_to_attach,
                repointed_packages, steps, errors,
            )

        # The old product is never archived here: it is what maps existing
        # subscribers' renewals to their entitlement, and whether RevenueCat
        # keeps granting access for an archived product is unverified.
        steps["archive_old_product"].update(
            status="skipped", detail=OLD_PRODUCT_LEFT_ACTIVE_DETAIL,
        )

        return {
            "steps": steps,
            "errors": errors,
            "old_product_id": old_product_id,
            "new_product_id": new_product_id,
            "packages_waiting": packages_waiting,
            "attached_entitlements": attached_entitlement_ids,
            "attached_packages": [
                {"offering_id": off, "package_id": pkg}
                for off, pkg in attached_packages
            ],
        }

    async def _repoint_packages(
        self,
        old_product_id: str,
        new_product_id: str,
        packages_to_attach: list[tuple[str, str]],
        repointed_packages: list[tuple[str, str]],
        steps: dict[str, Any],
        errors: list[str],
    ) -> None:
        steps["attach_to_packages"].update(
            total=len(packages_to_attach), status="running",
        )
        for off_id, pkg_id in packages_to_attach:
            try:
                await self.client.attach_products_to_package(
                    off_id, pkg_id, [new_product_id],
                )
                steps["attach_to_packages"]["completed"] += 1
                repointed_packages.append((off_id, pkg_id))
            except RevenueCatAPIError as exc:
                errors.append(
                    f"attach_to_packages[{off_id}/{pkg_id}]: {exc}"
                )
        self._close_counted_step(steps["attach_to_packages"])

        # Detach the old product, only from packages that now carry the new one
        steps["detach_old_from_packages"].update(
            total=len(repointed_packages), status="running",
        )
        for off_id, pkg_id in repointed_packages:
            try:
                await self.client.detach_products_from_package(
                    off_id, pkg_id, [old_product_id],
                )
                steps["detach_old_from_packages"]["completed"] += 1
            except RevenueCatAPIError as exc:
                errors.append(
                    f"detach_old_from_packages[{off_id}/{pkg_id}]: {exc}"
                )
        self._close_counted_step(steps["detach_old_from_packages"])
