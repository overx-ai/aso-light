"""Mirror of Apple's current prices in the local price rows.

Callers own the ownership check, the ASC client and the error mapping;
``ASCAPIError`` passes through.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.territories import ALPHA2_TO_ALPHA3
from app.models.iap import IAPPrice, InAppPurchase
from app.models.territory import Territory
from app.services.asc.client import ASCClient
from app.services.asc.errors import ASCAPIError, IAPScheduleUnsyncedError
from app.services.asc.pricing import APPLE_PRICING_TZ, ASCPricingService

logger = logging.getLogger(__name__)

IAP_PRICE_AMBIGUOUS_DETAIL = (
    "App Store Connect returned two current prices for {territory} "
    "on this in-app purchase."
)


async def get_territory_map(session: AsyncSession) -> dict[str, Territory]:
    """Return a dict mapping territory code -> Territory ORM object.

    Supports both ISO alpha-2 (our DB) and alpha-3 (ASC API) lookups.

    NOTE: Because the same Territory appears under both alpha-2 and
    alpha-3 keys, callers that need to iterate unique territories
    should use ``_unique_territories(territory_map)`` instead of
    ``territory_map.values()``.
    """
    result = await session.execute(select(Territory))
    territories = result.scalars().all()
    tmap: dict[str, Territory] = {}
    for t in territories:
        tmap[t.code] = t  # alpha-2: "US", "GB", etc.
        # Also map alpha-3 ASC territory IDs
        alpha3 = ALPHA2_TO_ALPHA3.get(t.code)
        if alpha3:
            tmap[alpha3] = t
    return tmap


async def sync_iap_prices(
    session: AsyncSession, client: ASCClient, iap: InAppPurchase,
) -> list[IAPPrice]:
    """Make the IAP's rows equal to the prices in effect at Apple; return them."""
    schedule = await ASCPricingService(client).get_iap_price_schedule(iap.asc_iap_id)
    return await _mirror_iap_schedule(
        session, iap, schedule, await _iap_rows(session, iap.id),
    )


async def refresh_iap_prices_for_apply(
    session: AsyncSession, client: ASCClient, iap: InAppPurchase,
) -> list[IAPPrice]:
    """:func:`sync_iap_prices` for an apply, refusing a never-synced IAP.

    Apple replaces the ENTIRE ``iapPriceSchedule`` on every apply, so the
    caller re-submits untouched territories from the returned rows. Raises
    :class:`IAPScheduleUnsyncedError` when we hold no prices but Apple does:
    the user has never seen the prices this apply would act on.

    Territories and price points always come from Apple; the amount of a
    price point we already store does not, or a worldwide IAP would take minutes.
    """
    rows = await _iap_rows(session, iap.id)
    known_amounts = {
        row.price_point_id: (row.customer_price, row.proceeds)
        for row in rows.values()
        if row.price_point_id and row.customer_price > 0
    }
    schedule = await ASCPricingService(client).get_iap_price_schedule(
        iap.asc_iap_id, known_amounts,
    )
    if schedule and not rows:
        raise IAPScheduleUnsyncedError(
            "Sync IAP prices before applying — the schedule replace "
            "would reset untouched territories."
        )
    refreshed = await _mirror_iap_schedule(session, iap, schedule, rows)
    # No DB transaction may stay open across the caller's write to Apple.
    await session.commit()
    return refreshed


async def store_applied_iap_prices(
    session: AsyncSession, iap_id: int, applied: dict[int, dict[str, Any]],
) -> None:
    """Write accepted price points (territory id → price) to the local rows.

    Apple has changed by now, so a failed save is logged, not raised.
    """
    if not applied:
        return
    try:
        rows = await _iap_rows(session, iap_id)
        _upsert_iap_rows(session, iap_id, rows, applied)
        await session.commit()
    except SQLAlchemyError:
        await session.rollback()
        logger.exception("Applied prices NOT saved for IAP %s", iap_id)


async def _iap_rows(session: AsyncSession, iap_id: int) -> dict[int, IAPPrice]:
    result = await session.execute(select(IAPPrice).where(IAPPrice.iap_id == iap_id))
    return {row.territory_id: row for row in result.scalars()}


async def _mirror_iap_schedule(
    session: AsyncSession,
    iap: InAppPurchase,
    schedule: list[dict[str, Any]],
    rows: dict[int, IAPPrice],
) -> list[IAPPrice]:
    prices = _prices_in_effect(
        schedule,
        await get_territory_map(session),
        datetime.now(APPLE_PRICING_TZ).date(),
    )
    for territory_id, row in rows.items():
        if territory_id not in prices:
            await session.delete(row)
    mirrored = _upsert_iap_rows(session, iap.id, rows, prices)
    await session.flush()
    return mirrored


def _prices_in_effect(
    schedule: list[dict[str, Any]],
    territory_map: dict[str, Territory],
    today: date,
) -> dict[int, dict[str, Any]]:
    """Territory id → the entry that applies on ``today`` (Apple's Pacific day).

    A schedule also lists changes that have not started yet. An apply submits
    undated prices, so passing one of those on would put it live immediately.
    """
    today_key = today.isoformat()
    in_effect: dict[int, tuple[str, dict[str, Any]]] = {}
    for entry in schedule:
        territory = territory_map.get(entry["territory_code"])
        start = entry.get("start_date") or ""
        end = entry.get("end_date")
        if territory is None or start > today_key or (end and end <= today_key):
            continue
        known = in_effect.get(territory.id)
        if known is None or start > known[0]:
            in_effect[territory.id] = (start, entry)
        elif start == known[0] and entry["price_point_id"] != known[1]["price_point_id"]:
            raise ASCAPIError(502, {"errors": [{
                "detail": IAP_PRICE_AMBIGUOUS_DETAIL.format(territory=territory.code),
            }]})
    return {territory_id: entry for territory_id, (_, entry) in in_effect.items()}


def _upsert_iap_rows(
    session: AsyncSession,
    iap_id: int,
    rows: dict[int, IAPPrice],
    prices: dict[int, dict[str, Any]],
) -> list[IAPPrice]:
    now = datetime.now(timezone.utc)
    stored: list[IAPPrice] = []
    for territory_id, price in prices.items():
        row = rows.get(territory_id)
        if row is None:
            row = IAPPrice(iap_id=iap_id, territory_id=territory_id)
            session.add(row)
        row.customer_price = price["customer_price"]
        row.proceeds = price["proceeds"]
        row.price_point_id = price["price_point_id"]
        row.synced_at = now
        stored.append(row)
    return stored
