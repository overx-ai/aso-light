"""MCP tools for ASO Check — listing audit across locales."""

from __future__ import annotations

from app.mcp.context import get_user_id, resolve_app, session_scope
from app.mcp.server import mcp
from app.schemas.aso_check import AsoCheckOut, PaidCoverage
from app.services.aso_check.service import check_listing


@mcp.tool(name="aso_aso_check")
async def aso_check_tool(app_id: int) -> AsoCheckOut:
    """Audit the synced listing and score it 0-100 per country, with the fixes that gain most.

    Read-only and instant: stored data only, no request to Apple. ``countries`` has one entry per
    country whose language the app has: ``score`` from rankings (40), listing (40) and competition
    (20), our own estimate. Parts in ``missing`` are unknown and left out, not 0. ``fixes`` holds up
    to five, the most valuable first. A fix with ``value`` gives the complete new keyword field,
    checked to fit: show it to the user, then use ``metadata_update_locale`` with kind ``version``.
    A locale that the app does not have yet needs ``metadata_create_locale`` instead. Nothing is
    applied here. While ``keywords_editable`` is false, the keyword field changes only with a new version.
    ``items`` lists empty fields, length, wasted characters and bad links per locale.
    For current values run ``metadata_sync`` and ``keywords_refresh_rankings`` first;
    ``unchecked`` counts keywords without a popularity.
    """
    async with session_scope() as session:
        await resolve_app(app_id, session)
        out = await check_listing(session, app_id)

        from app.services.asa.joins import paid_organic_join

        paid = await paid_organic_join(
            session=session, app_id=app_id, user_id=get_user_id(), days=30,
        )
        if paid:
            # A term has one row per country.
            out.paid_coverage = PaidCoverage(
                tracked_with_paid=list(dict.fromkeys(p["term"] for p in paid if p["paid_impressions_30d"] > 0)),
                tracked_without_paid=list(dict.fromkeys(p["term"] for p in paid if p["paid_impressions_30d"] == 0)),
            )
        return out
