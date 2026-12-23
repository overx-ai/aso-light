"""Clone-and-version-bump service for ASC subscriptions and IAPs.

Apple's ``productId`` is immutable, and subs that are stuck in
``WAITING_FOR_REVIEW`` block new app version submission. The fix is to
mint a new product (``original_id_v2``) with all the same metadata,
prices, intro offers, and screenshot — then submit the new product for
review while taking the old one off sale.

This module orchestrates the recreate. Each step is independent so a
partial failure (e.g. one localization rejected) leaves the operation
in ``partial`` state and exposes a per-step retry.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.data.territories import ALPHA2_TO_ALPHA3
from app.models.clone_operation import CloneOperation
from app.models.iap import InAppPurchase
from app.models.subscription import Subscription, SubscriptionGroup
from app.services.asc.errors import (
    ASCAnswerUnreadableError,
    ASCAPIError,
    ASCNetworkError,
    asc_error_detail,
    is_outage,
)
from app.services.asc.price_point_cache import compute_price_point_id, decode_tier_num
from app.services.asc.pricing import (
    APPLE_PRICING_TZ,
    STANDARD_PLAN_TYPES,
    ASCPricingService,
)
from app.services.pricing.sync import (
    _one_price_per_start,
    _prices_in_effect,
    named_territories,
    not_tried,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# productId version-suffix helpers
# ---------------------------------------------------------------------------


_DOT_VERSION_SUFFIX_RE = re.compile(r"^(?P<base>.+)\.v(?P<n>\d+)$")
_UNDERSCORE_VERSION_SUFFIX_RE = re.compile(r"^(?P<base>.+?)_v(?P<n>\d+)$")


def next_versioned_product_id(product_id: str) -> str:
    """Return the next version suffix for a productId, bumping in place.

    Recognized suffix styles:

    * ``.v{n}``  -> ``.v{n+1}``     e.g. ``app.pro.v2``  -> ``app.pro.v3``
    * ``_v{n}``  -> ``_v{n+1}``     e.g. ``app.pro_v2``  -> ``app.pro_v3``
    * no suffix  -> ``.v2``         e.g. ``app.pro``     -> ``app.pro.v2``

    Default for a fresh bump is ``.v2`` (dot-style). Pre-existing
    ``_v{n}`` ids keep bumping as ``_v{n+1}`` so we never mix styles
    within a single productId lineage.
    """
    match = _DOT_VERSION_SUFFIX_RE.match(product_id)
    if match is not None:
        return f"{match.group('base')}.v{int(match.group('n')) + 1}"
    match = _UNDERSCORE_VERSION_SUFFIX_RE.match(product_id)
    if match is not None:
        return f"{match.group('base')}_v{int(match.group('n')) + 1}"
    return f"{product_id}.v2"


# ---------------------------------------------------------------------------
# Step status helper
# ---------------------------------------------------------------------------


ARCHIVE_SKIPPED_DETAIL = "earlier steps failed"
PRODUCT_ID_TAKEN_DETAIL = (
    "A product with this ID already exists, and there is no record that a clone of this source "
    "made it, so nothing was changed. Choose another product ID."
)
PRICE_STARTS_LATER_DETAIL = (
    "The old product's first price there starts on {date}, which a clone does not copy. "
    "Add it to the new product in App Store Connect, then retry."
)
PRICE_DIFFERS_DETAIL = (
    "The new product already has other prices, which a clone does not change: {countries}. "
    "Correct them in App Store Connect, then retry. If they are intended and no other price "
    "error is listed, clone to the same product ID again in the web window or by REST, with the "
    "same archive and RevenueCat options, but without prices and any other part that the new "
    "product already has."
)
IAP_PRICES_DIFFER_DETAIL = (
    "The new product already has prices that differ from the old one's, so none was changed: "
    "{countries}. Correct them in App Store Connect, then retry. If they are intended, leave "
    "them and finish the other failed steps: a retry after Apple approves the new product goes "
    "on without this one."
)
PRICE_TERRITORY_MISSING_DETAIL = "Apple returned a price without its country."
SCREENSHOT_NOT_COPIED_DETAIL = "source screenshot could not be downloaded"
OFFER_WITHOUT_COUNTRY_DETAIL = (
    "Apple did not name the country of an offer ({mode}, {duration}), so it was not copied. "
    "If a retry says the same, add the offers the new product lacks in App Store Connect, then "
    "clone to the same product ID again without introductory offers."
)
OFFERS_ENDED_NOTE = "{count} ended offer(s) not copied."
OFFERS_OTHER_PLAN_NOTE = (
    "Offers for the monthly plan are not copied; create them in App Store Connect: "
    "{territories}."
)
MONTHLY_PLAN_STEP = "monthly_plan"
ARCHIVE_WAITS_FOR_PLAN_DETAIL = "the new product may lack a monthly plan that the old one sells"
MONTHLY_PLAN_NOT_COPIED_DETAIL = (
    "The old product also sells a monthly plan with a 12-month commitment, and the new one "
    "does not. Create that plan and its offers for the new product in App Store Connect."
)
MONTHLY_PLAN_FEWER_COUNTRIES_DETAIL = (
    "The new product does not sell the monthly plan with a 12-month commitment in every country "
    "where the old one does. Add these in App Store Connect: {countries}."
)
MONTHLY_PLAN_STILL_ON_SALE_DETAIL = (
    "The old product still sells its monthly plan in {countries}. Take that plan off sale in "
    "App Store Connect, then retry."
)
MONTHLY_PLAN_UNKNOWN_DETAIL = (
    "Could not read whether the old product sells a monthly plan that the new one lacks. "
    "Check both in App Store Connect: a clone does not copy that plan."
)
# Skips that a later run can turn into a copy. Every other skip is final: there was
# nothing to copy, or it has to be done in App Store Connect.
REPAIRABLE_SKIP_DETAILS = frozenset({
    ARCHIVE_SKIPPED_DETAIL,
    ARCHIVE_WAITS_FOR_PLAN_DETAIL,
})

# Apple's ``state`` of a subscription and of an in-app purchase once it may be sold.
ASC_PRODUCT_APPROVED = "APPROVED"
_PAST_REVIEW_STATES = frozenset({
    ASC_PRODUCT_APPROVED,
    "PENDING_BINARY_APPROVAL",
    "DEVELOPER_REMOVED_FROM_SALE",
    "REMOVED_FROM_SALE",
})
_TARGET_SCOPES = (
    "group_availability", "localizations", "price_schedule", "intro_offers", "screenshot",
)


def _step(name: str, status: str = "pending", **extra: Any) -> dict:
    out = {"name": name, "status": status}
    out.update(extra)
    return out


def _with_product_id(products: list[dict], product_id: str) -> dict | None:
    return next(
        (p for p in products if (p.get("attributes") or {}).get("productId") == product_id), None,
    )


def _refused(
    steps: list[dict], errors: list[str], detail: str, target_asc_id: str | None,
) -> dict:
    steps[-1] = _step(steps[-1]["name"], "failed", detail=detail)
    errors.append(f"{steps[-1]['name']}: {detail}")
    return {"steps": steps, "errors": errors, "target_asc_id": target_asc_id}


def _made_detail(asc_id: str) -> str:
    return f"asc_id={asc_id}"


async def _made_by_earlier_run(
    session: AsyncSession, operation: CloneOperation, asc_id: str,
) -> bool:
    """Whether an earlier run of this clone made the product.

    The stored id alone is no proof: until bug 123 a run also stored the id of a product
    it had only found. A run that died after the create has the id, but no steps.
    """
    runs = await session.scalars(
        select(CloneOperation.asc_steps_json).where(
            CloneOperation.app_id == operation.app_id,
            CloneOperation.source_kind == operation.source_kind,
            CloneOperation.source_asc_id == operation.source_asc_id,
            CloneOperation.target_product_id == operation.target_product_id,
            CloneOperation.target_asc_id == asc_id,
        )
    )
    return any(
        not steps or any(step.get("detail") == _made_detail(asc_id) for step in steps)
        for steps in runs
    )


async def _refuse_existing(
    session: AsyncSession, operation: CloneOperation, existing: dict,
    scope: dict, steps: list[dict], errors: list[str],
) -> dict | None:
    """The clone result that stops a run onto a product it must not change."""
    if not await _made_by_earlier_run(session, operation, existing["id"]):
        return _refused(steps, errors, PRODUCT_ID_TAKEN_DETAIL, None)
    return _refuse_past_review(existing, scope, steps, errors)


async def _made_despite_error(
    exc: ASCAPIError,
    list_products: Callable[[str], Awaitable[list[dict]]],
    parent_id: str,
    product_id: str,
) -> str | None:
    """The id of the product a failed create made after all, its answer being lost.

    A 4xx is Apple's refusal: a product that is there now was made by someone else.
    """
    if exc.status_code < 500:
        return None
    try:
        made = _with_product_id(await list_products(parent_id), product_id)
    except ASCAPIError:
        return None
    return made and made["id"]


async def _store_target(
    session: AsyncSession, operation: CloneOperation, asc_id: str,
) -> None:
    """Committed at once: without the id, a run that dies later could not be continued."""
    operation.target_asc_id = asc_id
    await session.commit()


def _refuse_past_review(
    existing: dict, scope: dict, steps: list[dict], errors: list[str],
) -> dict | None:
    """The clone result that stops a run onto a product Apple has already approved.

    The copy steps replace its availability and screenshot, which would hit a live product.
    """
    state = (existing.get("attributes") or {}).get("state")
    if state not in _PAST_REVIEW_STATES or not any(
        scope.get(name, True) for name in _TARGET_SCOPES
    ):
        return None
    detail = (
        f"already exists and is past Apple's review ({state}), so nothing on it was "
        f"changed; to finish an earlier swap, retry that operation"
    )
    return _refused(steps, errors, detail, existing["id"]) | {"archive_status": "skipped"}


def _decode_offer_id(offer_id: str) -> dict[str, Any]:
    """Decode Apple's opaque introductory-offer ID.

    Apple does NOT populate ``relationships.territory`` or
    ``relationships.subscriptionPricePoint`` on most intro-offer
    list responses, but encodes both into the offer's id as a
    base64-padded JSON blob: ``{"s":sub,"d":epoch,"i":alpha2,"t":tier,"p":price}``.
    Returns ``{}`` on any decode failure (caller decides how to react).
    """
    try:
        padded = offer_id + "=" * (-len(offer_id) % 4)
        decoded = json.loads(base64.b64decode(padded).decode("utf-8"))
    except (ValueError, TypeError, json.JSONDecodeError):
        return {}
    return decoded if isinstance(decoded, dict) else {}


def related_offer_territory(offer: dict[str, Any]) -> str | None:
    """The alpha-3 territory Apple names for the offer."""
    relation = (offer.get("relationships") or {}).get("territory") or {}
    return (relation.get("data") or {}).get("id")


def offer_territory(offer: dict[str, Any]) -> str | None:
    """Alpha-3. The one in the id is good enough to know a territory is taken or to copy the
    offer, not to delete it."""
    return related_offer_territory(offer) or ALPHA2_TO_ALPHA3.get(
        _decode_offer_id(offer.get("id", "")).get("i"),
    )


def _offer_attribute(offer: dict[str, Any], name: str) -> Any:
    return (offer.get("attributes") or {}).get(name)


def is_on_standard_plan(offer: dict[str, Any]) -> bool:
    return _offer_attribute(offer, "targetSubscriptionPlanType") in STANDARD_PLAN_TYPES


def offer_has_ended(offer: dict[str, Any], today: str) -> bool:
    """``today`` is the ISO day on Apple's pricing calendar; the end date itself still counts."""
    return (_offer_attribute(offer, "endDate") or today) < today


