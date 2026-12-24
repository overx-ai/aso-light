"""Mirror of Apple's current prices in the local price rows.

Callers own the ownership check, the ASC client and the error mapping;
``ASCAPIError`` passes through.
"""

from __future__ import annotations

import logging
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.territories import ALPHA2_TO_ALPHA3
from app.models.iap import IAPPrice, InAppPurchase
from app.models.subscription import Subscription, SubscriptionPrice
from app.models.territory import Territory
from app.schemas.pricing import IAPPricePointResponse, IAPPricesResponse
from app.services.asc.client import ASCClient
from app.services.asc.errors import (
    ASCAPIError,
    ASCRequestInvalidError,
    IAPScheduleUnsyncedError,
    SubscriptionPricesUnsyncedError,
    asc_error_detail,
)
from app.services.asc.pricing import APPLE_PRICING_TZ, ASCPricingService

logger = logging.getLogger(__name__)

IAP_PRICE_AMBIGUOUS_DETAIL = (
    "App Store Connect returned two current prices for {territory} "
    "on this in-app purchase."
)
IAP_UPCOMING_AMBIGUOUS_DETAIL = (
    "App Store Connect returned two prices for {territory} that start on {date} "
    "on this in-app purchase."
)
IAP_TERRITORY_UNKNOWN_DETAIL = (
    "App Store Connect lists prices for territories this app does not know "
    "({territories}). Applying would reset them."
)
IAP_NEVER_SYNCED_DETAIL = (
    "Sync IAP prices before applying — the schedule replace "
    "would reset untouched territories."
)
IAP_PRICES_GONE_DETAIL = (
    "App Store Connect reports no current prices for this in-app purchase, but "
    "prices are stored here. Sync IAP prices and check them before applying."
)
SCHEDULE_DATE_FIELDS = ("start_date", "end_date")
IAP_CHANGE_KEPT_NOTICE = (
    "{territory}: the price still changes to {price:.2f} on {date}, as scheduled in App Store Connect."
)
IAP_END_KEPT_NOTICE = (
    "{territory}: the new price ends on {date}, the end date set in App Store Connect."
)
IAP_CHANGES_LOST_NOTICE = (
    "Apple does not list these scheduled price changes yet: {changes}. "
    "Check them in App Store Connect."
)
IAP_CHANGES_UNCHECKED_NOTICE = (
    "Apple accepted the price schedule, but the scheduled price changes could not be "
    "checked ({detail}). Check them in App Store Connect."
)
IAP_READ_BACK_OUTDATED_DETAIL = "Apple does not list the new prices yet"
IAP_READ_BACK_FAILED_DETAIL = "Apple's answer could not be read"
SUBSCRIPTION_CHANGE_PLANNED_NOTICE = (
    "{territory}: another price is planned from {date} in App Store Connect and should replace this one."
)
SUBSCRIPTION_UNSYNCED_DETAIL = (
    "App Store Connect has prices for this subscription that are not synced here "
    "({territories}). Sync prices and check them before applying."
)
SUBSCRIPTION_PRICE_TERRITORY_MISSING_DETAIL = (
    "App Store Connect returned a subscription price without its territory."
)
NOT_TRIED_DETAIL = "Not tried after that failure, try again later: {territories}."
TERRITORY_CODE_UNKNOWN_DETAIL = (
    "Unknown territory codes: {territories}. Use two-letter codes such as US."
)
MAX_TERRITORIES_NAMED = 5
_PRODUCT_COLUMN = {IAPPrice: "iap_id", SubscriptionPrice: "subscription_id"}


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
    _, prices = await _live_iap_prices(session, client, iap)
    return await _mirror_rows(session, IAPPrice, iap.id, prices)


