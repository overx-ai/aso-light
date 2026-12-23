"""Swap an old ASC productId for a new one across RevenueCat.

Entitlements gain the new product and keep the old one: subscribers go on
billing on the old productId for months and must keep their access. Packages
are re-pointed, so new purchases get the new product while the mobile app's
offering and package identifiers stay the same. The old RevenueCat product is
left active.

The entitlements can gain the new product at any time. Packages feed live
paywalls, so they wait until Apple has approved it and an entitlement grants it:
otherwise people would pay without getting access.

Everything is read before the first write, and any read that fails stops the
swap: a holder that could not be read must not be taken for one that does not
carry the old product.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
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
PACKAGES_WITHOUT_ACCESS_DETAIL = (
    "{count} package(s) still point to the old product: an entitlement could not "
    "gain the new product, so buyers would pay without getting access. Run the "
    "retry for this operation"
)
PACKAGES_WITHOUT_ENTITLEMENT_DETAIL = (
    "{count} package(s) still point to the old product: no entitlement carries "
    "either product, so an app that knows only the old productId would take the "
    "payment and give nothing. Attach the new product to an entitlement and run "
    "the retry, or move the packages by hand once the app accepts the new productId"
)


@dataclass
class _Entitlements:
    with_old: list[str] = field(default_factory=list)
    with_old_only: list[str] = field(default_factory=list)
    new_is_granted: bool = False


@dataclass
class _OldProductPackages:
    """``(offering_id, package_id)`` of every package that carries the old product."""

    all: list[tuple[str, str]] = field(default_factory=list)
    without_new: list[tuple[str, str]] = field(default_factory=list)
    with_new: list[tuple[str, str]] = field(default_factory=list)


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

    @staticmethod
    def _stopped_at(
        name: str, reason: object, steps: dict[str, Any], errors: list[str],
    ) -> dict[str, Any]:
        steps[name].update(status="failed", detail=str(reason))
        errors.append(f"{name}: {reason}")
        return {"steps": steps, "errors": errors}

    async def _read_entitlements(
        self, old_product_id: str, new_product_id: str | None,
    ) -> _Entitlements:
        entitlements = _Entitlements()
        for ent in await self.client.list_entitlements():
            carries_new = self._carries(ent, new_product_id)
            entitlements.new_is_granted |= carries_new
            if not self._carries(ent, old_product_id):
                continue
            entitlements.with_old.append(ent["id"])
            if not carries_new:
                entitlements.with_old_only.append(ent["id"])
        return entitlements

    @staticmethod
    def _packages_held_detail(
        *, approved: bool, attach_failed: bool, new_is_granted: bool,
    ) -> str | None:
        """Why the packages must stay as they are, or None when they may move."""
        if not approved:
            return PACKAGES_WAITING_DETAIL
        if attach_failed:
            return PACKAGES_WITHOUT_ACCESS_DETAIL
        if not new_is_granted:
            return PACKAGES_WITHOUT_ENTITLEMENT_DETAIL
        return None

    async def _read_packages(
        self, old_product_id: str, new_product_id: str | None,
    ) -> _OldProductPackages:
        packages = _OldProductPackages()
        for off in await self.client.list_offerings():
            for pkg in await self.client.list_packages(off["id"]):
                if not self._carries(pkg, old_product_id):
                    continue
                package = (off["id"], pkg["id"])
                packages.all.append(package)
                if self._carries(pkg, new_product_id):
                    packages.with_new.append(package)
                else:
                    packages.without_new.append(package)
        return packages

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
            return self._stopped_at("find_old_product", exc, steps, errors)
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
            return self._stopped_at("find_old_product", detail, steps, errors)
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
        reading = "create_new_product"
        try:
            new_products = await self.find_products_by_store_id(
                new_store_id, old_app_id,
            )
            new_product = next(
                (p for p in new_products if not p.get("is_archived")), None,
            )
            if new_products and new_product is None:
                detail = (
                    f"product_id={new_products[0]['id']} is archived in RevenueCat; "
                    f"unarchive it and retry"
                )
                return self._stopped_at(reading, detail, steps, errors)
            existing_new_id = new_product["id"] if new_product else None

            reading = "attach_to_entitlements"
            entitlements = await self._read_entitlements(
                old_product_id, existing_new_id,
            )

            reading = "attach_to_packages"
            packages = await self._read_packages(old_product_id, existing_new_id)
        except RevenueCatAPIError as exc:
            return self._stopped_at(reading, exc, steps, errors)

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
                    # RevenueCat wants names to be unique within an app.
                    display_name=(display_name or "").strip() or new_store_id,
                )
            except RevenueCatAPIError as exc:
                return self._stopped_at("create_new_product", exc, steps, errors)
            steps["create_new_product"].update(
                status="done", detail=f"product_id={new_product['id']}",
            )
        new_product_id = new_product["id"]

        # 4. Attach new product to those entitlements
        steps["attach_to_entitlements"].update(
            total=len(entitlements.with_old_only), status="running",
        )
        for ent_id in entitlements.with_old_only:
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
        attached = steps["attach_to_entitlements"]["completed"]
        held_detail = self._packages_held_detail(
            approved=new_product_approved,
            attach_failed=attached < len(entitlements.with_old_only),
            new_is_granted=entitlements.new_is_granted or attached > 0,
        )
        packages_waiting = len(packages.all) if held_detail else 0
        if held_detail and packages_waiting:
            for name in ("attach_to_packages", "detach_old_from_packages"):
                steps[name].update(
                    status="skipped", total=packages_waiting,
                    detail=held_detail.format(count=packages_waiting),
                )
        else:
            await self._repoint_packages(
                old_product_id, new_product_id, packages, steps, errors,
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
            "old_product_linked": bool(entitlements.with_old or packages.all),
            "attached_entitlements": entitlements.with_old,
            "attached_packages": [
                {"offering_id": off, "package_id": pkg}
                for off, pkg in packages.all
            ],
        }

    async def _repoint_packages(
        self,
        old_product_id: str,
        new_product_id: str,
        packages: _OldProductPackages,
        steps: dict[str, Any],
        errors: list[str],
    ) -> None:
        # Only packages that carry the new product may lose the old one.
        repointed_packages = list(packages.with_new)

        steps["attach_to_packages"].update(
            total=len(packages.without_new), status="running",
        )
        for off_id, pkg_id in packages.without_new:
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
