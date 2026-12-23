"""Price-apply safety band — a single Decimal source of truth.

The ±50% guard ("skip a territory if the new price differs from the
current price by more than this fraction in either direction") was
previously duplicated three times across the subscription/IAP apply
paths and the MCP tools, each computing in float. This module holds the
band constants and the one comparison helper so the policy is enforced
identically everywhere, in Decimal.
"""

from __future__ import annotations

from decimal import Decimal

from app.schemas.pricing import PriceApplySkippedItem

# Skip territories where the new price differs from the current price by
# more than this fraction in either direction.
SAFETY_BAND_PCT = Decimal("0.50")
SAFETY_MAX_UP = Decimal("1") + SAFETY_BAND_PCT
SAFETY_MAX_DOWN = Decimal("1") - SAFETY_BAND_PCT
SAFETY_LABEL = f"±{int(SAFETY_BAND_PCT * 100)}%"
UNKNOWN_CURRENT_PRICE_REASON = "current price unknown — sync first"


def exceeds_safety_band(
    current: Decimal | float | int,
    new: Decimal | float | int,
) -> bool:
    """Return True if ``new`` is more than ±50% away from ``current``.

    Computed in Decimal to remove float nondeterminism. The boundary is
    strict: exactly ±50% is allowed (returns False), just-over is not.
    """
    current_dec = current if isinstance(current, Decimal) else Decimal(str(current))
    new_dec = new if isinstance(new, Decimal) else Decimal(str(new))
    return (
        new_dec > current_dec * SAFETY_MAX_UP
        or new_dec < current_dec * SAFETY_MAX_DOWN
    )


def keeps_current_price(
    on_increase: bool, current_price: float | None, new_price: float | None,
) -> bool:
    """Apple's ``preserveCurrentPrice`` for one territory: only on an increase.

    Preserving on a decrease would leave existing subscribers paying the
    old, higher price.
    """
    return (
        on_increase and current_price is not None and new_price is not None
        and new_price > current_price
    )


def safety_skip_item(
    territory_code: str,
    *,
    current_price: float | None,
    new_price: float,
    force: bool,
    starts_on: str | None = None,
) -> PriceApplySkippedItem | None:
    """Build a skip record if ``new_price`` trips the ±50% band, else None.

    Returns None when the territory should be applied: ``force`` opted out,
    no current price to compare against, or the change is within the band.
    A stored non-positive price is a failed read, not a price: the band
    cannot be computed from it, so the territory is skipped even with ``force``.
    ``starts_on`` is the ISO date of a ``current_price`` that is not in effect yet.
    Shared by the subscription/IAP apply paths (REST router and MCP tools)
    so the skip reason text and diff math stay identical everywhere.
    """
    if current_price is None:
        return None
    if current_price <= 0:
        return PriceApplySkippedItem(
            territory_code=territory_code,
            reason=UNKNOWN_CURRENT_PRICE_REASON,
            current_price=current_price,
            new_price=new_price,
        )
    if force or not exceeds_safety_band(current_price, new_price):
        return None
    diff_pct = round(((new_price - current_price) / current_price) * 100, 2)
    upcoming = f" from the price that starts on {starts_on}" if starts_on else ""
    return PriceApplySkippedItem(
        territory_code=territory_code,
        reason=f"Price change {diff_pct:+}%{upcoming} exceeds safety limit ({SAFETY_LABEL})",
        current_price=current_price,
        new_price=new_price,
        diff_percent=diff_pct,
    )