async def read_iap_prices(
    session: AsyncSession, client: ASCClient, iap: InAppPurchase,
) -> IAPPricesResponse:
    """:func:`sync_iap_prices` for display, with the currency Apple charges in."""
    territory_map, prices = await _live_iap_prices(session, client, iap)
    await _mirror_rows(session, IAPPrice, iap.id, prices)
    territory_by_id = {territory.id: territory for territory in territory_map.values()}
    return IAPPricesResponse(
        iap_id=iap.id,
        iap_name=iap.name,
        product_id=iap.product_id,
        prices=[
            IAPPricePointResponse(
                territory_code=territory_by_id[territory_id].code,
                territory_name=territory_by_id[territory_id].name,
                currency_code=price["currency_code"] or territory_by_id[territory_id].currency_code,
                customer_price=price["customer_price"],
                proceeds=price["proceeds"],
                price_point_id=price["price_point_id"],
            )
            for territory_id, price in prices.items()
        ],
    )


async def _live_iap_prices(
    session: AsyncSession, client: ASCClient, iap: InAppPurchase,
) -> tuple[dict[str, Territory], dict[int, dict[str, Any]]]:
    schedule = await ASCPricingService(client).get_iap_price_schedule(iap.asc_iap_id)
    territory_map = await get_territory_map(session)
    prices, unknown = _current_iap_prices(territory_map, schedule, _apple_today())
    if unknown:
        logger.warning(
            "IAP %s has Apple prices for unknown territories: %s",
            iap.id, ", ".join(unknown),
        )
    return territory_map, prices


async def sync_subscription_prices(
    session: AsyncSession, client: ASCClient, subscription: Subscription,
) -> list[SubscriptionPrice]:
    """Make the subscription's rows equal to the upfront prices in effect at Apple; return them."""
    listed = await ASCPricingService(client).get_subscription_prices(
        subscription.asc_subscription_id,
    )
    territory_map = await get_territory_map(session)
    prices: dict[int, dict[str, Any]] = {}
    for price in listed:
        code = price["territory_code"]
        if code is None:
            raise _refused_schedule(SUBSCRIPTION_PRICE_TERRITORY_MISSING_DETAIL)
        if territory := territory_map.get(code):
            prices[territory.id] = price
        else:
            logger.warning(
                "Subscription %s has an Apple price for unknown territory %s", subscription.id, code,
            )
    return await _mirror_rows(session, SubscriptionPrice, subscription.id, prices)


@dataclass(frozen=True, slots=True)
class IAPApplyBase:
    """Apple's schedule before an apply, which has to send all of it back. Codes are alpha-2."""

    prices: list[IAPPrice]
    end_dates: dict[str, str]
    """When today's price ends, for territories where it does."""
    upcoming: list[dict[str, Any]]
    """Entries that start after today."""

    def todays_entries(
        self, changed: list[dict[str, Any]], territory_by_id: Mapping[int, Territory],
    ) -> list[dict[str, Any]]:
        """``changed`` plus the price of every other territory, each with its end date.

        A territory left out would silently revert to auto-equalization.
        """
        changed_codes = {entry["territory_code"] for entry in changed}
        untouched = [
            {"territory_code": territory.code, "price_point_id": row.price_point_id}
            for row in self.prices
            if (territory := territory_by_id.get(row.territory_id))
            and territory.code not in changed_codes
            and row.price_point_id
        ]
        return [
            entry | {"end_date": self.end_dates[entry["territory_code"]]}
            if entry["territory_code"] in self.end_dates
            else entry
            for entry in (*changed, *untouched)
        ]

    def notices(
        self, changed_codes: Collection[str], lost: Collection[tuple[str, str]] = (),
    ) -> list[str]:
        """What a user who changed these prices should know about their later dates.

        ``lost`` holds the (territory, date) changes reported as missing instead.
        """
        out: list[str] = []
        for code in sorted(changed_codes):
            changes = [entry for entry in self.upcoming if entry["territory_code"] == code]
            out += [
                IAP_CHANGE_KEPT_NOTICE.format(
                    territory=code, price=entry["customer_price"], date=entry["start_date"],
                )
                for entry in changes
                if (code, entry["start_date"]) not in lost
            ]
            end = self.end_dates.get(code)
            if end and (code, end) not in lost and all(e["start_date"] != end for e in changes):
                out.append(IAP_END_KEPT_NOTICE.format(territory=code, date=end))
        return out


