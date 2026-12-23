"""Service-layer join + insight queries between ASA data and our tracked keywords.

These are read-only over the local DB; no Apple network calls. They are
designed to be cheap enough to power a UI table or an MCP tool response
in real time without an explicit cache layer.

Note: the local schema stores the keyword text on `Keyword.text` and the
organic rank on `KeywordRanking.rank` (most recent recorded_at), with
`KeywordTracking` acting as the join row between an `App` and a
`Keyword`. The local-app ↔ ASA fact-table link goes through
`App.asc_app_id`, which equals Apple's adam_id and is the same string
denormalized into `ASAMetricDaily.app_adam_id`.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app import App
from app.models.asa import (
    ASAAdGroup,
    ASACampaign,
    ASAKeyword,
    ASAMetricDaily,
    ASASearchTerm,
)
from app.models.keyword import Keyword, KeywordTracking
from app.services.asa.analytics import owned_credential_ids, window_cutoff
from app.services.keywords.tracked import terms_in_one_country

# For campaigns that run in several countries, none of them the keyword's own.
FALLBACK_COUNTRY = "US"


@dataclass(slots=True)
class _Paid:
    """Paid results of one keyword text over all its campaigns."""

    impressions: int = 0
    taps: int = 0
    installs: int = 0
    spend: Decimal = Decimal("0")
    currency: str | None = None
    countries: set[str] = field(default_factory=set)


NOTHING_PAID = _Paid()


async def _paid_by_text(
    session: AsyncSession, *, app_adam_id: str, user_id: int, cutoff: date,
) -> dict[str, _Paid]:
    """Casefolded in Python, because SQLite's ``lower()`` knows only ASCII."""
    rows = (await session.execute(
        select(
            ASAKeyword.text,
            ASAAdGroup.campaign_id,
            func.sum(ASAMetricDaily.impressions).label("impressions"),
            func.sum(ASAMetricDaily.taps).label("taps"),
            func.sum(ASAMetricDaily.installs).label("installs"),
            func.sum(ASAMetricDaily.spend_amount).label("spend"),
            func.max(ASAMetricDaily.spend_currency).label("currency"),
        )
        .select_from(ASAKeyword)
        .join(
            ASAMetricDaily,
            (ASAMetricDaily.dim_kind == "KEYWORD")
            & (ASAMetricDaily.dim_id == ASAKeyword.id)
            & (ASAMetricDaily.date >= cutoff)
            & (ASAMetricDaily.app_adam_id == app_adam_id)
            & (ASAMetricDaily.credential_id.in_(owned_credential_ids(user_id))),
        )
        .join(ASAAdGroup, ASAAdGroup.id == ASAKeyword.ad_group_id)
        .where(ASAKeyword.archived_at.is_(None))
        .group_by(ASAKeyword.text, ASAAdGroup.campaign_id)
    )).all()
    storefronts = dict((await session.execute(
        select(ASACampaign.id, ASACampaign.storefronts)
        .where(ASACampaign.id.in_({row.campaign_id for row in rows}))
    )).tuples().all())
    paid: dict[str, _Paid] = defaultdict(_Paid)
    for row in rows:
        total = paid[row.text.casefold()]
        total.impressions += row.impressions
        total.taps += row.taps
        total.installs += row.installs
        total.spend += Decimal(str(row.spend))
        total.currency = max(total.currency or "", row.currency)
        total.countries.update(storefronts[row.campaign_id] or ())
    return paid


def _shown_country(main_country: str, paid: _Paid) -> str:
    """The keyword's own country if nothing is paid elsewhere, else one where the campaigns run."""
    if not paid.countries or main_country in paid.countries:
        return main_country
    return FALLBACK_COUNTRY if FALLBACK_COUNTRY in paid.countries else min(paid.countries)


async def paid_organic_join(
    *, session: AsyncSession, app_id: int, user_id: int, days: int = 30,
) -> list[dict[str, Any]]:
    """Join tracked-organic keywords against ASA keyword metrics over a window.

    Output shape matches `app.schemas.asa.PaidOrganicJoinRow`. Match is
    case-insensitive on text. Tracked terms with no matching ASA keyword
    return zeros in the paid_*_30d columns and currency=None.

    One row per term and country. The rank is the one of `territory_code`, a
    country of the campaigns (see `_shown_country`), and None if it was never
    checked there. The paid columns are the sum over all countries.

    Metrics are scoped to credentials owned by `user_id` (cross-tenant
    isolation). The window is inclusive of today (`days=30` ⇒ 30 calendar
    days). Multi-currency note: a tracked keyword whose ASA spend spans
    multiple currencies is summed across currencies and reported under a
    single representative currency (the last by alphabet); per-currency
    splitting is not applied here.
    """
    app = (await session.execute(select(App).where(App.id == app_id))).scalar_one()
    paid = await _paid_by_text(
        session, app_adam_id=app.asc_app_id, user_id=user_id, cutoff=window_cutoff(days),
    )

    def country_of(text: str, main_country: str) -> str:
        return _shown_country(main_country, paid.get(text.casefold(), NOTHING_PAID))

    return [
        {
            "term": term.text,
            "territory_code": country,
            "organic_rank": term.rank,
            "paid_impressions_30d": match.impressions,
            "paid_taps_30d": match.taps,
            "paid_installs_30d": match.installs,
            "paid_spend_30d": match.spend,
            "paid_spend_currency": match.currency,
        }
        for country, terms in (await terms_in_one_country(session, app_id, country_of)).items()
        for term in terms
        for match in (paid.get(term.text.casefold(), NOTHING_PAID),)
    ]


