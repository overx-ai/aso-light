"""Sync orchestrator for the ASA vertical.

Pulls entities (orgs / campaigns / ad_groups / keywords / negatives /
search_terms — the latter implicitly via reports) and metrics
(performance reports at four grains) into the local DB. Idempotent
upserts; soft-deletes entities that disappeared from Apple. Tracks
per-step status in `ASASyncOperation` so partial failures are visible
and resumable.

The local-app ↔ ASA link is by `App.asc_app_id` == Apple's adam_id, which
is also the value denormalized into `ASAMetricDaily.app_adam_id`. When a
campaign references an adam_id the key's owner has no local App for, we
ingest with `app_id=NULL` (lazy-bind happens later when the user adds
that app via the ASC vertical).
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.app import App
from app.models.asa import (
    ASA_METRIC_GRAIN,
    ASAAdGroup,
    ASACampaign,
    ASACredential,
    ASAKeyword,
    ASAMetricDaily,
    ASANegativeKeyword,
    ASAOrg,
    ASASearchTerm,
    ASASyncOperation,
)
from app.models.credential import ASCCredential
from app.services.asa import campaigns as asa_campaigns
from app.services.asa import reports as asa_reports
from app.services.asa.client import ASAClient
from app.services.asa.errors import ASAAPIError, asa_error_detail

logger = logging.getLogger(__name__)


def _dialect_insert(session: AsyncSession):
    """Pick the right dialect-specific insert for ON CONFLICT support."""
    name = session.bind.dialect.name if session.bind else "sqlite"
    return sqlite_insert if name == "sqlite" else pg_insert


async def _upsert_one(
    session: AsyncSession,
    table,
    values: dict,
    index_elements: list[str],
) -> None:
    insert = _dialect_insert(session)
    stmt = insert(table).values(values)
    update_cols = {
        c: getattr(stmt.excluded, c)
        for c in values.keys()
        if c not in index_elements
    }
    stmt = stmt.on_conflict_do_update(
        index_elements=index_elements,
        set_=update_cols,
    )
    # Savepoints: without them one refused row makes the session unusable for the rest of the sync.
    async with session.begin_nested():
        await session.execute(stmt)


async def store_negative_keywords(
    session: AsyncSession,
    negatives: list[dict[str, Any]],
    *,
    campaign_id: int | None = None,
    ad_group_id: int | None = None,
) -> list[ASANegativeKeyword]:
    """Store what Apple returned for one campaign or one ad group (pass exactly one id)."""
    if campaign_id is not None:
        scope, scope_id = ASANegativeKeyword.campaign_id, campaign_id
    else:
        scope, scope_id = ASANegativeKeyword.ad_group_id, ad_group_id
    for n in negatives:
        await _upsert_one(
            session, ASANegativeKeyword.__table__,
            {
                "campaign_id": campaign_id,
                "ad_group_id": ad_group_id,
                "asa_negative_keyword_id": n["id"],
                "text": n.get("text") or "",
                "match_type": n.get("matchType") or "EXACT",
            },
            index_elements=[scope.key, "asa_negative_keyword_id"],
        )
    rows = await session.scalars(
        select(ASANegativeKeyword)
        .where(
            scope == scope_id,
            ASANegativeKeyword.asa_negative_keyword_id.in_([n["id"] for n in negatives]),
        )
        .order_by(ASANegativeKeyword.id)
        .execution_options(populate_existing=True)
    )
    return list(rows)


def _start_date(cred: ASACredential, full_backfill: bool) -> date:
    today = date.today()
    earliest = today - timedelta(days=90)
    if full_backfill or cred.last_synced_at is None:
        return earliest
    return max(cred.last_synced_at.date() - timedelta(days=1), earliest)


def _dec(value: Any) -> Decimal | None:
    """Coerce an Apple-supplied numeric (often a string) to Decimal, or None.

    Apple returns money/rate amounts as strings; ``Decimal(str(v))`` avoids the
    binary-float rounding that ``float()`` would introduce.
    """
    return Decimal(str(value)) if value is not None else None


def _record_metric(
    *,
    dim_kind: str,
    dim_id: int,
    app_adam_id: str,
    credential_id: int,
    granularity_row: dict[str, Any],
) -> dict[str, Any]:
    """Build one ASAMetricDaily upsert dict from a granularity entry."""
    return {
        "dim_kind": dim_kind,
        "dim_id": dim_id,
        "app_adam_id": app_adam_id,
        "credential_id": credential_id,
        "date": date.fromisoformat(granularity_row["date"]),
        "storefront": granularity_row.get("countryOrRegion"),
        "impressions": int(granularity_row.get("impressions") or 0),
        "taps": int(granularity_row.get("taps") or 0),
        "installs": int(granularity_row.get("installs") or 0),
        "new_downloads": int(granularity_row.get("newDownloads") or 0),
        "redownloads": int(granularity_row.get("redownloads") or 0),
        "spend_amount": Decimal(
            str((granularity_row.get("localSpend") or {}).get("amount") or 0)
        ),
        "spend_currency": (granularity_row.get("localSpend") or {}).get("currency") or "USD",
        "avg_cpa_amount": _dec((granularity_row.get("avgCPA") or {}).get("amount")),
        "avg_cpt_amount": _dec((granularity_row.get("avgCPT") or {}).get("amount")),
        "ttr": _dec(granularity_row.get("ttr")),
        "conversion_rate": _dec(granularity_row.get("conversionRate")),
    }


_GRAIN_COLUMNS = ("dim_kind", "dim_id", "date", "storefront")
_ADDITIVE_COLUMNS = (
    "impressions",
    "taps",
    "installs",
    "new_downloads",
    "redownloads",
    "spend_amount",
)


def _ratio(numerator: Decimal | int, denominator: int) -> Decimal | None:
    return Decimal(numerator) / denominator if denominator else None


def _merge_same_grain(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Sum rows that share a grain.

    Apple's search-term report has one row per keyword that matched the term, but we store one
    dimension per term text: upserting those rows as they come would keep only the last keyword.
    """
    merged: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in rows:
        grain = tuple(row[c] for c in _GRAIN_COLUMNS)
        total = merged.get(grain)
        if total is None:
            merged[grain] = dict(row)
            continue
        # A row without localSpend carries a placeholder currency; the row that spent decides.
        if not total["spend_amount"]:
            total["spend_currency"] = row["spend_currency"]
        for column in _ADDITIVE_COLUMNS:
            total[column] += row[column]
        total["avg_cpa_amount"] = _ratio(total["spend_amount"], total["installs"])
        total["avg_cpt_amount"] = _ratio(total["spend_amount"], total["taps"])
        total["ttr"] = _ratio(total["taps"], total["impressions"])
        total["conversion_rate"] = _ratio(total["installs"], total["taps"])
    return list(merged.values())