async def iap_base_territory(
    client: ASCClient,
    iap: InAppPurchase,
    base: IAPApplyBase,
    todays_entries: list[dict[str, Any]],
    requested: str | None,
) -> str:
    """The alpha-3 ``baseTerritory`` to send with ``todays_entries``.

    Apple derives the price of every territory without one of its own from the base
    territory, so the one it has stays unless ``requested`` (alpha-2) names another that
    has a price. An IAP without prices gets the US, or else the first priced territory.
    """
    priced = [
        entry["territory_code"] for entry in todays_entries
        if entry["territory_code"] in ALPHA2_TO_ALPHA3
    ]
    if requested in priced:
        return ALPHA2_TO_ALPHA3[requested]
    if base.prices:
        return await ASCPricingService(client).get_iap_base_territory(iap.asc_iap_id)
    if not priced:
        codes = [entry["territory_code"] for entry in todays_entries]
        raise _refused_schedule(
            TERRITORY_CODE_UNKNOWN_DETAIL.format(territories=named_territories(codes)),
        )
    return ALPHA2_TO_ALPHA3["US" if "US" in priced else priced[0]]


async def submit_iap_schedule(
    client: ASCClient,
    iap: InAppPurchase,
    base: IAPApplyBase,
    todays_entries: list[dict[str, Any]],
    base_territory_alpha3: str,
    changed_codes: Collection[str],
) -> list[str]:
    """Replace Apple's schedule; return the notices for a user who changed these prices.

    Raises only for the write itself. Apple documents the dates on this
    request but not how strictly it honours them, so a schedule with dates is read back.
    """
    service = ASCPricingService(client)
    entries = [*todays_entries, *base.upcoming]
    await service.set_iap_price(
        iap_id=iap.asc_iap_id,
        price_entries=entries,
        base_territory_alpha3=base_territory_alpha3,
    )
    changes = _scheduled_changes(entries)
    if not changes:
        return []
    listed, problem = await _read_back_schedule(service, iap, base, entries)
    if problem:
        return [
            IAP_CHANGES_UNCHECKED_NOTICE.format(detail=problem), *base.notices(changed_codes),
        ]
    listed_dates = {
        (entry["price_point_id"], field, entry[field])
        for entry in listed for field in SCHEDULE_DATE_FIELDS
    }
    lost = {
        (entry["territory_code"], entry[field])
        for entry, field in changes
        if (entry["price_point_id"], field, entry[field]) not in listed_dates
    }
    kept = base.notices(changed_codes, lost)
    if not lost:
        return kept
    named = named_territories([f"{code} on {day}" for code, day in sorted(lost)])
    return [IAP_CHANGES_LOST_NOTICE.format(changes=named), *kept]


def _scheduled_changes(entries: list[dict[str, Any]]) -> list[tuple[dict[str, Any], str]]:
    """Each entry with the date field that changes its territory's price.

    An end date on which the territory's next price starts is no change of its own, and
    Apple's documented schedules leave it out.
    """
    starts = {(entry["territory_code"], entry.get("start_date")) for entry in entries}
    return [
        (entry, field)
        for entry in entries for field in SCHEDULE_DATE_FIELDS
        if entry.get(field)
        and (field == "start_date" or (entry["territory_code"], entry[field]) not in starts)
    ]


