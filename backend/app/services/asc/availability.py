"""App Store Connect — App Availability service.

Apple's ``appAvailabilities`` resource is read-only after creation —
the API only allows ``CREATE`` (initial setup) and ``GET_INSTANCE``.
Updates are made **per territory** via
``PATCH /v1/territoryAvailabilities/{id}``, where ``id`` is the
base64-encoded ``{"s": <asc_app_id>, "t": <alpha3>}`` payload Apple
uses for nested-id resources (same encoding as price points).

This service translates alpha-2 (our DB) ↔ alpha-3 (Apple) at the
boundary, and exposes a single ``set_app_availability`` that diffs
the requested state against the current snapshot and PATCHes only
the territories that actually need to change.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING

from app.data.territories import ALPHA2_TO_ALPHA3
from app.services.asc.errors import (
    ASCAPIError,
    ASCRequestInvalidError,
    asc_error_detail,
)

if TYPE_CHECKING:
    from app.services.asc.client import ASCClient

logger = logging.getLogger(__name__)

UPDATE_UNCONFIRMED_DETAIL = (
    "App Store Connect returned an unreadable answer, so this change is not confirmed."
)
NO_COUNTRY_LEFT_DETAIL = (
    "None of the countries that would stay on is one Apple lists for this app, so it would "
    "be off sale everywhere. Nothing was changed."
)
NOTHING_TURNED_OFF_DETAIL = (
    "Nothing was turned off, because no country that should stay on is confirmed to be on: "
)
_PATCH_CONCURRENCY = 4

ALPHA3_TO_ALPHA2: dict[str, str] = {v: k for k, v in ALPHA2_TO_ALPHA3.items()}


def _encode_territory_availability_id(asc_app_id: str, alpha3: str) -> str:
    payload = json.dumps({"s": asc_app_id, "t": alpha3}, separators=(",", ":"))
    return base64.b64encode(payload.encode()).decode().rstrip("=")


def _decode_territory_availability_id(encoded: str) -> tuple[str, str] | None:
    """Return ``(asc_app_id, alpha3)`` or ``None`` on failure."""
    padded = encoded + "=" * (4 - len(encoded) % 4)
    try:
        payload = json.loads(base64.b64decode(padded))
        return payload.get("s", ""), payload.get("t", "")
    except Exception:
        return None


def _is_outage(exc: ASCAPIError) -> bool:
    return exc.status_code == 429 or exc.status_code >= 500


def _most_common(errors: dict[str, ASCAPIError]) -> ASCAPIError:
    counts = Counter(asc_error_detail(exc) for exc in errors.values())
    return max(errors.values(), key=lambda exc: counts[asc_error_detail(exc)])


@dataclass(frozen=True)
class AvailabilityUpdate:
    snapshot: dict  # as returned by get_app_availability
    failures: dict[str, str]  # alpha-2 -> user-facing reason


class ASCAvailabilityService:
    def __init__(self, client: "ASCClient") -> None:
        self.client = client

    async def get_app_availability(self, asc_app_id: str) -> dict:
        """Fetch the current availability snapshot.

        Returns ``{"available_in_new_territories": bool,
                    "territories": [{"territory_code": "US",
                                      "available": bool,
                                      "preorder_enabled": bool}, ...]}``
        """
        # 1. Parent: gives availableInNewTerritories + the snapshot id.
        response = await self.client._get(f"/apps/{asc_app_id}/appAvailabilityV2")
        parent = response.get("data", {})
        availability_id = parent.get("id", "")
        attrs = parent.get("attributes", {}) or {}
        available_in_new = bool(attrs.get("availableInNewTerritories", True))

        # 2. Paginate the related territoryAvailabilities.
        base_v2 = self.client.BASE_URL.replace("/v1", "/v2")
        items = await self.client._get_all_pages(
            f"{base_v2}/appAvailabilities/{availability_id}/territoryAvailabilities",
            params={
                "fields[territoryAvailabilities]": "available,preOrderEnabled,territory",
                "limit": 200,
            },
        )
        territories: list[dict] = []
        for item in items:
            if item.get("type") != "territoryAvailabilities":
                continue
            decoded = _decode_territory_availability_id(item.get("id", ""))
            if decoded is None:
                continue
            _, alpha3 = decoded
            alpha2 = ALPHA3_TO_ALPHA2.get(alpha3)
            if not alpha2:
                logger.debug("Unmapped alpha-3 in availability: %s", alpha3)
                continue
            t_attrs = item.get("attributes", {}) or {}
            territories.append({
                "territory_code": alpha2,
                "available": bool(t_attrs.get("available", False)),
                "preorder_enabled": bool(t_attrs.get("preOrderEnabled", False)),
            })

        return {
            "available_in_new_territories": available_in_new,
            "territories": territories,
        }

    async def set_app_availability(
        self,
        asc_app_id: str,
        available_alpha2_codes: list[str],
        available_in_new_territories: bool,  # noqa: ARG002 — see docstring
    ) -> AvailabilityUpdate:
        """Bring the app's per-territory availability to the desired state.

        Diffs the requested set against Apple's current snapshot and
        PATCHes only the territories that actually need to flip, first those to
        turn on. Refuses to leave the app without a country Apple lists for it, and
        turns nothing off unless a country that should stay on is on.
        A territory that fails does not stop the others; its reason is in
        ``failures``, unless the read-back shows the change was applied.
        Raises when every territory failed, or when nothing was turned off because no
        country that should stay on is on, with the most common reason or the outage.

        The ``availableInNewTerritories`` flag lives on the parent
        ``appAvailabilities`` resource which Apple marks read-only after
        creation, so this argument is currently accepted but not
        propagated. Surface it as a v1 limitation in the UI.
        """
        unknown = [
            c for c in available_alpha2_codes if c not in ALPHA2_TO_ALPHA3
        ]
        if unknown:
            raise ASCRequestInvalidError(
                f"Unknown alpha-2 territory codes: {sorted(unknown)}"
            )

        desired_available_alpha2 = set(available_alpha2_codes)

        # 1. Read current state so we only PATCH territories that need to
        #    flip — saves API calls and avoids touching unrelated rows.
        current = await self.get_app_availability(asc_app_id)
        current_state: dict[str, bool] = {
            t["territory_code"]: t["available"] for t in current["territories"]
        }

        staying = desired_available_alpha2 & current_state.keys()
        if not staying:
            raise ASCRequestInvalidError(NO_COUNTRY_LEFT_DETAIL)

        # 2. Compute the diff. Skip territories Apple doesn't track for
        #    this app (those that didn't appear in the GET response) — we
        #    can't toggle availability on a territory that has no row.
        to_patch: dict[str, bool] = {}  # alpha2 -> target_available
        for alpha2, _ in current_state.items():
            target = alpha2 in desired_available_alpha2
            if current_state[alpha2] != target:
                to_patch[alpha2] = target

        if not to_patch:
            logger.info(
                "App availability for %s already matches desired state",
                asc_app_id,
            )
            return AvailabilityUpdate(snapshot=current, failures={})

        # 3. PATCH each diff with a small concurrency semaphore.
        sem = asyncio.Semaphore(_PATCH_CONCURRENCY)
        errors: dict[str, ASCAPIError] = {}
        outage: ASCAPIError | None = None
        unreadable = ASCAPIError(
            502, {"errors": [{"detail": UPDATE_UNCONFIRMED_DETAIL}]},
        )

        async def _patch_one(alpha2: str, target: bool) -> None:
            nonlocal outage
            async with sem:
                # The client has already retried for half a minute; repeating
                # that for each remaining territory would hang the request.
                if outage is not None:
                    errors[alpha2] = outage
                    return
                ta_id = _encode_territory_availability_id(
                    asc_app_id, ALPHA2_TO_ALPHA3[alpha2],
                )
                body = {
                    "data": {
                        "type": "territoryAvailabilities",
                        "id": ta_id,
                        "attributes": {"available": target},
                    }
                }
                try:
                    await self.client._patch(
                        f"/territoryAvailabilities/{ta_id}", json=body,
                    )
                except ASCAPIError as exc:
                    errors[alpha2] = exc
                    if _is_outage(exc):
                        outage = exc
                except ValueError:
                    errors[alpha2] = unreadable

        async def _patch_all(target: bool) -> None:
            await asyncio.gather(*[_patch_one(a, t) for a, t in to_patch.items() if t is target])

        await _patch_all(True)
        if False in to_patch.values() and staying <= errors.keys():
            if outage is not None:
                raise outage
            # An unreadable answer does not mean the change was refused.
            now = await self._read_back(asc_app_id, current, set())
            if not any(t["available"] for t in now["territories"] if t["territory_code"] in staying):
                reason = _most_common(errors)
                raise ASCAPIError(reason.status_code, {"errors": [
                    {"detail": NOTHING_TURNED_OFF_DETAIL + asc_error_detail(reason)},
                ]})
        await _patch_all(False)

        if len(errors) == len(to_patch) and unreadable not in errors.values():
            raise _most_common(errors)

        snapshot = await self._read_back(asc_app_id, current, to_patch.keys() - errors)
        # A lost or unreadable answer does not mean the change was refused.
        state = {t["territory_code"]: t["available"] for t in snapshot["territories"]}
        errors = {a: exc for a, exc in errors.items() if state.get(a) != to_patch[a]}
        if len(errors) == len(to_patch):
            raise _most_common(errors)

        logger.info(
            "App availability patched: app=%s flipped=%d failed=%s",
            asc_app_id, len(to_patch) - len(errors), sorted(errors),
        )
        return AvailabilityUpdate(
            snapshot=snapshot,
            failures={code: asc_error_detail(errors[code]) for code in sorted(errors)},
        )

    async def _read_back(
        self, asc_app_id: str, before: dict, flipped: set[str],
    ) -> dict:
        """Apple's state after the update, or the expected one if it cannot be read.

        Raising here would hide which territories were changed.
        """
        try:
            return await self.get_app_availability(asc_app_id)
        except (ASCAPIError, ValueError) as exc:
            logger.warning(
                "Availability read-back failed: app=%s error=%s",
                asc_app_id, type(exc).__name__,
            )
        return before | {"territories": [
            t | {"available": t["available"] != (t["territory_code"] in flipped)}
            for t in before["territories"]
        ]}