def _apple_today() -> str:
    return datetime.now(APPLE_PRICING_TZ).date().isoformat()


def offers_to_copy(listed: list[dict]) -> tuple[list[dict], str | None]:
    """The offers a clone can recreate, and a note on those it leaves out."""
    today = _apple_today()
    current = [entry for entry in listed if not offer_has_ended(entry["resource"], today)]
    copied = [entry for entry in current if is_on_standard_plan(entry["resource"])]
    notes = []
    if ended := len(listed) - len(current):
        notes.append(OFFERS_ENDED_NOTE.format(count=ended))
    other_plan = sorted({
        offer_territory(entry["resource"]) or "?"
        for entry in current if not is_on_standard_plan(entry["resource"])
    })
    if other_plan:
        notes.append(OFFERS_OTHER_PLAN_NOTE.format(territories=", ".join(other_plan)))
    return copied, " ".join(notes) or None


def _is_same_amount(a: float, b: float) -> bool:
    return abs(float(a) - float(b)) < 0.005


async def _find_target_price_point_id(
    pricing: ASCPricingService,
    target_asc_sub_id: str,
    territory_alpha3: str,
    target_customer_price: float,
) -> str | None:
    """Look up the new sub's ``price_point_id`` for one (territory, price).

    Apple's price-point IDs encode the *source* sub, so cloned IDs are
    invalid on the target. We resolve the target's equivalent by listing
    its price points filtered by territory and matching customer price.
    Returns ``None`` when no point in the target sub lands within
    half-a-cent of the source's customer price.
    """
    points = await pricing.get_price_points(
        target_asc_sub_id, territory_code=territory_alpha3,
    )
    for p in points:
        if _is_same_amount(p.get("customer_price", 0), target_customer_price):
            return p.get("price_point_id")
    return None