async def _read_back_schedule(
    service: ASCPricingService,
    iap: InAppPurchase,
    base: IAPApplyBase,
    entries: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], str]:
    """Apple's schedule after a write, or why it cannot be judged."""
    # Amounts do not matter here; passing them saves a request per price, also for the
    # replaced prices an outdated answer still lists.
    points = {entry["price_point_id"] for entry in entries}
    replaced = {row.price_point_id for row in base.prices if row.price_point_id}
    try:
        listed = await service.get_iap_price_schedule(
            iap.asc_iap_id, dict.fromkeys(points | replaced, (0.0, 0.0)),
        )
    except ASCAPIError as exc:
        return [], asc_error_detail(exc)
    except Exception:
        # Apple has changed by now: raising would lose the version and the local save.
        logger.exception("Schedule read-back failed for IAP %s", iap.id)
        return [], IAP_READ_BACK_FAILED_DETAIL
    todays_points = {e["price_point_id"] for e in entries if not e.get("start_date")}
    if not todays_points <= {entry["price_point_id"] for entry in listed}:
        return [], IAP_READ_BACK_OUTDATED_DETAIL
    return listed, ""


async def refresh_iap_prices_for_apply(
    session: AsyncSession, client: ASCClient, iap: InAppPurchase,
) -> IAPApplyBase:
    """:func:`sync_iap_prices` for an apply, refusing what it cannot preserve.

    Apple replaces the ENTIRE ``iapPriceSchedule`` on every apply, so the
    caller re-submits the returned schedule around its own changes. Raises
    :class:`IAPScheduleUnsyncedError` when only one side holds prices: either
    the user has never seen Apple's, or Apple's answer would drop every stored
    price, and with it the safety band. A price in a territory we do not know
    cannot be re-submitted and raises ``ASCAPIError``.

    Territories and price points always come from Apple; the amount of a
    price point we already store does not, or a worldwide IAP would take minutes.
    """
    stored = await _rows(session, IAPPrice, iap.id)
    known_amounts = {
        row.price_point_id: (row.customer_price, row.proceeds)
        for row in stored.values()
        if row.price_point_id and row.customer_price > 0
    }
    schedule = await ASCPricingService(client).get_iap_price_schedule(
        iap.asc_iap_id, known_amounts,
    )
    if schedule and not stored:
        raise IAPScheduleUnsyncedError(IAP_NEVER_SYNCED_DETAIL)
    territory_map = await get_territory_map(session)
    today = _apple_today()
    prices, unknown = _current_iap_prices(territory_map, schedule, today)
    end_dates, upcoming, unknown_later = _dated_iap_prices(territory_map, schedule, today)
    if unknown := [*unknown, *unknown_later]:
        raise _refused_schedule(
            IAP_TERRITORY_UNKNOWN_DETAIL.format(territories=", ".join(unknown)),
        )
    if stored and not prices:
        raise IAPScheduleUnsyncedError(IAP_PRICES_GONE_DETAIL)
    refreshed = await _mirror_rows(session, IAPPrice, iap.id, prices)
    # Release the write lock before the caller's slow write to Apple.
    await session.commit()
    return IAPApplyBase(refreshed, end_dates, upcoming)


async def assert_subscription_prices_synced(
    pricing: ASCPricingService,
    subscription: Subscription,
    requested: Iterable[str],
    stored: Collection[str],
) -> dict[str, tuple[float, str]]:
    """Refuse an apply to a territory whose price at Apple is not stored here.

    Returns the first price and its ISO start date for each requested territory
    where Apple holds only a later one: a sync stores nothing for it before then.

    ``requested`` and ``stored`` are alpha-2 codes. Apple is read only when a
    requested territory is not stored; one without a price there passes. A code
    we do not know cannot be checked and raises :class:`ASCRequestInvalidError`.
    """
    missing = sorted(set(requested) - set(stored))
    if not missing:
        return {}
    unknown = [code for code in missing if code not in ALPHA2_TO_ALPHA3]
    if unknown:
        raise ASCRequestInvalidError(
            TERRITORY_CODE_UNKNOWN_DETAIL.format(territories=named_territories(unknown)),
        )
    listed = await pricing.get_subscription_prices(
        subscription.asc_subscription_id, with_upcoming=True,
    )
    prices = {price["territory_code"]: price for price in listed}
    if None in prices:
        raise _refused_schedule(SUBSCRIPTION_PRICE_TERRITORY_MISSING_DETAIL)
    at_apple = {
        code: prices[ALPHA2_TO_ALPHA3[code]] for code in missing if ALPHA2_TO_ALPHA3[code] in prices
    }
    unsynced = [code for code, price in at_apple.items() if "starts_on" not in price]
    if unsynced:
        raise SubscriptionPricesUnsyncedError(
            SUBSCRIPTION_UNSYNCED_DETAIL.format(territories=named_territories(unsynced)),
        )
    return {code: (price["customer_price"], price["starts_on"]) for code, price in at_apple.items()}


