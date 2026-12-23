"""Bug 091: the organic rank beside paid results is the one of the campaign's country."""
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from app.db.session import async_session_factory
from app.models.asa import ASACampaign, ASAKeyword, ASAMetricDaily
from app.models.keyword import Keyword, KeywordRanking, KeywordTracking
from app.services.asa.joins import paid_organic_join
from sqlalchemy import select, update
from tests._async_harness import run_async
from tests.test_asa_joins import _ensure_schema, _ensure_territory, _seed_world

NOW = datetime.now(timezone.utc)
HOUR_AGO = NOW - timedelta(hours=1)


async def _join(
    *, storefronts: list[str] | None, checks: dict[str, dict[str, tuple[int | None, datetime]]],
    term: str = "sleep timer", paid_text: str | None = None,
) -> list[tuple[str | None, int | None, int]]:
    """(country, organic rank, impressions) of every row. ``checks``: language -> country -> rank and time;
    ``storefronts`` None: no campaign."""
    await _ensure_schema()
    async with async_session_factory() as session:
        app_id, asc_app_id, ad_group_id, user_id, credential_id = await _seed_world(session)
        if storefronts is not None:
            await session.execute(
                update(ASACampaign).where(ASACampaign.app_id == app_id).values(storefronts=storefronts)
            )
            paid = ASAKeyword(
                ad_group_id=ad_group_id, asa_keyword_id=uuid.uuid4().int >> 96,
                text=paid_text or term, match_type="EXACT", status="ENABLED",
            )
            session.add(paid)
            await session.flush()
            session.add(ASAMetricDaily(
                dim_kind="KEYWORD", dim_id=paid.id, app_adam_id=asc_app_id, credential_id=credential_id,
                date=date.today(), impressions=1000, taps=100, installs=10, spend_amount=50, spend_currency="USD",
            ))
        for locale, ranks in checks.items():
            keyword = await session.scalar(select(Keyword).where(Keyword.text == term, Keyword.locale == locale))
            if keyword is None:
                keyword = Keyword(text=term, locale=locale)
                session.add(keyword)
                await session.flush()
            tracking = KeywordTracking(app_id=app_id, keyword_id=keyword.id)
            session.add(tracking)
            await session.flush()
            for country, (rank, at) in ranks.items():
                session.add(KeywordRanking(
                    tracking_id=tracking.id, territory_id=await _ensure_territory(session, country),
                    rank=rank, recorded_at=at,
                ))
        await session.commit()
        rows = await paid_organic_join(session=session, app_id=app_id, user_id=user_id)
    assert {r["term"] for r in rows} == {term}
    return [(r["territory_code"], r["organic_rank"], r["paid_impressions_30d"]) for r in rows]


@pytest.mark.parametrize(("storefronts", "checks", "expected"), [
    (["US"], {"US": (12, HOUR_AGO), "DE": (3, NOW)}, ("US", 12)),
    (["DE"], {"US": (12, NOW), "DE": (3, HOUR_AGO)}, ("DE", 3)),
    (["DE", "US"], {"US": (12, HOUR_AGO), "DE": (3, NOW)}, ("US", 12)),
    (["DE", "US"], {"FR": (3, NOW)}, ("US", None)),
], ids=["us-campaign", "german-campaign", "several-with-its-own", "several-without-its-own"])
def test_the_rank_is_the_one_of_the_campaigns_country(storefronts, checks, expected):
    assert run_async(_join(storefronts=storefronts, checks={"en-US": checks})) == [(*expected, 1000)]


def test_a_term_tracked_in_two_languages_is_one_row_per_campaign_country():
    rows = run_async(_join(storefronts=["US"], checks={
        "en-US": {"US": (12, NOW)}, "fr-FR": {"FR": (3, NOW)},
    }))

    assert rows == [("US", 12, 1000)]


def test_without_a_campaign_the_country_is_the_home_store_of_the_language():
    rows = run_async(_join(storefronts=None, checks={"de-DE": {"DE": (3, HOUR_AGO), "US": (12, NOW)}}))

    assert rows == [("DE", 3, 0)]


def test_the_match_ignores_upper_case_beyond_ascii():
    rows = run_async(_join(
        storefronts=["RU"], checks={"ru": {"RU": (5, NOW)}}, term="таймер сна", paid_text="Таймер сна",
    ))

    assert rows == [("RU", 5, 1000)]