async def suggest_organic_keywords_to_track(
    *, session: AsyncSession, app_id: int, user_id: int, days: int = 30,
    min_taps: int = 20,
) -> list[dict[str, Any]]:
    """Search terms with >= min_taps not already in tracked organic keywords.

    Surfaces ASA-driven discovery: terms that converted in paid that we
    aren't yet measuring in the organic keyword tracker. Metrics are scoped to
    credentials owned by `user_id`; the window is inclusive of today.
    """
    app = (await session.execute(select(App).where(App.id == app_id))).scalar_one()
    cutoff = window_cutoff(days)
    stmt = (
        select(
            ASASearchTerm.text,
            func.sum(ASAMetricDaily.taps).label("taps"),
            func.sum(ASAMetricDaily.installs).label("installs"),
        )
        .join(
            ASAMetricDaily,
            (ASAMetricDaily.dim_kind == "SEARCH_TERM")
            & (ASAMetricDaily.dim_id == ASASearchTerm.id)
            & (ASAMetricDaily.date >= cutoff)
            & (ASAMetricDaily.app_adam_id == app.asc_app_id)
            & (ASAMetricDaily.credential_id.in_(owned_credential_ids(user_id))),
        )
        .group_by(ASASearchTerm.text)
        .having(func.sum(ASAMetricDaily.taps) >= min_taps)
    )
    rows = (await session.execute(stmt)).all()
    tracked_rows = (
        await session.execute(
            select(Keyword.text)
            .join(KeywordTracking, KeywordTracking.keyword_id == Keyword.id)
            .where(KeywordTracking.app_id == app_id)
        )
    ).all()
    tracked = {r[0].lower() for r in tracked_rows}
    return [
        {"text": r.text, "taps": int(r.taps), "installs": int(r.installs)}
        for r in rows
        if r.text.lower() not in tracked
    ]


async def suggest_negative_candidates(
    *, session: AsyncSession, app_id: int, user_id: int, days: int = 30,
    min_spend: float = 10.0, max_conv_rate: float = 0.005,
) -> list[dict[str, Any]]:
    """Search terms wasting spend with low conversion (negative-keyword candidates).

    `min_spend` and `max_conv_rate` are float for ergonomic API surfaces;
    internally we compare against the Numeric/Decimal columns and return
    Decimal spend / conversion_rate. Metrics are scoped to credentials owned
    by `user_id`; the window is inclusive of today.

    Rows are grouped by `spend_currency` so each candidate's spend is a clean
    single-currency Decimal (a term advertised in two currencies yields two
    rows, each carrying its own `spend_currency`). `min_spend` is therefore
    applied per-currency.

    A row names the ad group that paid, the place to block the term. Archived ad groups and
    campaigns pay no more and are left out.
    """
    app = (await session.execute(select(App).where(App.id == app_id))).scalar_one()
    cutoff = window_cutoff(days)
    min_spend_dec = Decimal(str(min_spend))
    max_conv_dec = Decimal(str(max_conv_rate))
    stmt = (
        select(
            ASASearchTerm.id,
            ASASearchTerm.text,
            ASASearchTerm.ad_group_id,
            ASAAdGroup.name.label("ad_group_name"),
            ASACampaign.name.label("campaign_name"),
            func.sum(ASAMetricDaily.spend_amount).label("spend"),
            func.sum(ASAMetricDaily.taps).label("taps"),
            func.sum(ASAMetricDaily.installs).label("installs"),
            ASAMetricDaily.spend_currency.label("currency"),
        )
        .join(ASAAdGroup, ASAAdGroup.id == ASASearchTerm.ad_group_id)
        .join(ASACampaign, ASACampaign.id == ASAAdGroup.campaign_id)
        .join(
            ASAMetricDaily,
            (ASAMetricDaily.dim_kind == "SEARCH_TERM")
            & (ASAMetricDaily.dim_id == ASASearchTerm.id)
            & (ASAMetricDaily.date >= cutoff)
            & (ASAMetricDaily.app_adam_id == app.asc_app_id)
            & (ASAMetricDaily.credential_id.in_(owned_credential_ids(user_id))),
        )
        .where(ASAAdGroup.archived_at.is_(None), ASACampaign.archived_at.is_(None))
        .group_by(
            ASASearchTerm.id,
            ASASearchTerm.text,
            ASASearchTerm.ad_group_id,
            ASAAdGroup.name,
            ASACampaign.name,
            ASAMetricDaily.spend_currency,
        )
        .having(func.sum(ASAMetricDaily.spend_amount) >= min_spend_dec)
        .order_by(func.sum(ASAMetricDaily.spend_amount).desc())
    )
    out: list[dict[str, Any]] = []
    for r in (await session.execute(stmt)).all():
        taps = int(r.taps or 0)
        installs = int(r.installs or 0)
        conv = Decimal(installs) / Decimal(taps) if taps else Decimal("0")
        if conv <= max_conv_dec:
            out.append({
                "search_term_id": r.id,
                "text": r.text,
                "ad_group_id": r.ad_group_id,
                "ad_group_name": r.ad_group_name,
                "campaign_name": r.campaign_name,
                "spend": Decimal(str(r.spend or 0)),
                "spend_currency": r.currency,
                "taps": taps,
                "installs": installs,
                "conversion_rate": conv,
            })
    return out