async def _upsert_metrics(
    session: AsyncSession, rows: list[dict[str, Any]],
) -> int:
    """Bulk-upsert metric rows. Returns count written.

    Chunks at 500 to bound statement size on PG.
    """
    if not rows:
        return 0
    insert = _dialect_insert(session)
    written = 0
    for i in range(0, len(rows), 500):
        chunk = rows[i:i + 500]
        stmt = insert(ASAMetricDaily.__table__).values(chunk)
        update_cols = {
            c: getattr(stmt.excluded, c)
            for c in chunk[0].keys()
            if c not in _GRAIN_COLUMNS
        }
        stmt = stmt.on_conflict_do_update(
            index_elements=ASA_METRIC_GRAIN,
            set_=update_cols,
        )
        async with session.begin_nested():
            await session.execute(stmt)
        written += len(chunk)
    return written


async def run_sync(
    *,
    session: AsyncSession,
    credential_id: int,
    user_id: int,
    full_backfill: bool = False,
) -> ASASyncOperation:
    """Execute one sync run; return the populated ASASyncOperation row."""
    cred = (
        await session.execute(
            select(ASACredential).where(
                ASACredential.id == credential_id,
                ASACredential.user_id == user_id,
            )
        )
    ).scalar_one()

    op = ASASyncOperation(
        credential_id=cred.id,
        user_id=user_id,
        status="running",
        full_backfill=full_backfill,
        steps=[],
        error_log=[],
        started_at=datetime.now(timezone.utc),
    )
    session.add(op)
    await session.flush()

    steps: list[dict] = []
    errors: list[str] = []

    def note(what: str, exc: Exception) -> None:
        logger.warning(
            "ASA sync cred=%s %s: %s", credential_id, what, exc,
            exc_info=not isinstance(exc, ASAAPIError),
        )
        errors.append(f"{what}: {asa_error_detail(exc)}")

    client: ASAClient | None = None
    try:
        client = await ASAClient.from_credential(cred)
        # ---- step: orgs ----
        steps.append({"name": "orgs", "status": "running"})
        try:
            orgs_data = await asa_campaigns.list_orgs_for_credential(client)
            for o in orgs_data:
                attrs = o.get("attributes", o)
                await _upsert_one(
                    session, ASAOrg.__table__,
                    {
                        "credential_id": cred.id,
                        "asa_org_id": o.get("orgId") or attrs.get("orgId"),
                        "name": attrs.get("orgName") or attrs.get("name", ""),
                        "currency": attrs.get("currency") or "USD",
                        "timezone": (
                            attrs.get("timeZone") or attrs.get("timezone") or "UTC"
                        ),
                        "role": (
                            (attrs.get("roleNames") or [None])[0]
                            if isinstance(attrs.get("roleNames"), list)
                            else None
                        ),
                    },
                    index_elements=["credential_id", "asa_org_id"],
                )
            await session.flush()
            steps[-1]["status"] = "done"
        except Exception as exc:
            steps[-1]["status"] = "failed"
            steps[-1]["detail"] = asa_error_detail(exc)
            raise

        orgs = (
            await session.execute(
                select(ASAOrg).where(ASAOrg.credential_id == cred.id)
            )
        ).scalars().all()

        # ---- per-org: campaigns / ad_groups / keywords / negatives ----
        for org in orgs:
            steps.append({
                "name": f"org_{org.asa_org_id}_entities",
                "status": "running",
            })
            try:
                camps = await asa_campaigns.list_campaigns(
                    client, org_id=org.asa_org_id,
                )
                seen_camp_asa_ids: set[int] = set()
                for c in camps:
                    seen_camp_asa_ids.add(c["id"])
                    adam_id = str(
                        c.get("adamId")
                        or (c.get("app") or {}).get("adamId")
                        or ""
                    )
                    local_app_id = await session.scalar(
                        select(App.id)
                        .join(ASCCredential, App.credential_id == ASCCredential.id)
                        .where(App.asc_app_id == adam_id, ASCCredential.user_id == user_id)
                        .order_by(App.id)
                        .limit(1)
                    )
                    await _upsert_one(
                        session, ASACampaign.__table__,
                        {
                            "org_id": org.id,
                            "asa_campaign_id": c["id"],
                            "app_id": local_app_id,
                            "app_adam_id": adam_id,
                            "name": c.get("name") or "",
                            "status": c.get("status") or "ENABLED",
                            "supply_sources": c.get("supplySources"),
                            "daily_budget_amount": (
                                (c.get("dailyBudgetAmount") or {}).get("amount")
                            ),
                            "daily_budget_currency": (
                                (c.get("dailyBudgetAmount") or {}).get("currency")
                            ),
                            "storefronts": c.get("countriesOrRegions"),
                            "archived_at": None,
                        },
                        index_elements=["org_id", "asa_campaign_id"],
                    )
                # archive missing campaigns
                local_camps = (
                    await session.execute(
                        select(ASACampaign).where(ASACampaign.org_id == org.id)
                    )
                ).scalars().all()
                for lc in local_camps:
                    if (
                        lc.asa_campaign_id not in seen_camp_asa_ids
                        and lc.archived_at is None
                    ):
                        lc.archived_at = datetime.now(timezone.utc)

                # ad groups + keywords + negatives per non-archived campaign
                for camp in [c for c in local_camps if c.archived_at is None]:
                    ags_data = await asa_campaigns.list_ad_groups(
                        client,
                        org_id=org.asa_org_id,
                        campaign_id=camp.asa_campaign_id,
                    )
                    seen_ag_asa_ids: set[int] = set()
                    for ag in ags_data:
                        seen_ag_asa_ids.add(ag["id"])
                        await _upsert_one(
                            session, ASAAdGroup.__table__,
                            {
                                "campaign_id": camp.id,
                                "asa_ad_group_id": ag["id"],
                                "name": ag.get("name") or "",
                                "status": ag.get("status") or "ENABLED",
                                "default_bid_amount": (
                                    (ag.get("defaultBidAmount") or {}).get("amount")
                                ),
                                "default_bid_currency": (
                                    (ag.get("defaultBidAmount") or {}).get("currency")
                                ),
                                "age_range": ag.get("automatedKeywordsOptIn"),
                                "gender": ag.get("gender"),
                                "device_class": ag.get("deviceClass"),
                                "archived_at": None,
                            },
                            index_elements=["campaign_id", "asa_ad_group_id"],
                        )
                    local_ags = (
                        await session.execute(
                            select(ASAAdGroup).where(
                                ASAAdGroup.campaign_id == camp.id
                            )
                        )
                    ).scalars().all()
                    for lag in local_ags:
                        if (
                            lag.asa_ad_group_id not in seen_ag_asa_ids
                            and lag.archived_at is None
                        ):
                            lag.archived_at = datetime.now(timezone.utc)

                    # keywords + negatives per non-archived ad group
                    for ag in [a for a in local_ags if a.archived_at is None]:
                        kws = await asa_campaigns.list_targeting_keywords(
                            client,
                            org_id=org.asa_org_id,
                            campaign_id=camp.asa_campaign_id,
                            ad_group_id=ag.asa_ad_group_id,
                        )
                        for kw in kws:
                            await _upsert_one(
                                session, ASAKeyword.__table__,
                                {
                                    "ad_group_id": ag.id,
                                    "asa_keyword_id": kw["id"],
                                    "text": kw.get("text") or "",
                                    "match_type": kw.get("matchType") or "BROAD",
                                    "bid_amount": (
                                        (kw.get("bidAmount") or {}).get("amount")
                                    ),
                                    "bid_currency": (
                                        (kw.get("bidAmount") or {}).get("currency")
                                    ),
                                    "status": kw.get("status") or "ENABLED",
                                    "archived_at": None,
                                },
                                index_elements=["ad_group_id", "asa_keyword_id"],
                            )

                        # negatives at ad-group level
                        ag_negs = (
                            await asa_campaigns.list_negative_keywords_ad_group(
                                client,
                                org_id=org.asa_org_id,
                                campaign_id=camp.asa_campaign_id,
                                ad_group_id=ag.asa_ad_group_id,
                            )
                        )
                        await store_negative_keywords(session, ag_negs, ad_group_id=ag.id)

                    # negatives at campaign level
                    camp_negs = await asa_campaigns.list_negative_keywords_campaign(
                        client,
                        org_id=org.asa_org_id,
                        campaign_id=camp.asa_campaign_id,
                    )
                    await store_negative_keywords(session, camp_negs, campaign_id=camp.id)

                steps[-1]["status"] = "done"
            except Exception as exc:  # noqa: BLE001
                steps[-1]["status"] = "failed"
                steps[-1]["detail"] = asa_error_detail(exc)
                note(f"org {org.asa_org_id} entities", exc)

        # ---- step: metrics ----
        steps.append({"name": "metrics", "status": "running"})
        start = _start_date(cred, full_backfill)
        end = date.today()
        metrics_total = 0

        for org in orgs:
            local_camps = (
                await session.execute(
                    select(ASACampaign).where(
                        ASACampaign.org_id == org.id,
                        ASACampaign.archived_at.is_(None),
                    )
                )
            ).scalars().all()
            try:
                # campaign-level
                rows = await asa_reports.campaign_report(
                    client, org_id=org.asa_org_id, start=start, end=end,
                )
                payload: list[dict] = []
                for r in rows:
                    meta = r.get("metadata") or {}
                    asa_camp_id = meta.get("campaignId") or meta.get("id")
                    local = next(
                        (c for c in local_camps if c.asa_campaign_id == asa_camp_id),
                        None,
                    )
                    if local is None:
                        continue
                    for gp in (r.get("granularity") or []):
                        payload.append(_record_metric(
                            dim_kind="CAMPAIGN",
                            dim_id=local.id,
                            app_adam_id=local.app_adam_id,
                            credential_id=cred.id,
                            granularity_row=gp,
                        ))
                metrics_total += await _upsert_metrics(session, payload)
            except Exception as exc:  # noqa: BLE001
                note(f"campaign report org={org.asa_org_id}", exc)

            for camp in local_camps:
                local_ags = (
                    await session.execute(
                        select(ASAAdGroup).where(
                            ASAAdGroup.campaign_id == camp.id
                        )
                    )
                ).scalars().all()
                # ad-group-level
                try:
                    rows = await asa_reports.ad_group_report(
                        client,
                        org_id=org.asa_org_id,
                        campaign_id=camp.asa_campaign_id,
                        start=start, end=end,
                    )
                    payload = []
                    for r in rows:
                        meta = r.get("metadata") or {}
                        asa_ag_id = meta.get("adGroupId") or meta.get("id")
                        local = next(
                            (a for a in local_ags if a.asa_ad_group_id == asa_ag_id),
                            None,
                        )
                        if local is None:
                            continue
                        for gp in (r.get("granularity") or []):
                            payload.append(_record_metric(
                                dim_kind="AD_GROUP",
                                dim_id=local.id,
                                app_adam_id=camp.app_adam_id,
                                credential_id=cred.id,
                                granularity_row=gp,
                            ))
                    metrics_total += await _upsert_metrics(session, payload)
                except Exception as exc:  # noqa: BLE001
                    note(f"ad_group report camp={camp.asa_campaign_id}", exc)

                # keyword + search-term reports per ad group
                for ag in [a for a in local_ags if a.archived_at is None]:
                    try:
                        krs = await asa_reports.keyword_report(
                            client,
                            org_id=org.asa_org_id,
                            campaign_id=camp.asa_campaign_id,
                            ad_group_id=ag.asa_ad_group_id,
                            start=start, end=end,
                        )
                        local_kws = (
                            await session.execute(
                                select(ASAKeyword).where(
                                    ASAKeyword.ad_group_id == ag.id
                                )
                            )
                        ).scalars().all()
                        payload = []
                        for r in krs:
                            meta = r.get("metadata") or {}
                            asa_kw_id = meta.get("keywordId") or meta.get("id")
                            local = next(
                                (k for k in local_kws if k.asa_keyword_id == asa_kw_id),
                                None,
                            )
                            if local is None:
                                continue
                            for gp in (r.get("granularity") or []):
                                payload.append(_record_metric(
                                    dim_kind="KEYWORD",
                                    dim_id=local.id,
                                    app_adam_id=camp.app_adam_id,
                                    credential_id=cred.id,
                                    granularity_row=gp,
                                ))
                        metrics_total += await _upsert_metrics(session, payload)
                    except Exception as exc:  # noqa: BLE001
                        note(f"keyword report ag={ag.asa_ad_group_id}", exc)

                    try:
                        srs = await asa_reports.search_term_report(
                            client,
                            org_id=org.asa_org_id,
                            campaign_id=camp.asa_campaign_id,
                            ad_group_id=ag.asa_ad_group_id,
                            start=start, end=end,
                        )
                        payload = []
                        for r in srs:
                            meta = r.get("metadata") or {}
                            text = meta.get("searchTermText") or ""
                            match = meta.get("searchTermType") or "BROAD"
                            if not text:
                                continue
                            existing = (
                                await session.execute(
                                    select(ASASearchTerm).where(
                                        ASASearchTerm.ad_group_id == ag.id,
                                        ASASearchTerm.text == text,
                                        ASASearchTerm.match_type == match,
                                    )
                                )
                            ).scalar_one_or_none()
                            if existing is None:
                                existing = ASASearchTerm(
                                    ad_group_id=ag.id,
                                    text=text,
                                    match_type=match,
                                    source="SEARCHTERM",
                                )
                                async with session.begin_nested():
                                    session.add(existing)
                            payload.extend(
                                _record_metric(
                                    dim_kind="SEARCH_TERM",
                                    dim_id=existing.id,
                                    app_adam_id=camp.app_adam_id,
                                    credential_id=cred.id,
                                    granularity_row=gp,
                                )
                                for gp in (r.get("granularity") or [])
                            )
                        metrics_total += await _upsert_metrics(
                            session, _merge_same_grain(payload)
                        )
                    except Exception as exc:  # noqa: BLE001
                        note(f"search term report ag={ag.asa_ad_group_id}", exc)

        steps[-1]["status"] = "done"
        steps[-1]["detail"] = f"{metrics_total} metric rows upserted"

        op.status = "partial" if errors else "done"
        # The next sync asks for the days since then, so a gap would never be filled.
        if not errors:
            cred.last_synced_at = datetime.now(timezone.utc)

    except Exception as exc:  # noqa: BLE001 — top-level fatal
        op.status = "failed"
        note("sync", exc)
    finally:
        if client:
            await client.aclose()
        op.completed_at = datetime.now(timezone.utc)
        op.steps = steps
        op.error_log = errors
        await session.flush()

    return op
