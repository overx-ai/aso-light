"""Spec 033: bulk import of keywords with popularity, difficulty and ranks."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from fastmcp import Client
from sqlalchemy import func, select

import app.mcp.context as mcp_context
from app.api.v1 import keywords as rest
from app.db.session import async_session_factory
from app.mcp.server import mcp
from app.models.keyword import KeywordRanking, KeywordTracking
from app.models.territory import Territory
from app.schemas.keyword import KeywordImportIn, KeywordImportRow
from app.services.asa.joins import paid_organic_join
from app.services.keyword_intel.base import KeywordIntel, pick_popularity, upsert_intel
from app.services.keywords.importer import NOT_RANKED
from app.services.listing.service import ListingOptimizerService
from tests._async_harness import run_async
from tests.test_keyword_hardening import (
    _ensure_schema,
    _fake_access_token,
    _seed_app_with_keywords,
)

NOW = datetime.now(timezone.utc)
LAST_MONTH = NOW - timedelta(days=28)


class _World:
    def __init__(self, seeded: dict[str, int]) -> None:
        self.app_id = seeded["app_id"]
        self.owner = {"user_id": seeded["owner_user_id"]}

    async def load(self, *rows: dict, user: dict | None = None):
        body = KeywordImportIn(rows=[KeywordImportRow(**row) for row in rows])
        async with async_session_factory() as session:
            out = await rest.import_tracked_keywords(self.app_id, body, user or self.owner, session)
            await session.commit()
            return out

    async def listed(self) -> dict[str, object]:
        async with async_session_factory() as session:
            rows = await rest.list_tracked_keywords(self.app_id, None, self.owner, session)
        return {row.keyword.text: row for row in rows}

    async def count_ranks(self) -> int:
        async with async_session_factory() as session:
            return await session.scalar(
                select(func.count(KeywordRanking.id)).join(KeywordTracking)
                .where(KeywordTracking.app_id == self.app_id)
            )

    async def live_check(self, text: str, rank: int | None, store: str = "US") -> None:
        async with async_session_factory() as session:
            session.add(KeywordRanking(
                tracking_id=(await self.listed())[text].id, rank=rank, recorded_at=datetime.now(timezone.utc),
                territory_id=await session.scalar(select(Territory.id).where(Territory.code == store)),
            ))
            await session.commit()


async def _world() -> _World:
    await _ensure_schema()
    async with async_session_factory() as session:
        known = set((await session.execute(select(Territory.code))).scalars())
        session.add_all(
            Territory(code=code, name=code, currency_code="USD")
            for code in {"US", "GB", "UA", "DE", "AT"} - known
        )
        await session.commit()
    return _World(await _seed_app_with_keywords(0))


def _counts(out) -> tuple[int, int, int, int]:
    return out.added, out.updated, out.unchanged, len(out.skipped)


@pytest.mark.parametrize("dated", [True, False])
def test_the_same_import_twice_changes_nothing_the_second_time(dated):
    async def go():
        world = await _world()
        row = {"keyword": "Sleep  timer ", "store": "us", "popularity": 40, "difficulty": 30, "rank": 7}
        if dated:
            row["recorded_at"] = LAST_MONTH
        assert _counts(await world.load(row)) == (1, 0, 0, 0)
        assert _counts(await world.load(row | {"keyword": "sleep timer"})) == (0, 0, 1, 0)
        assert await world.count_ranks() == 1
        assert _counts(await world.load(row | {"rank": 5})) == (0, 1, 0, 0)
        assert await world.count_ranks() == 1
        listed = (await world.listed())["Sleep timer"]
        assert (listed.latest_rank, listed.keyword.locale) == (5, "en-US")

    run_async(go())


def test_simultaneous_imports_store_everything_once():
    async def go():
        world, other = await _world(), await _world()
        rows = [{"keyword": f"parallel {i}", "store": "us", "rank": 7, "popularity": 40} for i in range(3)]
        outs = await asyncio.gather(world.load(*rows), world.load(*rows), other.load(*rows))
        assert sorted(_counts(out) for out in outs) == [(0, 0, 3, 0), (3, 0, 0, 0), (3, 0, 0, 0)]
        assert (await world.count_ranks(), await other.count_ranks()) == (3, 3)

    run_async(go())


@pytest.mark.parametrize("recorded_at", [LAST_MONTH, None])
def test_an_import_after_a_live_check_leaves_the_live_rank_current(recorded_at):
    async def go():
        world = await _world()
        await world.load({"keyword": "yoga", "store": "us"})
        await world.live_check("yoga", 12)
        await world.load({"keyword": "yoga", "store": "us", "rank": 90, "recorded_at": recorded_at})
        listed = (await world.listed())["yoga"]
        assert (listed.latest_rank, listed.rank_change) == (12, 78)
        async with async_session_factory() as session:
            app = await rest._get_verified_app(world.app_id, world.owner["user_id"], session)
            assert await ListingOptimizerService(session, app, translator=None)._latest_ranks() == {
                ("yoga", "US"): 12,
            }
            [paid] = await paid_organic_join(session=session, app_id=world.app_id, user_id=world.owner["user_id"])
            assert paid["organic_rank"] == 12

    run_async(go())


def test_rank_change_compares_one_country():
    async def go():
        world = await _world()
        week_ago, day_ago = NOW - timedelta(days=7), NOW - timedelta(days=1)
        await world.load(
            {"keyword": "schlaf", "store": "de", "rank": 20, "recorded_at": week_ago},
            {"keyword": "schlaf", "store": "at", "rank": 3, "recorded_at": day_ago},
            {"keyword": "schlaf", "store": "de", "rank": 15, "recorded_at": NOW},
        )
        assert list(await world.listed()) == ["schlaf"]
        listed = (await world.listed())["schlaf"]
        assert (listed.keyword.locale, listed.latest_rank, listed.rank_change) == ("de-DE", 15, 5)

    run_async(go())


def test_astros_not_ranked_is_stored_as_no_rank():
    async def go():
        world = await _world()
        await world.load({"keyword": "calm", "store": "us", "rank": NOT_RANKED})
        assert (await world.count_ranks(), (await world.listed())["calm"].latest_rank) == (1, None)

    run_async(go())


def test_uk_is_the_united_kingdom_and_bad_rows_are_skipped_with_a_reason():
    async def go():
        world = await _world()
        out = await world.load(
            {"keyword": "breathe", "store": "uk"},
            {"keyword": "дихання", "store": "ua"},
            {"keyword": " ", "store": "us"},
            {"keyword": "a" * 256, "store": "us"},
            {"keyword": "x", "store": "zz"},
            {"keyword": "x", "store": "us", "popularity": 101},
            {"keyword": "x", "store": "us", "rank": 0},
            {"keyword": "x", "store": "us", "recorded_at": NOW + timedelta(days=3)},
            {"keyword": "Breathe", "store": "gb", "rank": 4},
            {"keyword": "x", "store": "us", "recorded_at": "0001-01-01T00:00:00+05:00"},
            {"keyword": "x\x00", "store": "us"},
        )
        assert _counts(out) == (2, 0, 0, 9)
        assert [(s.row, s.reason) for s in out.skipped] == [
            (3, "empty keyword"), (4, "longer than 255 characters"), (5, "unknown store 'zz'"),
            (6, "popularity must be between 0 and 100"), (7, "rank must be 1 or more"),
            (8, "recorded_at is in the future"), (9, "repeated in this import"),
            (10, "recorded_at is out of range"), (11, "unreadable characters"),
        ]
        listed = await world.listed()
        assert {k: v.keyword.locale for k, v in listed.items()} == {"breathe": "en-GB", "дихання": "uk"}

    run_async(go())


def test_imported_popularity_counts_as_apples_while_it_is_fresh():
    def picked(value: int, age: int):
        rows = [
            KeywordIntel("t", "US", "audience", volume_score=33),
            KeywordIntel("t", "US", "import", volume_score=value, fetched_at=NOW - timedelta(days=age)),
        ]
        return pick_popularity(rows, NOW)

    assert picked(48, 29) == (48, "import")
    assert picked(48, 30) == (33, "audience")
    assert picked(5, 0) == (33, "audience")
    apple = KeywordIntel("t", "US", "asa_recommendations", volume_score=60)
    assert pick_popularity([apple, KeywordIntel("t", "US", "import", volume_score=48, fetched_at=NOW)], NOW) == (60, "asa")


def test_the_list_shows_the_import_above_the_floor_and_the_audience_below_it():
    async def go():
        world = await _world()
        await world.load(
            {"keyword": "focus", "store": "us", "popularity": 48},
            {"keyword": "focus timer", "store": "us", "popularity": 5},
        )
        # An older measurement does not replace a newer one.
        await world.load({"keyword": "focus", "store": "us", "popularity": 9, "recorded_at": LAST_MONTH})
        async with async_session_factory() as session:
            await upsert_intel(session, world.app_id, [
                KeywordIntel(t, "US", "free_hints", volume_score=48, popularity_source="import", extra={"audience": 31})
                for t in ("focus", "focus timer")
            ])
            await session.commit()
        listed = await world.listed()
        shown = {k: (v.keyword.popularity, v.keyword.popularity_source) for k, v in listed.items()}
        assert shown == {"focus": (48, "import"), "focus timer": (31, "audience")}

    run_async(go())


def test_a_newer_difficulty_does_not_hide_an_older_popularity():
    async def go():
        world = await _world()
        difficulty = {"keyword": "calm", "store": "us", "difficulty": 50}
        popularity = {"keyword": "calm", "store": "us", "popularity": 40, "recorded_at": NOW - timedelta(days=5)}
        await world.load(difficulty)
        await world.load(popularity)
        await world.load(popularity | {"keyword": "yoga"}, difficulty | {"keyword": "yoga"})
        listed = await world.listed()
        assert [listed[k].keyword.popularity for k in ("calm", "yoga")] == [40, 40]
        assert listed["calm"].keyword.popularity_updated_at.date() == (NOW - timedelta(days=5)).date()

    run_async(go())


def test_another_users_app_is_refused_through_rest_and_mcp(monkeypatch):
    async def go():
        world, other = await _world(), await _world()
        with pytest.raises(HTTPException) as refused:
            await world.load({"keyword": "calm", "store": "us"}, user=other.owner)
        assert refused.value.status_code == 403

        monkeypatch.setattr(
            mcp_context, "get_access_token", lambda: _fake_access_token(other.owner["user_id"]),
        )
        rows = [{"keyword": "calm", "store": "us", "rank": 3}]
        async with Client(mcp) as client:
            with pytest.raises(Exception, match="Not authorized"):
                await client.call_tool("keywords_import", {"app_id": world.app_id, "rows": rows})
            out = await client.call_tool("keywords_import", {"app_id": other.app_id, "rows": rows})
        assert out.structured_content["added"] == 1
        assert (list(await world.listed()), list(await other.listed())) == ([], ["calm"])

    run_async(go())