# ---------------------------------------------------------------------------
# Subscription cloner
# ---------------------------------------------------------------------------



def _retry_post_once(exc: ASCAPIError) -> bool:
    # Without an answer, or with an unreadable one, the POST may have landed; re-sending could duplicate it.
    return exc.status_code >= 500 and not isinstance(exc, (ASCNetworkError, ASCAnswerUnreadableError))

class SubscriptionCloner:
    def __init__(
        self,
        pricing: ASCPricingService,
        session: AsyncSession,
        app_id: int,
        app_asc_id: str,
        operation: CloneOperation,
    ):
        self.pricing = pricing
        self.session = session
        self.operation = operation
        self.app_id = app_id
        self.app_asc_id = app_asc_id

    async def _has_territories(self, asc_subscription_id: str) -> bool:
        try:
            return bool(
                await self.pricing.list_subscription_availability(
                    asc_subscription_id,
                )
            )
        except ASCAPIError:
            return False

    async def _monthly_plan_gap(self, source_asc_id: str, new_asc_id: str) -> tuple[bool, str | None]:
        """Whether the old product sells the monthly plan, and what the new one lacks of it."""
        try:
            old = await self.pricing.monthly_plan_territories(source_asc_id)
            new = await self.pricing.monthly_plan_territories(new_asc_id, on=_apple_today()) if old else set()
        except ASCAPIError as exc:
            logger.warning(
                "Monthly plan of %s or %s could not be read: %s", source_asc_id, new_asc_id, exc,
            )
            return True, MONTHLY_PLAN_UNKNOWN_DETAIL
        if not old - new:
            return bool(old), None
        if not new:
            return True, MONTHLY_PLAN_NOT_COPIED_DETAIL
        return True, MONTHLY_PLAN_FEWER_COUNTRIES_DETAIL.format(
            countries=named_territories(sorted(old - new)),
        )

    async def _copy_prices(
        self, source_asc_id: str, new_asc_id: str, step: dict, errors: list[str],
    ) -> None:
        """Give the target every current price of the source that it lacks, and compare the rest.

        Raises when either product cannot be read; anything else goes to ``errors``.
        """
        prices = await self.pricing.get_subscription_prices(source_asc_id, with_upcoming=True)
        target = {
            price["territory_code"]: price
            for price in await self.pricing.get_subscription_prices(new_asc_id, with_upcoming=True)
        }
        # A price without its country proves nothing about the country of the source's.
        target.pop(None, None)

        step.update(completed=0, total=len(prices))
        different = []
        outage = False
        left = []
        for price in prices:
            code = price["territory_code"]
            held = target.get(code)
            starts_on = price.get("starts_on")
            if held and (starts_on or "starts_on" not in held):
                if _is_same_amount(held["customer_price"], price["customer_price"]):
                    step["completed"] += 1
                else:
                    different.append(f"{code} ({held['customer_price']} instead of {price['customer_price']})")
                continue
            if starts_on:
                problem = PRICE_STARTS_LATER_DETAIL.format(date=starts_on)
            elif outage and code:
                left.append(code)
                continue
            else:
                try:
                    problem = await self._copy_price(new_asc_id, code, price["customer_price"])
                except ASCAPIError as exc:
                    outage = True
                    problem = asc_error_detail(exc)
            if problem:
                errors.append(f"prices[{code}]: {problem}")
            else:
                step["completed"] += 1
        if left:
            errors.append(f"prices: {not_tried(left)}")
        if different:
            errors.append(f"prices: {PRICE_DIFFERS_DETAIL.format(countries=named_territories(different))}")
        step["status"] = "done" if step["completed"] == step["total"] else "partial"

    async def _copy_price(
        self, new_asc_id: str, alpha3: str | None, customer_price: float,
    ) -> str | None:
        """Set one price on the target; why it failed, or None. Raises when Apple is down."""
        if alpha3 is None:
            return PRICE_TERRITORY_MISSING_DETAIL
        writing = False
        try:
            price_point_id = await _find_target_price_point_id(
                self.pricing, new_asc_id, alpha3, customer_price,
            )
            if price_point_id is None:
                return f"no price point for {customer_price} on target sub"
            writing = True
            try:
                await self.pricing.create_subscription_price(
                    subscription_id=new_asc_id, price_point_id=price_point_id,
                )
            except ASCAPIError as exc:
                if not _retry_post_once(exc):
                    raise
                await asyncio.sleep(1.0)
                await self.pricing.create_subscription_price(
                    subscription_id=new_asc_id, price_point_id=price_point_id,
                )
        except ASCAPIError as exc:
            if is_outage(exc, create=writing):
                raise
            return asc_error_detail(exc)
        return None

    async def clone(
        self,
        source: Subscription,
        new_product_id: str,
        new_name: str | None,
        scope: dict,
    ) -> dict:
        """Run the clone. Returns dict with new sub + step statuses.

        Idempotent: if an earlier run of this clone already made the new
        productId, we resume from the next step.
        """
        steps: list[dict] = []
        errors: list[str] = []
        new_asc_id: str | None = None

        # Step 1: read source detail from ASC + DB
        steps.append(_step("read_source", "running"))
        try:
            detail = await self.pricing.get_subscription_detail(
                source.asc_subscription_id,
            )
            attrs = detail.get("attributes", {})
            period = attrs.get("subscriptionPeriod") or "ONE_MONTH"
            family_sharable = bool(attrs.get("familySharable", False))
            group_level = int(attrs.get("groupLevel", 1))
            review_note = attrs.get("reviewNote")
            # ASC requires the subscription reference name to be unique
            # within an app, and the source sub still holds its old name
            # at create-time. Default to the bumped productId (always
            # globally unique) when the caller didn't override.
            effective_name = new_name or new_product_id
            steps[-1] = _step(
                "read_source", "done",
                detail=(
                    f"period={period} familySharable={family_sharable} "
                    f"groupLevel={group_level}"
                ),
            )
        except ASCAPIError as exc:
            steps[-1] = _step("read_source", "failed", detail=asc_error_detail(exc))
            errors.append(f"read_source: {asc_error_detail(exc)}")
            return {
                "steps": steps, "errors": errors, "target_asc_id": None,
            }

        # Group lookup
        result = await self.session.execute(
            select(SubscriptionGroup).where(
                SubscriptionGroup.id == source.group_id,
            )
        )
        group = result.scalar_one()

        # Step 2: idempotency check — does target product_id already exist?
        steps.append(_step("create_subscription", "running"))
        existing = _with_product_id(
            await self.pricing.list_subscriptions(group.asc_group_id), new_product_id,
        )
        if existing is not None:
            if refused := await _refuse_existing(
                self.session, self.operation, existing, scope, steps, errors,
            ):
                return refused
            new_asc_id = existing["id"]
            steps[-1] = _step(
                "create_subscription", "done",
                detail=(
                    f"already exists asc_id={new_asc_id} "
                    f"(idempotent re-run)"
                ),
            )
        if new_asc_id is None:
            try:
                created = await self.pricing.create_subscription(
                    group_id=group.asc_group_id,
                    product_id=new_product_id,
                    name=effective_name,
                    period=period,
                    family_sharable=family_sharable,
                    group_level=group_level,
                    review_note=review_note,
                )
                new_asc_id = created.get("data", {}).get("id")
                if new_asc_id is None:
                    raise ASCAPIError(500, {
                        "errors": [{"detail": "ASC returned no id"}],
                    })
            except ASCAPIError as exc:
                new_asc_id = await _made_despite_error(
                    exc, self.pricing.list_subscriptions, group.asc_group_id, new_product_id,
                )
                if new_asc_id is None:
                    return _refused(steps, errors, asc_error_detail(exc), None)
            steps[-1] = _step(
                "create_subscription", "done",
                detail=_made_detail(new_asc_id),
            )
            await _store_target(self.session, self.operation, new_asc_id)

        # Persist new local Subscription row
        result = await self.session.execute(
            select(Subscription).where(
                Subscription.asc_subscription_id == new_asc_id,
            )
        )
        new_local = result.scalar_one_or_none()
        if new_local is None:
            new_local = Subscription(
                group_id=group.id,
                asc_subscription_id=new_asc_id,
                name=effective_name,
                product_id=new_product_id,
            )
            self.session.add(new_local)
            await self.session.flush()

        # Step 3: availability (mirror source territories)
        if scope.get("group_availability", True):
            steps.append(_step("availability", "running"))
            try:
                source_territories = await (
                    self.pricing.list_subscription_availability(
                        source.asc_subscription_id,
                    )
                )
                if source_territories:
                    await self.pricing.create_subscription_availability(
                        subscription_id=new_asc_id,
                        available_alpha3_codes=source_territories,
                    )
                    steps[-1] = _step(
                        "availability", "done",
                        detail=f"{len(source_territories)} territories",
                    )
                else:
                    steps[-1] = _step(
                        "availability", "skipped",
                        detail="source had no territories",
                    )
            except ASCAPIError as exc:
                # A 409 is "already exists" on a re-run only if the target
                # really holds territories; Apple also answers 409 to a
                # rejected territory list, which leaves it on sale nowhere.
                if exc.status_code == 409 and await self._has_territories(
                    new_asc_id,
                ):
                    steps[-1] = _step(
                        "availability", "skipped",
                        detail="already exists (idempotent)",
                    )
                else:
                    steps[-1] = _step(
                        "availability", "failed", detail=asc_error_detail(exc),
                    )
                    errors.append(f"availability: {asc_error_detail(exc)}")

        # Step 4: localizations
        if scope.get("localizations", True):
            try:
                source_locs = await (
                    self.pricing.list_subscription_localizations(
                        source.asc_subscription_id,
                    )
                )
                target_locs = await (
                    self.pricing.list_subscription_localizations(new_asc_id)
                )
                target_locales = {
                    (loc.get("attributes") or {}).get("locale")
                    for loc in target_locs
                }
                steps.append(_step(
                    "localizations", "running",
                    completed=0, total=len(source_locs),
                ))
                for loc in source_locs:
                    a = loc.get("attributes") or {}
                    locale = a.get("locale")
                    if not locale or locale in target_locales:
                        steps[-1]["completed"] += 1
                        continue
                    try:
                        await (
                            self.pricing.create_subscription_localization(
                                subscription_id=new_asc_id,
                                locale=locale,
                                name=a.get("name") or "",
                                description=a.get("description") or "",
                            )
                        )
                        steps[-1]["completed"] += 1
                    except ASCAPIError as exc:
                        errors.append(f"localizations[{locale}]: {asc_error_detail(exc)}")
                steps[-1]["status"] = (
                    "done"
                    if steps[-1]["completed"] == steps[-1]["total"]
                    else "partial"
                )
            except ASCAPIError as exc:
                steps.append(_step(
                    "localizations", "failed", detail=asc_error_detail(exc),
                ))
                errors.append(f"localizations: {asc_error_detail(exc)}")

        # Step 5: prices, read from Apple: the local copy can be old or lack countries
        if scope.get("price_schedule", True):
            steps.append(_step("prices", "running"))
            try:
                await self._copy_prices(
                    source.asc_subscription_id, new_asc_id, steps[-1], errors,
                )
            except ASCAPIError as exc:
                steps[-1] = _step("prices", "failed", detail=asc_error_detail(exc))
                errors.append(f"prices: {asc_error_detail(exc)}")

        # Step 6: intro offers
        # Same price-point remap as Step 5. Source startDate is often
        # in the past on long-running subs — Apple rejects past dates,
        # so we null those out (Apple treats null as "effective now").
        # Never do that to an end date: null there means "never ends".
        # Idempotent: skip an offer the target already has. The end date
        # tells a current offer from the one that follows it.
        if scope.get("intro_offers", True):
            try:
                offers, left_out = offers_to_copy(
                    await self.pricing.list_subscription_introductory_offers(
                        source.asc_subscription_id,
                    )
                )
                today = _apple_today()
                target_offer_keys: set[tuple[str, str, str | None]] = set()
                try:
                    target_offers = await (
                        self.pricing
                        .list_subscription_introductory_offers(new_asc_id)
                    )
                    for to in offers_to_copy(target_offers)[0]:
                        taken = offer_territory(to["resource"])
                        tmode = _offer_attribute(to["resource"], "offerMode")
                        if taken and tmode:
                            target_offer_keys.add(
                                (taken, tmode, _offer_attribute(to["resource"], "endDate")),
                            )
                except ASCAPIError as exc:
                    # Probe failure is non-fatal — duplicates that already
                    # exist on the target will surface as 409 below.
                    logger.debug(
                        "intro_offers: failed to probe existing offers "
                        "for %s: %s",
                        new_asc_id, exc,
                    )
                steps.append(_step(
                    "intro_offers", "running",
                    completed=0, total=len(offers),
                    **({"detail": left_out} if left_out else {}),
                ))
                outage = False
                left = []
                for entry in offers:
                    res = entry["resource"]
                    a = res.get("attributes", {})
                    offer_mode = a.get("offerMode")
                    start = a.get("startDate")
                    end = a.get("endDate")

                    territory_alpha3 = offer_territory(res)
                    if territory_alpha3 is None:
                        errors.append("intro_offers: " + OFFER_WITHOUT_COUNTRY_DETAIL.format(
                            mode=offer_mode, duration=a.get("duration"),
                        ))
                        continue
                    # The id also encodes the source customer price.
                    decoded = _decode_offer_id(res.get("id", ""))
                    try:
                        source_price = float(decoded.get("p") or 0)
                    except (TypeError, ValueError):
                        source_price = 0.0

                    if (territory_alpha3, offer_mode, end) in target_offer_keys:
                        steps[-1]["completed"] += 1
                        continue

                    if outage:
                        left.append(territory_alpha3)
                        continue

                    target_pp_id: str | None = None
                    if offer_mode != "FREE_TRIAL":
                        # Paid offers need a price point on the new sub.
                        if source_price <= 0:
                            errors.append(
                                f"intro_offers[{territory_alpha3}]: missing price on source"
                            )
                            continue
                        try:
                            target_pp_id = await _find_target_price_point_id(
                                self.pricing,
                                new_asc_id,
                                territory_alpha3,
                                source_price,
                            )
                        except ASCAPIError as exc:
                            outage = is_outage(exc)
                            errors.append(
                                f"intro_offers[{territory_alpha3}]: {asc_error_detail(exc)}"
                            )
                            continue
                        if target_pp_id is None:
                            errors.append(
                                f"intro_offers[{territory_alpha3}]: no price "
                                f"point for {source_price} on target sub"
                            )
                            continue

                    try:
                        await (
                            self.pricing
                            .create_subscription_introductory_offer(
                                subscription_id=new_asc_id,
                                offer_mode=offer_mode,
                                duration=a.get("duration"),
                                number_of_periods=int(
                                    a.get("numberOfPeriods", 1),
                                ),
                                territory_id=territory_alpha3,
                                price_point_id=target_pp_id,
                                start_date=start if start and start >= today else None,
                                end_date=end,
                            )
                        )
                        steps[-1]["completed"] += 1
                    except ASCAPIError as exc:
                        outage = is_outage(exc, create=True)
                        errors.append(
                            f"intro_offers[{territory_alpha3}]: {asc_error_detail(exc)}"
                        )
                if left:
                    errors.append(f"intro_offers: {not_tried(list(dict.fromkeys(left)))}")
                steps[-1]["status"] = (
                    "done"
                    if steps[-1]["completed"] == steps[-1]["total"]
                    else "partial"
                )
            except ASCAPIError as exc:
                steps.append(_step(
                    "intro_offers", "failed", detail=asc_error_detail(exc),
                ))
                errors.append(f"intro_offers: {asc_error_detail(exc)}")

        # Step 7: review screenshot
        # Apple's screenshot upload occasionally returns a generic 5xx;
        # one retry after a short backoff usually clears it.
        if scope.get("screenshot", True):
            steps.append(_step("screenshot", "running"))
            try:
                src_shot = await self.pricing.get_subscription_review_screenshot(
                    source.asc_subscription_id,
                )
                if src_shot is None:
                    steps[-1] = _step(
                        "screenshot", "skipped",
                        detail="no source screenshot",
                    )
                else:
                    file_bytes = await _download_screenshot_asset(src_shot)
                    if file_bytes is None:
                        steps[-1] = _step(
                            "screenshot", "failed",
                            detail=SCREENSHOT_NOT_COPIED_DETAIL,
                        )
                        errors.append(
                            f"screenshot: {SCREENSHOT_NOT_COPIED_DETAIL}"
                        )
                    else:
                        # Always derive a clean filename from the new
                        # productId. Apple's reserve endpoint 500s on
                        # filenames without an extension (legacy review
                        # screenshots are sometimes stored as just
                        # "SOURCE"), so don't trust the source's value.
                        file_name = (
                            f"{new_product_id.replace('.', '_')}.png"
                        )
                        last_exc: ASCAPIError | None = None
                        for attempt in range(2):
                            try:
                                await (
                                    self.pricing
                                    .upload_subscription_review_screenshot(
                                        subscription_id=new_asc_id,
                                        file_name=file_name,
                                        file_bytes=file_bytes,
                                    )
                                )
                                last_exc = None
                                break
                            except ASCAPIError as exc:
                                last_exc = exc
                                if not _retry_post_once(exc) or attempt == 1:
                                    break
                                await asyncio.sleep(2.0)
                        if last_exc is not None:
                            raise last_exc
                        steps[-1] = _step(
                            "screenshot", "done",
                            detail=f"{len(file_bytes)} bytes",
                        )
            except ASCAPIError as exc:
                steps[-1] = _step("screenshot", "failed", detail=asc_error_detail(exc))
                errors.append(f"screenshot: {asc_error_detail(exc)}")

        # Step 8: the monthly plan is not copied, only reported
        sold_monthly, missing_plan = await self._monthly_plan_gap(
            source.asc_subscription_id, new_asc_id,
        )
        if missing_plan:
            steps.append(_step(MONTHLY_PLAN_STEP, "skipped", detail=missing_plan))

        # Step 9: archive source by removing all territories
        # ``subscriptionAvailabilities`` does not allow PATCH — Apple only
        # accepts CREATE / GET_INSTANCE. Posting a fresh record with an
        # empty territory list replaces the existing availability,
        # taking the source off sale (existing subscribers keep access).
        archive_status = "skipped"
        if scope.get("auto_archive", False) and errors:
            # The new product is incomplete, so the old one must stay on sale.
            steps.append(_step(
                "archive_source", "skipped", detail=ARCHIVE_SKIPPED_DETAIL,
            ))
        elif scope.get("auto_archive", False) and missing_plan:
            steps.append(_step(
                "archive_source", "skipped", detail=ARCHIVE_WAITS_FOR_PLAN_DETAIL,
            ))
        elif scope.get("auto_archive", False):
            steps.append(_step("archive_source", "running"))
            try:
                await self.pricing.create_subscription_availability(
                    subscription_id=source.asc_subscription_id,
                    available_alpha3_codes=[],
                    available_in_new_territories=False,
                )
                # Apple does not say whether that also ends the sale of the monthly plan.
                still_sold = sold_monthly and await self.pricing.monthly_plan_territories(
                    source.asc_subscription_id,
                )
                if still_sold:
                    raise ASCAPIError(409, {"errors": [{
                        "detail": MONTHLY_PLAN_STILL_ON_SALE_DETAIL.format(
                            countries=named_territories(sorted(still_sold)),
                        ),
                    }]})
                archive_status = "done"
                steps[-1] = _step(
                    "archive_source", "done",
                    detail=(
                        "source removed from sale (existing subscribers "
                        "unaffected)"
                    ),
                )
            except ASCAPIError as exc:
                archive_status = "failed"
                steps[-1] = _step(
                    "archive_source", "failed", detail=asc_error_detail(exc),
                )
                errors.append(f"archive_source: {asc_error_detail(exc)}")

        return {
            "steps": steps,
            "errors": errors,
            "target_asc_id": new_asc_id,
            "target_local_id": new_local.id if new_local else None,
            "archive_status": archive_status,
        }


