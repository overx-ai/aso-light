"""Clone-and-version-bump routes for subscriptions and IAPs.

Mounted under ``/apps``. The cloner runs synchronously in-request — at
most a few minutes for the largest sub (locales × territories × intro
offers). The CloneOperation row is the source of truth for status, so
the frontend can poll ``GET /clone-operations/{id}`` after a partial
failure and retry.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any

import anyio
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1._deps import (
    _get_asc_client_for_app,
    _get_verified_app,
    asc_http_exception,
)
from app.core.security import get_current_user
from app.db.session import DbSession
from app.models.app import App
from app.models.clone_operation import CloneOperation
from app.models.iap import InAppPurchase
from app.models.revenuecat_credential import RevenueCatCredential
from app.models.subscription import Subscription, SubscriptionGroup
from app.schemas.clone import (
    CloneOperationOut,
    ClonePreviewResponse,
    CloneRequest,
    CloneScope,
    CloneStepStatus,
)
from app.services.asc.clone import (
    ARCHIVE_WAITS_FOR_PLAN_DETAIL,
    ASC_PRODUCT_APPROVED,
    MONTHLY_PLAN_STEP,
    REPAIRABLE_SKIP_DETAILS,
    IAPCloner,
    SubscriptionCloner,
    next_versioned_product_id,
    offers_to_copy,
)
from app.services.asc.errors import ASCAPIError, asc_error_detail
from app.services.asc.pricing import ASCPricingService
from app.services.revenuecat.client import RevenueCatClient
from app.services.revenuecat.errors import RevenueCatAPIError
from app.services.revenuecat.swap import RevenueCatProductSwap

logger = logging.getLogger(__name__)
router = APIRouter()


# ASC inAppPurchaseType -> RevenueCat product_type. Shared by the REST
# clone_iap route and the MCP swap.iap tool so the mapping lives once.
_IAP_TYPE_TO_RC: dict[str, str] = {
    "CONSUMABLE": "consumable",
    "NON_CONSUMABLE": "non_consumable",
    "NON_RENEWING_SUBSCRIPTION": "non_renewing_subscription",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


async def _get_verified_subscription(
    subscription_id: int, app_id: int, session: AsyncSession,
) -> Subscription:
    res = await session.execute(
        select(Subscription)
        .join(SubscriptionGroup)
        .where(
            Subscription.id == subscription_id,
            SubscriptionGroup.app_id == app_id,
        )
    )
    sub = res.scalar_one_or_none()
    if sub is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subscription not found for this app",
        )
    return sub


async def _get_verified_iap(
    iap_id: int, app_id: int, session: AsyncSession,
) -> InAppPurchase:
    res = await session.execute(
        select(InAppPurchase).where(
            InAppPurchase.id == iap_id,
            InAppPurchase.app_id == app_id,
        )
    )
    iap = res.scalar_one_or_none()
    if iap is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="IAP not found for this app",
        )
    return iap


async def _get_rc_credential(
    app: App, user_id: int, session: AsyncSession,
) -> RevenueCatCredential | None:
    if app.revenuecat_credential_id is None:
        return None
    res = await session.execute(
        select(RevenueCatCredential).where(
            RevenueCatCredential.id == app.revenuecat_credential_id,
            RevenueCatCredential.user_id == user_id,
        )
    )
    return res.scalar_one_or_none()


def _row_to_out(row: CloneOperation) -> CloneOperationOut:
    return CloneOperationOut(
        id=row.id,
        app_id=row.app_id,
        source_kind=row.source_kind,
        source_local_id=row.source_local_id,
        source_product_id=row.source_product_id,
        target_product_id=row.target_product_id,
        source_asc_id=row.source_asc_id,
        target_asc_id=row.target_asc_id,
        new_name=row.new_name,
        scope=CloneScope(**(row.scope_json or {})),
        swap_revenuecat=bool(row.swap_revenuecat),
        asc_steps=[CloneStepStatus(**s) for s in (row.asc_steps_json or [])],
        revenuecat_steps=[
            CloneStepStatus(**s) for s in (row.revenuecat_steps_json or [])
        ],
        status=row.status,
        error_log=row.error_log_json or [],
        created_at=row.created_at,
        completed_at=row.completed_at,
    )


def _normalize_steps(raw: Any) -> list[dict]:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, dict):
        return [{"name": k, **v} for k, v in raw.items()]
    return []


def _overall_status(
    asc_errs: list[str], rc_errs: list[str], packages_waiting: int, archive_waits: bool,
) -> str:
    """``partial`` while a retry still has something to do, else ``done``."""
    if asc_errs or rc_errs or packages_waiting or archive_waits:
        return "partial"
    return "done"


ARCHIVE_INCOMPLETE_WARNING = (
    "ASC archive incomplete — verify the old product is off sale before "
    "relying on the swap."
)
ARCHIVE_GATED_WARNING = (
    "Old product left on sale — the archive was skipped because earlier "
    "steps failed. Fix them and retry the operation."
)
ARCHIVE_WAITS_FOR_PLAN_WARNING = (
    "Old product left on sale. A retry checks the plans again and takes it off sale if the "
    "new product lacks none. You can also take it off sale in App Store Connect."
)
IAP_STILL_LIVE_WARNING = (
    "Old IAP is still live in the App Store — remove it from your next App "
    "Version submission manually; keep honoring it server-side until then."
)
RC_SWAP_GATED_WARNING = (
    "RevenueCat was not touched — the new product is incomplete in App Store "
    "Connect. Fix the failed steps and retry the operation; do not attach the "
    "new product by hand before that."
)
RC_SWAP_SKIPPED_DETAIL = "ASC clone incomplete — retry the operation"
RC_DISCONNECTED_DETAIL = (
    "RevenueCat is not connected any more, so nothing was changed there. Connect it again "
    "in the app's RevenueCat settings, then retry the operation."
)
RC_PACKAGES_WAITING_WARNING = (
    "Not finished — RevenueCat packages still point to the old product until "
    "Apple approves the new one. Submit the new product for review and retry "
    "the operation after the approval."
)
OLD_OFF_SALE_WHILE_WAITING_WARNING = (
    "The old product is already off sale, so new customers can buy neither "
    "product until the packages are switched."
)
RC_NO_ENTITLEMENT_WARNING = (
    "Not finished — RevenueCat packages still point to the old product, because "
    "no entitlement carries it or the new one: buyers could pay without getting "
    "access."
)
RC_NOTHING_SWITCHED_WARNING = (
    "RevenueCat was not switched — it does not know the old product, or no "
    "entitlement and no package carries it. Check the old product in RevenueCat "
    "and rc_app_id on the credential."
)
APPROVED_CLONE_NOT_RERUN_DETAIL = (
    "Apple has already approved the new product, so the clone was not run again "
    "and nothing was changed. These steps never completed: {steps}. Check them in "
    "App Store Connect. If RevenueCat still needs the new product, add it there by "
    "hand: entitlements first, packages after that."
)


def _swap_warnings(
    source_kind: str, archive_status: str | None, *, archive_requested: bool,
) -> list[str]:
    """Operator-facing warnings derived from the ASC archive outcome.

    Distinguishes a true archive failure (subscription) and the
    Apple-can't-archive-an-IAP case from a cosmetic partial, so the
    operator is never told "all good" while the old product is still on
    sale (A-I2 / A-I3).

    A subscription's ``skipped`` means both "archive never requested" and
    "requested, but gated by earlier errors"; only the second warns, which
    is what ``archive_requested`` tells apart.
    """
    warnings: list[str] = []
    if source_kind == "iap":
        # Apple has no IAP-archive API: the old IAP always stays live.
        if archive_status in {"skipped", "failed", None}:
            warnings.append(IAP_STILL_LIVE_WARNING)
    elif archive_status == "failed":
        warnings.append(ARCHIVE_INCOMPLETE_WARNING)
    elif archive_status == "skipped" and archive_requested:
        warnings.append(ARCHIVE_GATED_WARNING)
    return warnings


# A clone does not touch its row while it copies prices and offers. For 175 countries with paid
# offers that is about 2000 Apple requests one after another, which can take an hour.
CLONE_STALE_AFTER = timedelta(hours=2)
SOURCE_DELETED_DETAIL = (
    "This clone cannot be retried: its old product {product_id} was deleted here. Nothing was changed."
)
CLONE_STILL_RUNNING_DETAIL = (
    "A clone to {product_id} is still running, so nothing was started. Wait for its result. "
    "If the server was restarted since, try again {hours} hours after the clone started."
)
CLONE_BROKE_OFF_DETAIL = "Unexpected error; the server log has the details."
CLONE_CANCELLED_DETAIL = "The request was cancelled before the clone finished."


async def _refuse_second_run(op: CloneOperation, session: AsyncSession) -> None:
    running = await session.scalar(
        select(CloneOperation.id)
        .where(
            CloneOperation.app_id == op.app_id,
            CloneOperation.target_product_id == op.target_product_id,
            CloneOperation.status == "running",
            CloneOperation.updated_at > datetime.now(timezone.utc) - CLONE_STALE_AFTER,
        )
        .limit(1)
    )
    if running is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=CLONE_STILL_RUNNING_DETAIL.format(
                product_id=op.target_product_id,
                hours=CLONE_STALE_AFTER // timedelta(hours=1),
            ),
        )


@asynccontextmanager
async def running_clone(op: CloneOperation, session: AsyncSession) -> AsyncIterator[None]:
    """Record ``op`` as running for the block, and as failed if the block raises."""
    await _refuse_second_run(op, session)
    if op.swap_revenuecat and await session.scalar(
        select(App.revenuecat_credential_id).where(App.id == op.app_id)
    ):
        # A run that breaks off before RevenueCat must still tell a retry that a key was linked.
        op.revenuecat_steps_json = [{"name": "swap", "status": "pending"}]
    # Committed, not flushed: the Apple sequence that follows runs for minutes, and a
    # process death inside it must leave a row to retry rather than an orphaned product.
    op.status = "running"
    session.add(op)
    await session.commit()
    op_id = op.id
    try:
        yield
        # Not left to the caller: a result that cannot be saved would stay "running".
        await session.commit()
    except (Exception, asyncio.CancelledError) as exc:
        if isinstance(exc, ASCAPIError):
            detail = asc_error_detail(exc)
        elif isinstance(exc, asyncio.CancelledError):
            detail = CLONE_CANCELLED_DETAIL
        else:
            logger.exception("Clone operation %s broke off", op_id)
            detail = CLONE_BROKE_OFF_DETAIL
        # In a cancelled MCP call every further await is cancelled too, unless shielded.
        with anyio.CancelScope(shield=True):
            await session.rollback()
            await session.execute(
                update(CloneOperation)
                .where(CloneOperation.id == op_id)
                .values(status="failed", error_log_json=[detail])
            )
            await session.commit()
        if detail == CLONE_BROKE_OFF_DETAIL:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=detail,
            ) from exc
        raise


async def _is_new_product_approved(
    app: App, source_kind: str, target_asc_id: str, session: AsyncSession,
) -> bool:
    # Any doubt means "not approved": the caller then leaves live packages alone, and
    # by now the clone is done, so a failed read must not lose its result.
    try:
        client = await _get_asc_client_for_app(app, session)
        try:
            pricing = ASCPricingService(client)
            read_detail = (
                pricing.get_subscription_detail
                if source_kind == "subscription"
                else pricing.get_iap_detail
            )
            detail = await read_detail(target_asc_id)
        finally:
            await client.close()
        return detail["attributes"]["state"] == ASC_PRODUCT_APPROVED
    except Exception as exc:
        logger.warning(
            "Approval state of %s %s could not be read: %r",
            source_kind, target_asc_id, exc,
        )
        return False


async def _had_revenuecat(op: CloneOperation, app: App, session: AsyncSession) -> bool:
    """Whether a key is linked, or a swap of the same old product was started with one.

    Without either, a requested swap has nothing to do: the clone window always asks for it.
    """
    if app.revenuecat_credential_id is not None:
        return True
    recorded_steps = await session.scalars(
        select(CloneOperation.revenuecat_steps_json).where(
            CloneOperation.app_id == op.app_id,
            CloneOperation.source_product_id == op.source_product_id,
        )
    )
    return any(recorded_steps)


async def finalize_swap(
    *,
    op: CloneOperation,
    app: App,
    user_id: int,
    session: AsyncSession,
    swap_revenuecat: bool,
    old_product_id: str,
    new_product_id: str,
    product_type: str,
    asc_errs: list[str],
    source_kind: str,
    archive_status: str | None,
) -> dict[str, Any]:
    """Run the optional RC swap and finalize the CloneOperation row.

    Single source of truth for the "set target_asc_id is already done →
    run RC swap → compute status → set completed_at → derive swap-health
    flags + warnings" sequence shared by REST ``clone_subscription`` /
    ``clone_iap`` and the MCP ``swap.*`` finalize.

    ``op.target_asc_id``/``op.asc_steps_json`` must already be populated
    from the cloner result. Mutates ``op`` (status, error log, RC steps,
    completed_at). Returns the health flags + warnings so each caller can
    shape its own response (REST ``CloneOperationOut`` vs MCP
    ``SwapResponse``).
    """
    # The RevenueCat calls below may take minutes: the clone's result must survive them.
    await session.commit()

    rc_errs: list[str] = []
    packages_waiting = 0
    approved = False
    old_product_linked = True
    rc_cred = await _get_rc_credential(app, user_id, session)
    rc_requested = bool(swap_revenuecat and op.target_asc_id)
    rc_disconnected = (
        rc_requested and rc_cred is None and await _had_revenuecat(op, app, session)
    )
    rc_connected = rc_cred is not None or rc_disconnected

    rc_swap_wanted = rc_requested and rc_cred is not None
    rc_swap_gated = rc_swap_wanted and bool(asc_errs)
    if rc_disconnected:
        rc_errs = [f"swap: {RC_DISCONNECTED_DETAIL}"]
        op.revenuecat_steps_json = [
            {"name": "swap", "status": "failed", "detail": RC_DISCONNECTED_DETAIL},
        ]
    elif rc_swap_gated:
        op.revenuecat_steps_json = [
            {"name": "swap", "status": "skipped", "detail": RC_SWAP_SKIPPED_DETAIL},
        ]
    elif rc_swap_wanted:
        approved = await _is_new_product_approved(
            app, source_kind, op.target_asc_id, session,
        )
        try:
            async with RevenueCatClient.from_credential(rc_cred) as rc_client:
                swap = RevenueCatProductSwap(rc_client, rc_cred.rc_app_id)
                swap_result = await swap.swap(
                    old_store_id=old_product_id,
                    new_store_id=new_product_id,
                    product_type=product_type,
                    display_name=op.new_name,
                    new_product_approved=approved,
                )
                op.revenuecat_steps_json = _normalize_steps(
                    swap_result.get("steps"),
                )
                rc_errs = swap_result.get("errors") or []
                packages_waiting = swap_result.get("packages_waiting", 0)
                old_product_linked = swap_result.get("old_product_linked", False)
        except RevenueCatAPIError as exc:
            rc_errs = [f"swap: {exc}"]
            op.revenuecat_steps_json = [
                {"name": "swap", "status": "failed", "detail": str(exc)},
            ]

    archive_waits = any(map(_waits_for_plan, op.asc_steps_json or []))
    warnings = [
        step["detail"] for step in op.asc_steps_json or [] if step["name"] == MONTHLY_PLAN_STEP
    ]
    if archive_waits:
        warnings.append(ARCHIVE_WAITS_FOR_PLAN_WARNING)
    warnings += _swap_warnings(
        source_kind,
        archive_status,
        archive_requested=(
            not archive_waits and CloneScope(**(op.scope_json or {})).auto_archive
        ),
    )
    if rc_swap_gated:
        warnings.append(RC_SWAP_GATED_WARNING)
    if packages_waiting and not approved:
        warnings.append(RC_PACKAGES_WAITING_WARNING)
    elif packages_waiting and not rc_errs:
        warnings.append(RC_NO_ENTITLEMENT_WARNING)
    if packages_waiting and archive_status == "done":
        warnings.append(OLD_OFF_SALE_WHILE_WAITING_WARNING)
    if not old_product_linked and not rc_errs:
        warnings.append(RC_NOTHING_SWITCHED_WARNING)

    if op.target_asc_id is None:
        op.status = "failed"
    else:
        op.status = _overall_status(asc_errs, rc_errs, packages_waiting, archive_waits)
    op.error_log_json = (
        asc_errs + [f"revenuecat: {e}" for e in rc_errs] + warnings
    )
    if op.status in {"done", "partial"}:
        op.completed_at = datetime.now(timezone.utc)
    await session.flush()
    await session.refresh(op)

    # A-I1: ``rc_swap_ok`` must reflect ASC health, not just RC. If the
    # ASC archive failed, the OLD product is still on sale and the iOS
    # "no change required" path must NOT be claimed. Nor may it be while
    # packages wait, when nobody asked for the RevenueCat swap, or when
    # RevenueCat had nothing to swap.
    rc_swap_ok = (
        rc_connected
        and swap_revenuecat
        and not packages_waiting
        and old_product_linked
        and not rc_errs
        and not asc_errs
        and op.target_asc_id is not None
    )
    return {
        "rc_connected": rc_connected,
        "rc_swap_ok": rc_swap_ok,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# Preview routes
# ---------------------------------------------------------------------------


@router.get(
    "/{app_id}/subscriptions/{sub_id}/clone/preview",
    response_model=ClonePreviewResponse,
)
async def preview_clone_subscription(
    app_id: int,
    sub_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = DbSession,
) -> ClonePreviewResponse:
    user_id = int(current_user["user_id"])
    app = await _get_verified_app(app_id, user_id, session)
    sub = await _get_verified_subscription(sub_id, app.id, session)
    suggested = next_versioned_product_id(sub.product_id)

    # Counts via DB (cheap)
    from app.models.subscription import SubscriptionPrice

    res = await session.execute(
        select(SubscriptionPrice).where(
            SubscriptionPrice.subscription_id == sub.id,
        )
    )
    prices_count = len(res.scalars().all())

    # Locales + intro offers + screenshot via ASC (small, focused calls)
    client = await _get_asc_client_for_app(app, session)
    pricing = ASCPricingService(client)
    try:
        locales = await pricing.list_subscription_localizations(
            sub.asc_subscription_id,
        )
        offers = await pricing.list_subscription_introductory_offers(
            sub.asc_subscription_id,
        )
        shot = await pricing.get_subscription_review_screenshot(
            sub.asc_subscription_id,
        )
    finally:
        await client.close()

    # RC linkage
    rc_cred = await _get_rc_credential(app, user_id, session)
    rc_old_found = False
    rc_ent_count = 0
    rc_pkg_count = 0
    if rc_cred:
        try:
            async with RevenueCatClient.from_credential(rc_cred) as rc_client:
                products = await rc_client.list_products(
                    app_id=rc_cred.rc_app_id,
                    store_identifier=sub.product_id,
                )
                rc_old_found = any(
                    p.get("store_identifier") == sub.product_id
                    for p in products
                )
                if rc_old_found:
                    target = next(
                        p for p in products
                        if p.get("store_identifier") == sub.product_id
                    )
                    target_id = target["id"]
                    entitlements = await rc_client.list_entitlements()
                    for ent in entitlements:
                        for prod in (ent.get("products") or []):
                            if (
                                prod.get("id") == target_id
                                or prod.get("store_identifier")
                                == sub.product_id
                            ):
                                rc_ent_count += 1
                                break
                    offerings = await rc_client.list_offerings()
                    for off in offerings:
                        try:
                            packages = await rc_client.list_packages(
                                off["id"],
                            )
                        except RevenueCatAPIError:
                            continue
                        for pkg in packages:
                            for prod in (pkg.get("products") or []):
                                if (
                                    prod.get("id") == target_id
                                    or prod.get("store_identifier")
                                    == sub.product_id
                                ):
                                    rc_pkg_count += 1
                                    break
        except RevenueCatAPIError as exc:
            logger.warning("RC preview failed: %s", exc)

    return ClonePreviewResponse(
        suggested_product_id=suggested,
        source_product_id=sub.product_id,
        locale_count=len(locales),
        priced_territory_count=prices_count,
        intro_offer_count=len(offers_to_copy(offers)[0]),
        has_screenshot=shot is not None,
        revenuecat_connected=rc_cred is not None,
        revenuecat_old_product_found=rc_old_found,
        revenuecat_attached_entitlements=rc_ent_count,
        revenuecat_attached_packages=rc_pkg_count,
    )


@router.get(
    "/{app_id}/iaps/{iap_id}/clone/preview",
    response_model=ClonePreviewResponse,
)
async def preview_clone_iap(
    app_id: int,
    iap_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = DbSession,
) -> ClonePreviewResponse:
    user_id = int(current_user["user_id"])
    app = await _get_verified_app(app_id, user_id, session)
    iap = await _get_verified_iap(iap_id, app.id, session)
    suggested = next_versioned_product_id(iap.product_id)

    from app.models.iap import IAPPrice

    res = await session.execute(
        select(IAPPrice).where(IAPPrice.iap_id == iap.id),
    )
    prices_count = len(res.scalars().all())

    client = await _get_asc_client_for_app(app, session)
    pricing = ASCPricingService(client)
    try:
        locales = await pricing.list_iap_localizations(iap.asc_iap_id)
        shot = await pricing.get_iap_review_screenshot(iap.asc_iap_id)
    except ASCAPIError as exc:
        raise asc_http_exception(exc) from exc
    finally:
        await client.close()

    rc_cred = await _get_rc_credential(app, user_id, session)
    rc_old_found = False
    if rc_cred:
        try:
            async with RevenueCatClient.from_credential(rc_cred) as rc_client:
                products = await rc_client.list_products(
                    app_id=rc_cred.rc_app_id,
                    store_identifier=iap.product_id,
                )
                rc_old_found = any(
                    p.get("store_identifier") == iap.product_id
                    for p in products
                )
        except RevenueCatAPIError as exc:
            logger.warning("RC preview failed: %s", exc)

    return ClonePreviewResponse(
        suggested_product_id=suggested,
        source_product_id=iap.product_id,
        locale_count=len(locales),
        priced_territory_count=prices_count,
        intro_offer_count=0,
        has_screenshot=shot is not None,
        revenuecat_connected=rc_cred is not None,
        revenuecat_old_product_found=rc_old_found,
        revenuecat_attached_entitlements=0,
        revenuecat_attached_packages=0,
    )


# ---------------------------------------------------------------------------
# Clone routes
# ---------------------------------------------------------------------------


@router.post(
    "/{app_id}/subscriptions/{sub_id}/clone",
    response_model=CloneOperationOut,
)
async def clone_subscription(
    app_id: int,
    sub_id: int,
    body: CloneRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = DbSession,
) -> CloneOperationOut:
    user_id = int(current_user["user_id"])
    app = await _get_verified_app(app_id, user_id, session)
    sub = await _get_verified_subscription(sub_id, app.id, session)

    op = CloneOperation.pending(
        app_id=app.id,
        user_id=user_id,
        source_kind="subscription",
        source_local_id=sub.id,
        source_asc_id=sub.asc_subscription_id,
        source_product_id=sub.product_id,
        target_product_id=body.new_product_id,
        scope_json=body.scope.model_dump(),
        swap_revenuecat=body.swap_revenuecat,
        new_name=body.new_name,
    )

    client = await _get_asc_client_for_app(app, session)
    pricing = ASCPricingService(client)
    cloner = SubscriptionCloner(
        pricing=pricing,
        session=session,
        app_id=app.id,
        app_asc_id=app.asc_app_id,
        operation=op,
    )
    try:
        async with running_clone(op, session):
            result = await cloner.clone(
                source=sub,
                new_product_id=body.new_product_id,
                new_name=body.new_name,
                scope=body.scope.model_dump(),
            )

            op.target_asc_id = result.get("target_asc_id")
            op.asc_steps_json = result.get("steps") or []
            asc_errs = list(result.get("errors") or [])

            await finalize_swap(
                op=op,
                app=app,
                user_id=user_id,
                session=session,
                swap_revenuecat=body.swap_revenuecat,
                old_product_id=sub.product_id,
                new_product_id=body.new_product_id,
                product_type="subscription",
                asc_errs=asc_errs,
                source_kind="subscription",
                archive_status=result.get("archive_status"),
            )
            return _row_to_out(op)
    except ASCAPIError as exc:
        raise asc_http_exception(exc) from exc
    finally:
        await client.close()


@router.post(
    "/{app_id}/iaps/{iap_id}/clone",
    response_model=CloneOperationOut,
)
async def clone_iap(
    app_id: int,
    iap_id: int,
    body: CloneRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = DbSession,
) -> CloneOperationOut:
    user_id = int(current_user["user_id"])
    app = await _get_verified_app(app_id, user_id, session)
    iap = await _get_verified_iap(iap_id, app.id, session)

    op = CloneOperation.pending(
        app_id=app.id,
        user_id=user_id,
        source_kind="iap",
        source_local_id=iap.id,
        source_asc_id=iap.asc_iap_id,
        source_product_id=iap.product_id,
        target_product_id=body.new_product_id,
        scope_json=body.scope.model_dump(),
        swap_revenuecat=body.swap_revenuecat,
        new_name=body.new_name,
    )

    client = await _get_asc_client_for_app(app, session)
    pricing = ASCPricingService(client)
    cloner = IAPCloner(
        pricing=pricing,
        session=session,
        app_id=app.id,
        app_asc_id=app.asc_app_id,
        operation=op,
    )
    try:
        async with running_clone(op, session):
            result = await cloner.clone(
                source=iap,
                new_product_id=body.new_product_id,
                new_name=body.new_name,
                scope=body.scope.model_dump(),
            )

            op.target_asc_id = result.get("target_asc_id")
            op.asc_steps_json = result.get("steps") or []
            asc_errs = list(result.get("errors") or [])

            await finalize_swap(
                op=op,
                app=app,
                user_id=user_id,
                session=session,
                swap_revenuecat=body.swap_revenuecat,
                old_product_id=iap.product_id,
                new_product_id=body.new_product_id,
                product_type=_IAP_TYPE_TO_RC.get(iap.iap_type, "non_consumable"),
                asc_errs=asc_errs,
                source_kind="iap",
                archive_status=result.get("archive_status"),
            )
            return _row_to_out(op)
    except ASCAPIError as exc:
        raise asc_http_exception(exc) from exc
    finally:
        await client.close()


@router.get(
    "/{app_id}/clone-operations/{op_id}",
    response_model=CloneOperationOut,
)
async def get_clone_operation(
    app_id: int,
    op_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = DbSession,
) -> CloneOperationOut:
    user_id = int(current_user["user_id"])
    await _get_verified_app(app_id, user_id, session)
    res = await session.execute(
        select(CloneOperation).where(
            CloneOperation.id == op_id,
            CloneOperation.app_id == app_id,
            CloneOperation.user_id == user_id,
        )
    )
    op = res.scalar_one_or_none()
    if op is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clone operation not found",
        )
    return _row_to_out(op)


@router.get(
    "/{app_id}/clone-operations",
    response_model=list[CloneOperationOut],
)
async def list_clone_operations(
    app_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = DbSession,
) -> list[CloneOperationOut]:
    user_id = int(current_user["user_id"])
    await _get_verified_app(app_id, user_id, session)
    res = await session.execute(
        select(CloneOperation)
        .where(
            CloneOperation.app_id == app_id,
            CloneOperation.user_id == user_id,
        )
        .order_by(CloneOperation.created_at.desc())
        .limit(100)
    )
    rows = res.scalars().all()
    return [_row_to_out(r) for r in rows]


IAP_STEPS_APPLE_REQUIRES = frozenset({"price_schedule", "screenshot"})
ADDED_BY_HAND_DETAIL = (
    "Not copied by the clone. Apple has approved the new product, so this was added by hand. "
    "Compare it with the old product in App Store Connect, prices in every country."
)
ARCHIVE_ONLY = CloneScope(**{**dict.fromkeys(CloneScope.model_fields, False), "auto_archive": True})


def _waits_for_plan(step: dict) -> bool:
    return step.get("detail") == ARCHIVE_WAITS_FOR_PLAN_DETAIL


def _only_archive_failed(step: dict) -> bool:
    return step["name"] == "archive_source" and step["status"] == "failed"


def _incomplete_apple_steps(op: CloneOperation) -> list[dict]:
    return [
        step for step in op.asc_steps_json or []
        if step["status"] not in {"done", "skipped"}
        or (
            step["status"] == "skipped"
            and step.get("detail") in REPAIRABLE_SKIP_DETAILS
        )
    ]


async def _retry_scope(
    op: CloneOperation, app: App, session: AsyncSession,
) -> CloneScope | None:
    """What the cloner must run again, or None when only RevenueCat is left."""
    scope = CloneScope(**(op.scope_json or {}))
    if not (op.target_asc_id and op.asc_steps_json):
        return scope
    incomplete = _incomplete_apple_steps(op)
    if not incomplete:
        return None
    # The archive is only tried after a complete copy. Copying again would replace the
    # review screenshot of a product that may be in review.
    if all(_waits_for_plan(step) or _only_archive_failed(step) for step in incomplete):
        return ARCHIVE_ONLY
    if not await _is_new_product_approved(
        app, op.source_kind, op.target_asc_id, session,
    ):
        return scope
    # Apple approves no product without a price and a review screenshot, so a copy
    # that was skipped, or that failed as a whole, has been made by hand since.
    unfinished = [
        s["name"] for s in incomplete
        if s["status"] != "skipped"
        and not (op.source_kind == "iap" and s["name"] in IAP_STEPS_APPLE_REQUIRES)
    ]
    if not unfinished:
        return None
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail=APPROVED_CLONE_NOT_RERUN_DETAIL.format(steps=", ".join(unfinished)),
    )


async def _retry_revenuecat_part(
    previous: CloneOperation, app: App, user_id: int, session: AsyncSession,
) -> CloneOperationOut:
    """Finish the RevenueCat half of an operation whose Apple half is complete.

    The cloners must not run again on a finished product: some of their steps
    write each time (availability, screenshot, an IAP's whole price schedule),
    and by now the product may be in review or live.
    """
    if previous.source_kind == "subscription":
        await _get_verified_subscription(previous.source_local_id, app.id, session)
        product_type = "subscription"
    else:
        source = await _get_verified_iap(previous.source_local_id, app.id, session)
        product_type = _IAP_TYPE_TO_RC.get(source.iap_type, "non_consumable")

    op = CloneOperation.pending(
        app_id=app.id,
        user_id=user_id,
        source_kind=previous.source_kind,
        source_local_id=previous.source_local_id,
        source_asc_id=previous.source_asc_id,
        source_product_id=previous.source_product_id,
        target_product_id=previous.target_product_id,
        scope_json=previous.scope_json,
        swap_revenuecat=bool(previous.swap_revenuecat),
        new_name=previous.new_name,
    )
    op.target_asc_id = previous.target_asc_id
    # Only what _retry_scope takes as added by hand is still unfinished here. Left as
    # "failed", the finished operation would offer a retry forever.
    op.asc_steps_json = [
        step if step["status"] in {"done", "skipped"}
        else step | {"status": "skipped", "detail": ADDED_BY_HAND_DETAIL}
        for step in previous.asc_steps_json or []
    ]
    async with running_clone(op, session):
        await finalize_swap(
            op=op,
            app=app,
            user_id=user_id,
            session=session,
            swap_revenuecat=op.swap_revenuecat,
            old_product_id=op.source_product_id,
            new_product_id=op.target_product_id,
            product_type=product_type,
            asc_errs=[],
            source_kind=op.source_kind,
            archive_status=next(
                (s["status"] for s in op.asc_steps_json if s["name"] == "archive_source"),
                "skipped",
            ),
        )
    return _row_to_out(op)


@router.post(
    "/{app_id}/clone-operations/{op_id}/retry",
    response_model=CloneOperationOut,
)
async def retry_clone_operation(
    app_id: int,
    op_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    session: AsyncSession = DbSession,
) -> CloneOperationOut:
    """Finish an operation for the same target productId.

    When its App Store Connect steps all completed, only the RevenueCat part
    runs and nothing is written at Apple. Otherwise the clone runs again; the
    cloners detect the created product and skip most of what exists. A product
    Apple has already approved is never cloned onto again, and nothing starts
    while a clone onto the same product id is running.
    """
    user_id = int(current_user["user_id"])
    # Ownership gate — raises 404 if the user does not own the app.
    app = await _get_verified_app(app_id, user_id, session)

    res = await session.execute(
        select(CloneOperation).where(
            CloneOperation.id == op_id,
            CloneOperation.app_id == app_id,
            CloneOperation.user_id == user_id,
        )
    )
    op = res.scalar_one_or_none()
    if op is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clone operation not found",
        )

    if op.source_kind == "iap":
        source_asc_id = (await _get_verified_iap(op.source_local_id, app.id, session)).asc_iap_id
    else:
        source_asc_id = (
            await _get_verified_subscription(op.source_local_id, app.id, session)
        ).asc_subscription_id
    if source_asc_id != op.source_asc_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=SOURCE_DELETED_DETAIL.format(product_id=op.source_product_id),
        )

    scope = await _retry_scope(op, app, session)
    if scope is None:
        return await _retry_revenuecat_part(op, app, user_id, session)

    body = CloneRequest(
        new_product_id=op.target_product_id,
        new_name=op.new_name,
        scope=scope,
        swap_revenuecat=bool(op.swap_revenuecat),
    )

    if op.source_kind == "subscription":
        return await clone_subscription(
            app_id=app_id,
            sub_id=op.source_local_id,
            body=body,
            current_user=current_user,
            session=session,
        )
    return await clone_iap(
        app_id=app_id,
        iap_id=op.source_local_id,
        body=body,
        current_user=current_user,
        session=session,
    )
