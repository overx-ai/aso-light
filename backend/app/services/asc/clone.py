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
from app.models.iap import IAPPrice, InAppPurchase
from app.models.subscription import (
    Subscription,
    SubscriptionGroup,
    SubscriptionPrice,
)
from app.models.territory import Territory
from app.services.asc.errors import ASCAPIError, ASCNetworkError, asc_error_detail
from app.services.asc.price_point_cache import compute_price_point_id, decode_tier_num
from app.services.asc.pricing import APPLE_PRICING_TZ, STANDARD_PLAN_TYPES, ASCPricingService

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
PRICES_UNSYNCED_DETAIL = (
    "the source has prices at Apple but none are cached locally - "
    "sync its prices and retry"
)
SCREENSHOT_NOT_COPIED_DETAIL = "source screenshot could not be downloaded"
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
MONTHLY_PLAN_UNKNOWN_DETAIL = (
    "Could not read whether the old product sells a monthly plan that the new one lacks. "
    "Check both in App Store Connect: a clone does not copy that plan."
)
IAP_PRICES_NOT_CACHED_DETAIL = "source has no priced territories"
IAP_PRICES_UNREADABLE_DETAIL = (
    "The saved price of the source cannot be read for: {territories}. "
    "Sync the prices of the source product, then retry."
)
IAP_SCREENSHOT_NOT_COPIED_DETAIL = "no downloadable URL on source"
# Skips that a later run can turn into a copy. Every other skip is final: there was
# nothing to copy, or it has to be done in App Store Connect.
REPAIRABLE_SKIP_DETAILS = frozenset({
    ARCHIVE_SKIPPED_DETAIL,
    ARCHIVE_WAITS_FOR_PLAN_DETAIL,
    IAP_PRICES_NOT_CACHED_DETAIL,
    IAP_SCREENSHOT_NOT_COPIED_DETAIL,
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

    The copy steps replace its availability, screenshot and an IAP's whole price
    schedule, which would hit a live product.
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
        return json.loads(base64.b64decode(padded).decode("utf-8"))
    except (ValueError, TypeError, json.JSONDecodeError):
        return {}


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
        _decode_offer_id(entry["resource"].get("id", "")).get("i") or "?"
        for entry in current if not is_on_standard_plan(entry["resource"])
    })
    if other_plan:
        notes.append(OFFERS_OTHER_PLAN_NOTE.format(territories=", ".join(other_plan)))
    return copied, " ".join(notes) or None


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
    target = float(target_customer_price)
    for p in points:
        if abs(float(p.get("customer_price", 0)) - target) < 0.005:
            return p.get("price_point_id")
    return None


# ---------------------------------------------------------------------------
# Subscription cloner
# ---------------------------------------------------------------------------