# ---------------------------------------------------------------------------
# IAP cloner
# ---------------------------------------------------------------------------


def _schedule_keys(entries: list[dict]) -> set[tuple]:
    """What makes two prices of different products the same: the id names the product too.

    Apple may leave out an end date on which the territory's next price starts.
    """
    starts = {(entry["territory_code"], entry["start_date"]) for entry in entries}
    return {
        (
            entry["territory_code"], decode_tier_num(entry["price_point_id"]), entry["start_date"],
            None if (entry["territory_code"], entry["end_date"]) in starts else entry["end_date"],
        )
        for entry in entries
    }


class IAPCloner:
    def __init__(
        self,
        pricing: ASCPricingService,
        session: AsyncSession,
        app_id: int,
        app_asc_id: str,
        operation: CloneOperation,
    ):
        self.pricing = pricing
        self.session = session
        self.operation = operation
        self.app_id = app_id
        self.app_asc_id = app_asc_id

    async def _prices_to_copy(self, asc_iap_id: str) -> tuple[list[dict], list[dict]]:
        """The prices in effect, undated, and the planned changes, read from Apple: the local
        copy can be old or empty."""
        schedule = await self.pricing.list_iap_schedule_entries(asc_iap_id)
        today = datetime.now(APPLE_PRICING_TZ).date()
        current = [
            # A past start date is refused; an undated price applies at once.
            entry | {"start_date": None}
            for entry in _prices_in_effect(schedule, today).values()
        ]
        planned = _one_price_per_start(
            [entry for entry in schedule if (entry["start_date"] or "") > today.isoformat()],
        )
        return current, planned

    async def _copy_price_schedule(self, source_asc_id: str, new_asc_id: str) -> tuple[str, str]:
        """Give the target the source's prices, planned changes and base territory.

        Returns the step's status and detail. A write replaces the whole schedule, so a
        target that already has prices is only compared.
        """
        current, planned = await self._prices_to_copy(source_asc_id)
        wanted = [*current, *planned]
        if not wanted:
            return "skipped", "source has no prices"
        base = await self.pricing.get_iap_base_territory(source_asc_id)
        held = [entry for part in await self._prices_to_copy(new_asc_id) for entry in part]
        if held:
            different = sorted({code for code, *_ in _schedule_keys(wanted) ^ _schedule_keys(held)})
            held_base = await self.pricing.get_iap_base_territory(new_asc_id)
            if held_base != base:
                different.insert(0, f"base country {held_base} instead of {base}")
            if different:
                raise ASCAPIError(409, {"errors": [{
                    "detail": IAP_PRICES_DIFFER_DETAIL.format(countries=named_territories(different)),
                }]})
        else:
            await self.pricing.set_iap_price(
                iap_id=new_asc_id,
                price_entries=[
                    # A price point id names its product; the tier inside is the same for every IAP.
                    entry | {"price_point_id": compute_price_point_id(
                        new_asc_id, entry["territory_code"], decode_tier_num(entry["price_point_id"]),
                    )}
                    for entry in wanted
                ],
                base_territory_alpha3=base,
            )
        detail = f"{len({entry['territory_code'] for entry in wanted})} territories"
        return "done", f"{detail}, {len(planned)} planned changes" if planned else detail

    async def clone(
        self,
        source: InAppPurchase,
        new_product_id: str,
        new_name: str | None,
        scope: dict,
    ) -> dict:
        steps: list[dict] = []
        errors: list[str] = []
        new_asc_id: str | None = None

        # Step 1: read source detail
        steps.append(_step("read_source", "running"))
        try:
            detail = await self.pricing.get_iap_detail(source.asc_iap_id)
            attrs = detail.get("attributes", {})
            iap_type = attrs.get("inAppPurchaseType") or source.iap_type
            review_note = attrs.get("reviewNote")
            family_sharable = bool(attrs.get("familySharable", False))
            # ASC requires the IAP reference name unique per app — same
            # rule as subscriptions. Default to the bumped productId.
            effective_name = new_name or new_product_id
            steps[-1] = _step(
                "read_source", "done",
                detail=f"type={iap_type} familySharable={family_sharable}",
            )
        except ASCAPIError as exc:
            steps[-1] = _step("read_source", "failed", detail=asc_error_detail(exc))
            errors.append(f"read_source: {asc_error_detail(exc)}")
            return {
                "steps": steps, "errors": errors, "target_asc_id": None,
            }

        # Step 2: idempotency check
        steps.append(_step("create_iap", "running"))
        existing = _with_product_id(
            await self.pricing.list_iaps(self.app_asc_id), new_product_id,
        )
        if existing is not None:
            if refused := await _refuse_existing(
                self.session, self.operation, existing, scope, steps, errors,
            ):
                return refused
            new_asc_id = existing["id"]
            steps[-1] = _step(
                "create_iap", "done",
                detail=f"already exists asc_id={new_asc_id}",
            )

        if new_asc_id is None:
            try:
                created = await self.pricing.create_iap(
                    app_id=self.app_asc_id,
                    product_id=new_product_id,
                    name=effective_name,
                    iap_type=iap_type,
                    review_note=review_note,
                    family_sharable=family_sharable,
                )
                new_asc_id = created.get("id")
                if new_asc_id is None:
                    raise ASCAPIError(500, {
                        "errors": [{"detail": "ASC returned no id"}],
                    })
            except ASCAPIError as exc:
                new_asc_id = await _made_despite_error(
                    exc, self.pricing.list_iaps, self.app_asc_id, new_product_id,
                )
                if new_asc_id is None:
                    return _refused(steps, errors, asc_error_detail(exc), None)
            steps[-1] = _step(
                "create_iap", "done", detail=_made_detail(new_asc_id),
            )
            await _store_target(self.session, self.operation, new_asc_id)

        # Persist new local InAppPurchase row
        result = await self.session.execute(
            select(InAppPurchase).where(
                InAppPurchase.asc_iap_id == new_asc_id,
            )
        )
        new_local = result.scalar_one_or_none()
        if new_local is None:
            new_local = InAppPurchase(
                app_id=self.app_id,
                asc_iap_id=new_asc_id,
                name=effective_name,
                product_id=new_product_id,
                iap_type=iap_type,
            )
            self.session.add(new_local)
            await self.session.flush()

        # Step 3: localizations
        if scope.get("localizations", True):
            try:
                source_locs = await self.pricing.list_iap_localizations(
                    source.asc_iap_id,
                )
                target_locs = await self.pricing.list_iap_localizations(
                    new_asc_id,
                )
                target_locales = {
                    (loc.get("attributes") or {}).get("locale")
                    for loc in target_locs
                }
                steps.append(_step(
                    "localizations", "running",
                    completed=0, total=len(source_locs),
                ))
                for loc in source_locs:
                    a = loc.get("attributes") or {}
                    locale = a.get("locale")
                    if not locale or locale in target_locales:
                        steps[-1]["completed"] += 1
                        continue
                    try:
                        await self.pricing.create_iap_localization(
                            iap_id=new_asc_id,
                            locale=locale,
                            name=a.get("name") or "",
                            description=a.get("description") or "",
                        )
                        steps[-1]["completed"] += 1
                    except ASCAPIError as exc:
                        errors.append(f"localizations[{locale}]: {asc_error_detail(exc)}")
                steps[-1]["status"] = (
                    "done"
                    if steps[-1]["completed"] == steps[-1]["total"]
                    else "partial"
                )
            except ASCAPIError as exc:
                steps.append(_step(
                    "localizations", "failed", detail=asc_error_detail(exc),
                ))
                errors.append(f"localizations: {asc_error_detail(exc)}")

        # Step 4: price schedule
        if scope.get("price_schedule", True):
            steps.append(_step("price_schedule", "running"))
            try:
                status, detail = await self._copy_price_schedule(source.asc_iap_id, new_asc_id)
                steps[-1] = _step("price_schedule", status, detail=detail)
            except ASCAPIError as exc:
                steps[-1] = _step("price_schedule", "failed", detail=asc_error_detail(exc))
                errors.append(f"price_schedule: {asc_error_detail(exc)}")

        # Step 5: review screenshot
        if scope.get("screenshot", True):
            steps.append(_step("screenshot", "running"))
            try:
                src_shot = await self.pricing.get_iap_review_screenshot(
                    source.asc_iap_id,
                )
                if src_shot is None:
                    steps[-1] = _step(
                        "screenshot", "skipped",
                        detail="no source screenshot",
                    )
                else:
                    file_bytes = await _download_screenshot_asset(src_shot)
                    if file_bytes is None:
                        steps[-1] = _step(
                            "screenshot", "failed",
                            detail=SCREENSHOT_NOT_COPIED_DETAIL,
                        )
                        errors.append(f"screenshot: {SCREENSHOT_NOT_COPIED_DETAIL}")
                    else:
                        # Always derive a clean filename from the new
                        # productId. Apple's reserve endpoint 500s on
                        # filenames without an extension (legacy review
                        # screenshots are sometimes stored as just
                        # "SOURCE"), so don't trust the source's value.
                        file_name = (
                            f"{new_product_id.replace('.', '_')}.png"
                        )
                        await self.pricing.upload_iap_review_screenshot(
                            iap_id=new_asc_id,
                            file_name=file_name,
                            file_bytes=file_bytes,
                        )
                        steps[-1] = _step(
                            "screenshot", "done",
                            detail=f"{len(file_bytes)} bytes",
                        )
            except ASCAPIError as exc:
                steps[-1] = _step("screenshot", "failed", detail=asc_error_detail(exc))
                errors.append(f"screenshot: {asc_error_detail(exc)}")

        # Step 6: archive source.
        # Apple exposes no IAP-archive API, so the old IAP stays live in
        # the App Store. The operator must remove it from the next App
        # Version submission manually; ``archive_status="skipped"`` lets
        # the finalize surface that warning.
        if scope.get("auto_archive", False):
            steps.append(_step(
                "archive_source", "skipped",
                detail=(
                    "IAP archive via API not supported by Apple — "
                    "remove old IAP from App Version submission manually"
                ),
            ))

        return {
            "steps": steps,
            "errors": errors,
            "target_asc_id": new_asc_id,
            "target_local_id": new_local.id if new_local else None,
            "archive_status": "skipped",
        }


# ---------------------------------------------------------------------------
# Screenshot binary download helper
# ---------------------------------------------------------------------------


async def _download_screenshot_asset(shot: dict) -> bytes | None:
    """Download the binary for a review screenshot.

    Apple's review screenshot resource carries an ``imageAsset`` block
    with templated URLs. We fetch the largest available rendition.
    Returns None if no usable URL is present (e.g. the source upload
    is still pending) or the download fails.
    """
    import httpx

    attrs = shot.get("attributes", {})
    image_asset = attrs.get("imageAsset") or {}
    template = image_asset.get("templateUrl")
    if not template:
        return None
    width = image_asset.get("width") or 1024
    height = image_asset.get("height") or 1024
    url = (
        template.replace("{w}", str(width))
        .replace("{h}", str(height))
        .replace("{f}", "png")
    )
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            resp = await client.get(url)
    except httpx.HTTPError as exc:
        logger.warning("Source screenshot could not be downloaded: %r", exc)
        return None
    if resp.status_code != 200:
        return None
    return resp.content
