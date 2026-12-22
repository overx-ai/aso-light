from __future__ import annotations

import asyncio
import uuid
from decimal import Decimal
from unittest.mock import AsyncMock

from sqlalchemy import select

from app.core.security import encrypt_value, hash_password
from app.db.base import Base
from app.db.session import async_session_factory, engine
from app.models.asa import ASACredential, ASAMetricDaily
from app.models.user import User
from app.services.asa import sync


def _term_row(keyword_id: int, impressions: int, taps: int, spend: str) -> dict:
    return {
        "metadata": {"keywordId": keyword_id, "searchTermText": "habit tracker"},
        "granularity": [
            {
                "date": "2026-08-01",
                "impressions": impressions,
                "taps": taps,
                "ttr": taps / impressions,
                "localSpend": {"amount": spend, "currency": "USD"},
            }
        ],
    }


def _stub_apple(monkeypatch) -> None:
    monkeypatch.setattr(
        sync.ASAClient, "from_credential", AsyncMock(return_value=AsyncMock())
    )
    entities = {
        "list_orgs_for_credential": [{"orgId": 1, "orgName": "org"}],
        "list_campaigns": [{"id": 10, "adamId": 999, "name": "camp"}],
        "list_ad_groups": [{"id": 20, "name": "ag"}],
        "list_targeting_keywords": [],
        "list_negative_keywords_ad_group": [],
        "list_negative_keywords_campaign": [],
    }
    for name, value in entities.items():
        monkeypatch.setattr(sync.asa_campaigns, name, AsyncMock(return_value=value))
    reports = {
        "campaign_report": [],
        "ad_group_report": [],
        "keyword_report": [],
        "search_term_report": [
            _term_row(1, 100, 10, "5.00"),
            _term_row(2, 300, 10, "3.00"),
        ],
    }
    for name, value in reports.items():
        monkeypatch.setattr(sync.asa_reports, name, AsyncMock(return_value=value))


def test_term_matched_by_two_keywords_is_summed_and_survives_a_resync(monkeypatch) -> None:
    _stub_apple(monkeypatch)

    async def run() -> list[ASAMetricDaily]:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with async_session_factory() as session:
            user = User(
                email=f"term-{uuid.uuid4().hex}@x.x",
                password_hash=hash_password("xxxxxxxx"),
                name="Term",
            )
            session.add(user)
            await session.flush()
            cred = ASACredential(
                user_id=user.id,
                name="cred",
                client_id_ciphertext=encrypt_value("cid"),
                team_id_ciphertext=encrypt_value("tid"),
                key_id="k",
                private_key_ciphertext=encrypt_value("pk"),
            )
            session.add(cred)
            await session.flush()

            for _ in range(2):
                op = await sync.run_sync(
                    session=session, credential_id=cred.id, user_id=user.id
                )
                assert op.error_log == []

            return list(
                (
                    await session.execute(
                        select(ASAMetricDaily).where(
                            ASAMetricDaily.credential_id == cred.id
                        )
                    )
                ).scalars()
            )

    rows = asyncio.run(run())

    assert len(rows) == 1
    assert (rows[0].impressions, rows[0].taps) == (400, 20)
    assert rows[0].spend_amount == Decimal("8")
    assert rows[0].ttr == Decimal("0.05")
    assert rows[0].avg_cpt_amount == Decimal("0.4")
    assert rows[0].avg_cpa_amount is None


def test_merged_currency_comes_from_the_row_that_spent() -> None:
    def record(granularity: dict) -> dict:
        return sync._record_metric(
            dim_kind="SEARCH_TERM",
            dim_id=1,
            app_adam_id="999",
            credential_id=1,
            granularity_row={"date": "2026-08-01", **granularity},
        )

    unspent = record({"impressions": 5})
    spent = record({"taps": 1, "localSpend": {"amount": "2.50", "currency": "EUR"}})

    for rows in ([unspent, spent], [spent, unspent]):
        (merged,) = sync._merge_same_grain(rows)
        assert (merged["spend_amount"], merged["spend_currency"]) == (Decimal("2.50"), "EUR")
