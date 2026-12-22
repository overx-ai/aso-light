"""The free trial that goes with a subscription price apply, shared by REST and MCP.

Apple has no worldwide offer and no update for one: a changed offer is deleted
and created again, per territory. A delete is live at once, so every one of
them needs Apple's own answer that it is right; local price rows never count.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, get_args

from app.data.territories import ALPHA2_TO_ALPHA3
from app.models.subscription import Subscription
from app.schemas.pricing import (
    IntroOfferApplyConfig,
    IntroOfferDuration,
    IntroOfferMode,
)
from app.services.asc.availability import ALPHA3_TO_ALPHA2, UPDATE_UNCONFIRMED_DETAIL
from app.services.asc.clone import _decode_offer_id
from app.services.asc.errors import ASCAPIError, asc_error_detail
from app.services.asc.pricing import APPLE_PRICING_TZ, ASCPricingService
from app.services.pricing.sync import (
    SUBSCRIPTION_PRICE_TERRITORY_MISSING_DETAIL,
    named_territories,
)

logger = logging.getLogger(__name__)

FREE_TRIAL: IntroOfferMode = "FREE_TRIAL"
OFFER_WRITE_CONCURRENCY = 2
# An offer for the monthly-with-commitment plan is separate from the one we create.
STANDARD_PLAN_TYPES = frozenset({None, "UPFRONT"})

OFFER_TERRITORY_MISSING_DETAIL = (
    "App Store Connect returned an introductory offer without its territory. "
    "No offer was changed."
)
READ_UNREADABLE_DETAIL = (
    "App Store Connect returned an unreadable answer. No offer was changed."
)
NO_PRICES_DETAIL = (
    "App Store Connect reports no prices for this subscription. "
    "Existing offers without a price were not removed."
)
NO_PRICE_IN_EFFECT_DETAIL = (
    "No territory has a price in effect today, so no free trial was applied."
)
LOST_DETAIL = "Left without a free trial: {territories} ({reason})."
MAYBE_LOST_DETAIL = (
    "May be left without an offer, check in App Store Connect: "
    "{territories} ({reason})."
)
UNCONFIRMED_DETAIL = (
    "Not confirmed, check in App Store Connect: {territories} ({reason})."
)
NOT_TRIED_DETAIL = "Kept the old offer after that failure: {territories}."
NOT_CREATED_DETAIL = "Free trial not created: {territories} ({reason})."
NOT_DELETED_DETAIL = "Existing offer could not be removed: {territories} ({reason})."
UNTOUCHED_DETAIL = "Left unchanged, check in App Store Connect: {territories}."


@dataclass
class FreeTrialResult:
    """Named after the ``PriceApplyResponse`` fields it fills."""

    intro_offer_synced: bool = False
    intro_offer_applied: int = 0
    intro_offer_kept: int = 0
    intro_offer_removed: int = 0
    intro_offer_failed: int = 0
    intro_offer_lost_territories: list[str] = field(default_factory=list)
    intro_offer_error: str | None = None


@dataclass
class _Plan:
    """Alpha-3 codes; ``replace`` and ``orphans`` map each to its offer id."""

    create: list[str] = field(default_factory=list)
    replace: dict[str, str] = field(default_factory=dict)
    orphans: dict[str, str] = field(default_factory=dict)
    untouched: list[str] = field(default_factory=list)
    kept: int = 0


async def apply_free_trial(
    pricing: ASCPricingService,
    subscription: Subscription,
    wanted: IntroOfferApplyConfig,
    requested: Collection[str],
    applied: Collection[str],
) -> FreeTrialResult:
    """Give every priced territory the wanted trial; call after the price writes.

    Alpha-2 codes: ``requested`` were sent a price in this apply, ``applied``
    are those Apple accepted.
    """
    asc_id = subscription.asc_subscription_id
    try:
        price_starts = await pricing.get_subscription_price_territories(asc_id)
        listed = await pricing.list_subscription_introductory_offers(asc_id)
    except (ASCAPIError, ValueError) as exc:
        error = _as_api_error(exc, READ_UNREADABLE_DETAIL)
        _log_failure("read prices and offers", subscription, None, error)
        return FreeTrialResult(intro_offer_error=asc_error_detail(error))
    if None in price_starts:
        return FreeTrialResult(
            intro_offer_error=SUBSCRIPTION_PRICE_TERRITORY_MISSING_DETAIL,
        )

    today = datetime.now(APPLE_PRICING_TZ).date().isoformat()
    offers: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for entry in listed:
        offer = entry["resource"]
        if _day(offer, "endDate", default=today) < today:
            continue
        territory = _territory(offer) or _territory_in_id(offer)
        if territory is None:
            return FreeTrialResult(intro_offer_error=OFFER_TERRITORY_MISSING_DETAIL)
        offers[territory].append(offer)

    just_applied = {ALPHA2_TO_ALPHA3[code] for code in applied}
    targets = just_applied | {
        code for code, start in price_starts.items() if start <= today
    }
    # A price whose answer was lost may exist, and an answer without the prices
    # just accepted is out of date: neither can prove a territory has none.
    can_prove_unpriced = bool(price_starts) and all(
        ALPHA2_TO_ALPHA3[code] in price_starts for code in requested
    )
    plan = _plan(
        offers, targets, set(price_starts), can_prove_unpriced, wanted, today,
    )

    notes: list[str] = []
    if not price_starts and (offers or not targets):
        notes.append(NO_PRICES_DETAIL)
    elif not targets:
        notes.append(NO_PRICE_IN_EFFECT_DETAIL)
    return await _execute(pricing, subscription, wanted, plan, notes)


def _plan(
    offers: dict[str, list[dict[str, Any]]],
    targets: set[str],
    priced_at_apple: set[str],
    can_prove_unpriced: bool,
    wanted: IntroOfferApplyConfig,
    today: str,
) -> _Plan:
    plan = _Plan()
    for territory in sorted(targets | offers.keys()):
        found = offers.get(territory, [])
        sole_offer = found[0] if len(found) == 1 else None
        standard = [offer for offer in found if _is_on_standard_plan(offer)]
        priced = territory in targets or territory in priced_at_apple
        deletable = sole_offer is not None and _is_understood(sole_offer, today)
        if territory not in ALPHA3_TO_ALPHA2:
            plan.untouched.append(territory)
        elif priced and len(standard) == 1 and _is_wanted(standard[0], wanted, today):
            plan.kept += 1
        elif territory in targets and not found:
            plan.create.append(territory)
        elif territory in targets and deletable:
            plan.replace[territory] = sole_offer["id"]
        elif not priced and deletable and can_prove_unpriced:
            plan.orphans[territory] = sole_offer["id"]
        else:
            plan.untouched.append(territory)
    return plan


async def _execute(
    pricing: ASCPricingService,
    subscription: Subscription,
    wanted: IntroOfferApplyConfig,
    plan: _Plan,
    notes: list[str],
) -> FreeTrialResult:
    result = FreeTrialResult(intro_offer_kept=plan.kept)
    problems: dict[tuple[str, str], list[str]] = defaultdict(list)
    slots = asyncio.Semaphore(OFFER_WRITE_CONCURRENCY)

    def report(template: str, territory: str, reason: str = "") -> None:
        problems[template, reason.rstrip(".")].append(_name(territory))

    def fail(
        action: str, territory: str, exc: ASCAPIError | ValueError,
        refused: str, unconfirmed: str,
    ) -> None:
        error = _as_api_error(exc, UPDATE_UNCONFIRMED_DETAIL)
        _log_failure(action, subscription, territory, error)
        result.intro_offer_failed += 1
        # After a timeout, a 5xx or an unreadable answer the write may be live.
        template = unconfirmed if error.status_code >= 500 else refused
        report(template, territory, asc_error_detail(error))
        if template in (LOST_DETAIL, MAYBE_LOST_DETAIL):
            result.intro_offer_lost_territories.append(_name(territory))

    async def create(
        territory: str,
        refused: str = NOT_CREATED_DETAIL,
        unconfirmed: str = UNCONFIRMED_DETAIL,
    ) -> None:
        try:
            await pricing.create_subscription_introductory_offer(
                subscription_id=subscription.asc_subscription_id,
                offer_mode=FREE_TRIAL,
                duration=wanted.duration,
                number_of_periods=wanted.number_of_periods,
                territory_id=territory,
            )
        except (ASCAPIError, ValueError) as exc:
            fail("create", territory, exc, refused, unconfirmed)
            return
        result.intro_offer_applied += 1

    async def delete(
        territory: str, offer_id: str, unconfirmed: str = UNCONFIRMED_DETAIL,
    ) -> bool:
        try:
            await pricing.delete_subscription_introductory_offer(offer_id)
        except (ASCAPIError, ValueError) as exc:
            fail("delete", territory, exc, NOT_DELETED_DETAIL, unconfirmed)
            return False
        logger.info(
            "Free trial: deleted offer %s of subscription %s, territory %s",
            offer_id, subscription.id, territory,
        )
        return True

    async def create_new(territory: str) -> None:
        async with slots:
            await create(territory)

    async def replace(territory: str, offer_id: str) -> None:
        async with slots:
            # Apple may refuse the new offer everywhere: stop before every
            # territory has lost its old one.
            if result.intro_offer_lost_territories:
                report(NOT_TRIED_DETAIL, territory)
                return
            if await delete(territory, offer_id, MAYBE_LOST_DETAIL):
                await create(territory, LOST_DETAIL, MAYBE_LOST_DETAIL)

    async def remove(territory: str, offer_id: str) -> None:
        async with slots:
            if await delete(territory, offer_id):
                result.intro_offer_removed += 1

    await asyncio.gather(*(replace(*item) for item in plan.replace.items()))
    await asyncio.gather(*(create_new(territory) for territory in plan.create))
    await asyncio.gather(*(remove(*item) for item in plan.orphans.items()))

    for territory in plan.untouched:
        report(UNTOUCHED_DETAIL, territory)
    notes = notes + [
        template.format(territories=named_territories(codes), reason=reason)
        for (template, reason), codes in problems.items()
    ]
    result.intro_offer_error = " ".join(notes) or None
    result.intro_offer_synced = result.intro_offer_applied > 0 or (
        plan.kept > 0 and not plan.create and not plan.replace
    )
    logger.info(
        "Free trial for subscription %s: kept=%d created=%d removed=%d "
        "failed=%d lost=%s untouched=%d",
        subscription.id, plan.kept, result.intro_offer_applied,
        result.intro_offer_removed, result.intro_offer_failed,
        result.intro_offer_lost_territories, len(plan.untouched),
    )
    return result


def _name(territory: str) -> str:
    return ALPHA3_TO_ALPHA2.get(territory, territory)


def _day(offer: dict[str, Any], attribute: str, default: str = "") -> str:
    return (offer.get("attributes") or {}).get(attribute) or default


def _territory(offer: dict[str, Any]) -> str | None:
    relation = (offer.get("relationships") or {}).get("territory") or {}
    return (relation.get("data") or {}).get("id")


def _territory_in_id(offer: dict[str, Any]) -> str | None:
    """Good enough to know a territory is taken, not to delete the offer."""
    decoded = _decode_offer_id(offer["id"])
    return ALPHA2_TO_ALPHA3.get(decoded.get("i")) if isinstance(decoded, dict) else None


def _is_on_standard_plan(offer: dict[str, Any]) -> bool:
    plan_type = (offer.get("attributes") or {}).get("targetSubscriptionPlanType")
    return plan_type in STANDARD_PLAN_TYPES


def _is_live_on_standard_plan(offer: dict[str, Any], today: str) -> bool:
    return _day(offer, "startDate") <= today and _is_on_standard_plan(offer)


def _is_wanted(
    offer: dict[str, Any], wanted: IntroOfferApplyConfig, today: str,
) -> bool:
    attributes = offer.get("attributes") or {}
    return _is_live_on_standard_plan(offer, today) and (
        attributes.get("offerMode"),
        attributes.get("duration"),
        attributes.get("numberOfPeriods"),
    ) == (FREE_TRIAL, wanted.duration, wanted.number_of_periods)


def _is_understood(offer: dict[str, Any], today: str) -> bool:
    attributes = offer.get("attributes") or {}
    return (
        _territory(offer) is not None
        and _is_live_on_standard_plan(offer, today)
        and attributes.get("offerMode") in get_args(IntroOfferMode)
        and attributes.get("duration") in get_args(IntroOfferDuration)
        and isinstance(attributes.get("numberOfPeriods"), int)
    )


def _as_api_error(exc: ASCAPIError | ValueError, unreadable: str) -> ASCAPIError:
    """The client lets a 2xx body that is not JSON escape as a ``ValueError``."""
    if isinstance(exc, ASCAPIError):
        return exc
    return ASCAPIError(502, {"errors": [{"detail": unreadable}]})


def _log_failure(
    action: str, subscription: Subscription, territory: str | None, exc: ASCAPIError,
) -> None:
    logger.warning(
        "Free trial: failed to %s for subscription %s, territory %s "
        "(status %d): %s | apple_body=%s",
        action, subscription.id, territory, exc.status_code, exc.message,
        exc.response_body,
    )