def planned_change_notices(
    pricing: ASCPricingService,
    subscription: Subscription,
    applied: Mapping[str, date | None],
) -> list[str]:
    """Name the applied territories (alpha-2) whose new price a planned change will replace.

    ``applied`` holds the start date sent with each price, None for an undated one.
    Every price sent needs Apple's price list, so it has been read by now.
    """
    today = datetime.now(APPLE_PRICING_TZ).date()
    planned = {
        code: pricing.planned_price_change(
            subscription.asc_subscription_id, ALPHA2_TO_ALPHA3.get(code, code),
            after=start or today,
        )
        for code, start in sorted(applied.items())
    }
    return [
        SUBSCRIPTION_CHANGE_PLANNED_NOTICE.format(territory=code, date=start)
        for code, start in planned.items() if start
    ]


def not_tried(codes: list[str]) -> str:
    return NOT_TRIED_DETAIL.format(territories=named_territories(codes))


def named_territories(codes: list[str]) -> str:
    named = ", ".join(codes[:MAX_TERRITORIES_NAMED])
    if len(codes) > MAX_TERRITORIES_NAMED:
        named += f" and {len(codes) - MAX_TERRITORIES_NAMED} more"
    return named


async def store_applied_iap_prices(
    session: AsyncSession, iap_id: int, applied: dict[int, dict[str, Any]],
) -> None:
    """Write accepted price points (territory id → price) to the local rows.

    Apple has changed by now, so a failed save is logged, not raised.
    """
    if not applied:
        return
    try:
        rows = await _rows(session, IAPPrice, iap_id)
        _upsert_rows(session, IAPPrice, iap_id, rows, applied)
        await session.commit()
    except SQLAlchemyError:
        await session.rollback()
        logger.exception("Applied prices NOT saved for IAP %s", iap_id)


async def _rows[Row: (IAPPrice, SubscriptionPrice)](
    session: AsyncSession, model: type[Row], product_id: int,
) -> dict[int, Row]:
    # populate_existing: a row loaded before a slow Apple call may have changed
    # since, and SQLAlchemy skips the UPDATE of a value equal to the loaded one.
    result = await session.execute(
        select(model)
        .where(getattr(model, _PRODUCT_COLUMN[model]) == product_id)
        .execution_options(populate_existing=True)
    )
    return {row.territory_id: row for row in result.scalars()}


async def _mirror_rows[Row: (IAPPrice, SubscriptionPrice)](
    session: AsyncSession, model: type[Row], product_id: int, prices: dict[int, dict[str, Any]],
) -> list[Row]:
    rows = await _rows(session, model, product_id)
    for territory_id, row in rows.items():
        if territory_id not in prices:
            await session.delete(row)
    mirrored = _upsert_rows(session, model, product_id, rows, prices)
    await session.flush()
    return mirrored


def _apple_today() -> date:
    return datetime.now(APPLE_PRICING_TZ).date()