def _retry_post_once(exc: ASCAPIError) -> bool:
    # A network failure (504, ASCNetworkError) may have landed the POST; re-sending could duplicate it.
    return exc.status_code >= 500 and not isinstance(exc, ASCNetworkError)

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

    async def _unsynced_prices_detail(self, source: Subscription) -> str | None:
        # Prices are copied from the local cache, which is filled only by an
        # explicit sync: an empty cache proves nothing until Apple agrees.
        try:
            apple_prices = await self.pricing.get_subscription_prices(
                source.asc_subscription_id,
            )
        except ASCAPIError as exc:
            return asc_error_detail(exc)
        return PRICES_UNSYNCED_DETAIL if apple_prices else None

    async def _missing_plan_detail(self, source_asc_id: str, new_asc_id: str) -> str | None:
        try:
            if (
                not await self.pricing.has_monthly_plan(source_asc_id)
                or await self.pricing.has_monthly_plan(new_asc_id)
            ):
                return None
        except ASCAPIError as exc:
            logger.warning(
                "Monthly plan of %s or %s could not be read: %s", source_asc_id, new_asc_id, exc,
            )
            return MONTHLY_PLAN_UNKNOWN_DETAIL
        return MONTHLY_PLAN_NOT_COPIED_DETAIL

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

        # Step 5: prices (territory -> price_point)
        # Apple price-point IDs encode the source sub, so we re-resolve
        # each (territory, customer_price) against the new sub's points.
        # Idempotent: skip territories that already have a price on the
        # target. Apple's price endpoint occasionally returns 5xx; one
        # retry per territory clears most of those.
        if scope.get("price_schedule", True):
            res = await self.session.execute(
                select(SubscriptionPrice, Territory)
                .join(Territory, Territory.id == SubscriptionPrice.territory_id)
                .where(SubscriptionPrice.subscription_id == source.id)
            )
            source_rows = res.all()
            already_priced_alpha3: set[str] = set()
            try:
                existing = await self.pricing.get_subscription_prices(
                    new_asc_id,
                )
                for ep in existing:
                    code = ep.get("territory_code")
                    if code:
                        already_priced_alpha3.add(code)
            except ASCAPIError as exc:
                # Probe failure is non-fatal — we just won't be able to
                # skip already-priced territories on this re-run.
                logger.debug(
                    "prices: failed to probe existing prices for %s: %s",
                    new_asc_id, exc,
                )
            steps.append(_step(
                "prices", "running",
                completed=0, total=len(source_rows),
            ))
            for sp, territory in source_rows:
                if sp.price_point_id is None:
                    steps[-1]["completed"] += 1
                    continue
                alpha3 = ALPHA2_TO_ALPHA3.get(territory.code)
                if alpha3 is None:
                    errors.append(
                        f"prices[{territory.code}]: no alpha-3 mapping"
                    )
                    continue
                if alpha3 in already_priced_alpha3:
                    steps[-1]["completed"] += 1
                    continue
                try:
                    target_pp = await _find_target_price_point_id(
                        self.pricing, new_asc_id, alpha3, sp.customer_price,
                    )
                    if target_pp is None:
                        errors.append(
                            f"prices[{territory.code}]: no price point for "
                            f"{sp.customer_price} on target sub"
                        )
                        continue
                    last_exc: ASCAPIError | None = None
                    for attempt in range(2):
                        try:
                            await self.pricing.create_subscription_price(
                                subscription_id=new_asc_id,
                                price_point_id=target_pp,
                            )
                            last_exc = None
                            break
                        except ASCAPIError as exc:
                            last_exc = exc
                            if not _retry_post_once(exc) or attempt == 1:
                                break
                            await asyncio.sleep(1.0)
                    if last_exc is not None:
                        errors.append(
                            f"prices[{territory.code}]: {asc_error_detail(last_exc)}"
                        )
                        continue
                    steps[-1]["completed"] += 1
                except ASCAPIError as exc:
                    errors.append(f"prices[{territory.code}]: {asc_error_detail(exc)}")
            steps[-1]["status"] = (
                "done"
                if steps[-1]["completed"] == steps[-1]["total"]
                else "partial"
            )
            if not source_rows:
                unsynced_detail = await self._unsynced_prices_detail(source)
                if unsynced_detail:
                    steps[-1] = _step(
                        "prices", "failed", detail=unsynced_detail,
                    )
                    errors.append(f"prices: {unsynced_detail}")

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
                        td = _decode_offer_id(to["resource"].get("id", ""))
                        ta2 = td.get("i")
                        tmode = _offer_attribute(to["resource"], "offerMode")
                        if ta2 and tmode:
                            target_offer_keys.add(
                                (ta2, tmode, _offer_attribute(to["resource"], "endDate")),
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
                for entry in offers:
                    res = entry["resource"]
                    a = res.get("attributes", {})
                    offer_mode = a.get("offerMode")
                    start = a.get("startDate")
                    end = a.get("endDate")

                    # Apple omits relationships on most intro-offer list
                    # responses; the id itself encodes the territory
                    # (alpha-2) and the source customer price.
                    decoded = _decode_offer_id(res.get("id", ""))
                    territory_alpha2 = decoded.get("i")
                    territory_alpha3 = (
                        ALPHA2_TO_ALPHA3.get(territory_alpha2)
                        if territory_alpha2 else None
                    )
                    try:
                        source_price = float(decoded.get("p") or 0)
                    except (TypeError, ValueError):
                        source_price = 0.0

                    if (
                        territory_alpha2
                        and (territory_alpha2, offer_mode, end) in target_offer_keys
                    ):
                        steps[-1]["completed"] += 1
                        continue

                    target_pp_id: str | None = None
                    if offer_mode != "FREE_TRIAL":
                        # Paid offers need a price point on the new sub.
                        if not territory_alpha3 or source_price <= 0:
                            errors.append(
                                "intro_offers: missing territory or price "
                                "on source"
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
                        errors.append(
                            f"intro_offers[{territory_alpha3 or '?'}]: {asc_error_detail(exc)}"
                        )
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
        missing_plan = await self._missing_plan_detail(source.asc_subscription_id, new_asc_id)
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

        # Step 4: price schedule (single bulk call replaces all manual prices)
        if scope.get("price_schedule", True):
            steps.append(_step("price_schedule", "running"))
            res = await self.session.execute(
                select(IAPPrice, Territory)
                .join(Territory, Territory.id == IAPPrice.territory_id)
                .where(IAPPrice.iap_id == source.id)
            )
            # A price point id names its product; the tier inside is the same for every IAP.
            price_entries: list[dict] = []
            unreadable: list[str] = []
            for iap_price, territory in res.all():
                alpha3 = ALPHA2_TO_ALPHA3.get(territory.code)
                tier = decode_tier_num(iap_price.price_point_id or "")
                if alpha3 is None or tier is None:
                    unreadable.append(territory.code)
                    continue
                price_entries.append({
                    "territory_code": territory.code,
                    "price_point_id": compute_price_point_id(new_asc_id, alpha3, tier),
                })
            if unreadable:
                detail = IAP_PRICES_UNREADABLE_DETAIL.format(territories=", ".join(sorted(unreadable)))
                steps[-1] = _step("price_schedule", "failed", detail=detail)
                errors.append(f"price_schedule: {detail}")
            elif not price_entries:
                steps[-1] = _step(
                    "price_schedule", "skipped",
                    detail=IAP_PRICES_NOT_CACHED_DETAIL,
                )
            else:
                # Pick base territory: USA if priced, else first
                base_alpha3 = "USA"
                priced_alpha3 = {
                    ALPHA2_TO_ALPHA3.get(e["territory_code"])
                    for e in price_entries
                }
                if "USA" not in priced_alpha3:
                    base_alpha3 = next(iter(priced_alpha3))
                try:
                    await self.pricing.set_iap_price(
                        iap_id=new_asc_id,
                        price_entries=price_entries,
                        base_territory_alpha3=base_alpha3,
                    )
                    steps[-1] = _step(
                        "price_schedule", "done",
                        detail=f"{len(price_entries)} territories",
                    )
                except ASCAPIError as exc:
                    steps[-1] = _step(
                        "price_schedule", "failed", detail=asc_error_detail(exc),
                    )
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
                            "screenshot", "skipped",
                            detail=IAP_SCREENSHOT_NOT_COPIED_DETAIL,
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
    is still pending).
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
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.get(url)
    if resp.status_code != 200:
        return None
    return resp.content