def _current_iap_prices(
    territory_map: Mapping[str, Territory], schedule: list[dict[str, Any]], today: date,
) -> tuple[dict[int, dict[str, Any]], list[str]]:
    """Prices in effect by territory id, and the codes we have no territory for."""
    prices: dict[int, dict[str, Any]] = {}
    unknown: list[str] = []
    for code, entry in _prices_in_effect(schedule, today).items():
        territory = territory_map.get(code)
        if territory is None:
            unknown.append(code)
        else:
            prices[territory.id] = entry
    return prices, unknown


def _dated_iap_prices(
    territory_map: Mapping[str, Territory], schedule: list[dict[str, Any]], today: date,
) -> tuple[dict[str, str], list[dict[str, Any]], list[str]]:
    """End dates of today's prices, the entries that start later, and unknown codes."""
    end_dates = {
        territory_map[code].code: entry["end_date"]
        for code, entry in _prices_in_effect(schedule, today).items()
        if entry.get("end_date") and code in territory_map
    }
    later = [entry for entry in schedule if _start_key(entry) > today.isoformat()]
    upcoming = _one_price_per_start([
        entry | {"territory_code": territory.code}
        for entry in later
        if (territory := territory_map.get(entry["territory_code"]))
    ])
    unknown = sorted({e["territory_code"] for e in later} - territory_map.keys())
    return end_dates, upcoming, unknown


def _one_price_per_start(planned: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """``planned`` without repeats; two different prices for one territory and day are refused."""
    by_start: dict[tuple[str, str], dict[str, Any]] = {}
    for entry in planned:
        code, start = entry["territory_code"], entry["start_date"]
        same_start = by_start.setdefault((code, start), entry)
        if any(same_start[key] != entry[key] for key in ("price_point_id", "end_date")):
            raise _refused_schedule(
                IAP_UPCOMING_AMBIGUOUS_DETAIL.format(territory=code, date=start),
            )
    return list(by_start.values())


def _refused_schedule(detail: str) -> ASCAPIError:
    return ASCAPIError(502, {"errors": [{"detail": detail}]})


def _start_key(entry: dict[str, Any]) -> str:
    """ISO start date; an undated entry sorts before every dated one."""
    return entry.get("start_date") or ""


def _prices_in_effect(
    schedule: list[dict[str, Any]], today: date,
) -> dict[str, dict[str, Any]]:
    """Apple's territory code → the entry that applies on ``today`` (Pacific day).

    A schedule also lists changes that have not started yet. An apply submits
    undated prices, so passing one of those on would put it live immediately.
    """
    today_key = today.isoformat()
    started: dict[str, list[dict[str, Any]]] = {}
    for entry in schedule:
        end = entry.get("end_date")
        if _start_key(entry) <= today_key and not (end and end <= today_key):
            started.setdefault(entry["territory_code"], []).append(entry)

    in_effect: dict[str, dict[str, Any]] = {}
    for code, entries in started.items():
        latest_start = max(_start_key(entry) for entry in entries)
        latest = [e for e in entries if _start_key(e) == latest_start]
        if len({e["price_point_id"] for e in latest}) > 1:
            raise _refused_schedule(IAP_PRICE_AMBIGUOUS_DETAIL.format(territory=code))
        in_effect[code] = latest[0]
    return in_effect


def _upsert_rows[Row: (IAPPrice, SubscriptionPrice)](
    session: AsyncSession,
    model: type[Row],
    product_id: int,
    rows: dict[int, Row],
    prices: dict[int, dict[str, Any]],
) -> list[Row]:
    now = datetime.now(timezone.utc)
    stored: list[Row] = []
    for territory_id, price in prices.items():
        row = rows.get(territory_id)
        if row is None:
            row = model(territory_id=territory_id, **{_PRODUCT_COLUMN[model]: product_id})
            session.add(row)
        row.customer_price = price["customer_price"]
        row.proceeds = price["proceeds"]
        row.price_point_id = price["price_point_id"]
        row.synced_at = now
        stored.append(row)
    return stored
