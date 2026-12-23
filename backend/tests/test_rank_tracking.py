"""Spec 034: ranks in each keyword's own country, rivals from the same search, visibility score."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import func, select

import app.mcp.context as mcp_context
from app.api.v1 import keywords as rest
from app.db.session import async_session_factory
from app.mcp.server import mcp
from app.models.competitor import CompetitorApp
from app.models.keyword import CompetitorRanking, KeywordRanking, KeywordTracking
from app.models.keyword_intel import KeywordIntelCache
from app.services.keyword_intel.base import KeywordIntel, pick_popularity
from app.services.keywords import tracker as tracker_module
from app.services.keywords.visibility_score import visibility_score
from fastmcp import Client
from fastmcp.exceptions import ToolError
from tests._async_harness import run_async
from tests.test_keyword_hardening import (  # noqa: F401
    _fake_access_token,
    _refused,
    _serp,
    itunes,
)
from tests.test_keyword_import import _World, _world

OURS, RIVAL = "1111111111", "2222222222"
NOW = datetime.now(timezone.utc)


def _asked(requests: list[httpx.Request]) -> Counter:
    return Counter((r.url.params["term"], r.url.params["country"].upper()) for r in requests)


async def _refresh(world: _World, territories: list[str] | None = None) -> dict[str, int]:
    async with async_session_factory() as session:
        out = await rest.refresh_keyword_rankings(world.app_id, territories, world.owner, session)
        await session.commit()
        return out


async def _add_rivals(world: _World, *track_ids: str) -> None:
    async with async_session_factory() as session:
        session.add_all(
            CompetitorApp(app_id=world.app_id, asc_app_id=t, name=f"Rival {t}") for t in track_ids
        )
        await session.commit()


async def _rows(model, world: _World) -> int:
    async with async_session_factory() as session:
        return await session.scalar(
            select(func.count(model.id)).join(KeywordTracking).where(KeywordTracking.app_id == world.app_id)
        )


async def _list(world: _World, country: str | None = None) -> dict[tuple[str, str], object]:
    async with async_session_factory() as session:
        rows = await rest.list_tracked_keywords(world.app_id, country, world.owner, session)
    return {(r.keyword.text, r.territory_code): r for r in rows}


async def _visibility(world: _World) -> dict[str, object]:
    async with async_session_factory() as session:
        rows = await rest.keyword_visibility(world.app_id, world.owner, session)
    return {r.territory_code: r for r in rows}


def test_each_keyword_is_searched_once_in_its_own_country(itunes):  # noqa: F811
    requests = itunes(lambda _: _serp("9", RIVAL, OURS))

    async def go():
        world = await _world()
        await _add_rivals(world, "9", "8")
        await world.load({"keyword": "schlaf", "store": "de"}, {"keyword": "sleep", "store": "us"})
        assert await _refresh(world) == {"recorded": 2, "failed": 0, "remaining": 0}
        assert _asked(requests) == {("schlaf", "DE"): 1, ("sleep", "US"): 1}

        listed = await _list(world)
        line = listed["schlaf", "DE"]
        assert (line.latest_rank, line.best_rival.name, line.best_rival.rank) == (3, "Rival 9", 1)
        assert line.keyword.popularity_source == "audience" and line.keyword.popularity is not None
        # Three rivals, two of them ranked, for two keywords.
        assert await _rows(CompetitorRanking, world) == 6
        async with async_session_factory() as session:
            serp = (await session.execute(select(KeywordIntelCache).where(
                KeywordIntelCache.app_id == world.app_id, KeywordIntelCache.source == "serp",
            ))).scalars().all()
        assert {(r.keyword, r.locale) for r in serp} == {("schlaf", "DE"), ("sleep", "US")}
        assert all(r.difficulty_score is not None for r in serp)

    run_async(go())


def test_one_text_in_two_languages_of_a_store_costs_one_search(itunes):  # noqa: F811
    requests = itunes(lambda _: _serp(OURS))

    async def go():
        world = await _world()
        await world.load({"keyword": "calm", "store": "us"}, {"keyword": "calm", "store": "de"})
        assert (await _refresh(world, ["US"]))["recorded"] == 2
        assert _asked(requests) == {("calm", "US"): 1}

    run_async(go())


def test_two_runs_cover_more_keywords_than_one_run_may_check(itunes, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tracker_module, "MAX_RANKING_CHECKS", 5)
    requests = itunes(lambda _: _serp(OURS))

    async def go():
        world = await _world()
        await world.load(*({"keyword": f"term {i}", "store": "us"} for i in range(8)))
        assert await _refresh(world) == {"recorded": 5, "failed": 0, "remaining": 3}
        # Its other two searches repeat fresh ones, so nothing is left.
        assert await _refresh(world) == {"recorded": 5, "failed": 0, "remaining": 0}
        assert {term for term, _ in _asked(requests)} == {f"term {i}" for i in range(8)}

    run_async(go())


def test_a_failed_search_writes_nothing_and_five_in_a_row_stop_the_run(itunes):  # noqa: F811
    down = {"now": False}
    requests = itunes(
        lambda r: _refused(r) if down["now"] or r.url.params["term"] == "bad" else _serp(OURS)
    )

    async def go():
        world = await _world()
        await world.load({"keyword": "bad", "store": "us"}, {"keyword": "good", "store": "us"})
        assert await _refresh(world) == {"recorded": 1, "failed": 1, "remaining": 0}
        async with async_session_factory() as session:
            assert (await session.execute(select(KeywordIntelCache.keyword).where(
                KeywordIntelCache.app_id == world.app_id,
            ))).scalars().all() == ["good"]
        assert await _rows(KeywordRanking, world) == 1

        await world.load(*({"keyword": f"term {i}", "store": "us"} for i in range(30)))
        down["now"] = True
        requests.clear()
        with pytest.raises(rest.HTTPException):
            await _refresh(world)
        assert len(requests) < 10

    run_async(go())


def test_terms_that_always_fail_do_not_stop_every_run(itunes):  # noqa: F811
    itunes(lambda r: _refused(r) if r.url.params["term"].startswith("refused") else _serp(OURS))

    async def go():
        world = await _world()
        await world.load(*({"keyword": f"refused {i}", "store": "us"} for i in range(5)))
        await world.load({"keyword": "good", "store": "us"})
        with pytest.raises(rest.HTTPException):
            await _refresh(world)
        assert (await _refresh(world))["recorded"] == 1

    run_async(go())


def test_a_keyword_removed_during_the_refresh_gets_no_rows(itunes, monkeypatch):  # noqa: F811
    itunes(lambda _: _serp(OURS, RIVAL))
    ask = tracker_module.KeywordRankingTracker._ask

    async def go():
        world = await _world()
        await world.load({"keyword": "calm", "store": "us"}, {"keyword": "yoga", "store": "us"})
        gone = (await _list(world))["calm", "US"].id

        async def remove_meanwhile(self, searches):
            answers = await ask(self, searches)
            async with async_session_factory() as session:
                await rest.remove_tracked_keyword(world.app_id, gone, world.owner, session)
                await session.commit()
            return answers

        monkeypatch.setattr(tracker_module.KeywordRankingTracker, "_ask", remove_meanwhile)
        assert (await _refresh(world))["recorded"] == 1
        async with async_session_factory() as session:
            for model in (KeywordRanking, CompetitorRanking):
                assert await session.scalar(select(func.count(model.id)).where(model.tracking_id == gone)) == 0

    run_async(go())


def test_removing_a_rival_or_a_keyword_removes_the_rival_ranks(itunes):  # noqa: F811
    itunes(lambda _: _serp(RIVAL))

    async def go():
        world = await _world()
        await world.load({"keyword": "calm", "store": "us"}, {"keyword": "yoga", "store": "us"})
        await _refresh(world)
        assert await _rows(CompetitorRanking, world) == 2
        async with async_session_factory() as session:
            [line] = [r for r in (await _list(world)).values() if r.keyword.text == "calm"]
            await rest.remove_tracked_keyword(world.app_id, line.id, world.owner, session)
            await session.commit()
            assert await session.scalar(select(func.count(CompetitorRanking.id)).where(
                CompetitorRanking.tracking_id == line.id)) == 0
            rival = await session.scalar(select(CompetitorApp.id).where(CompetitorApp.app_id == world.app_id))
            await rest.remove_competitor(world.app_id, rival, world.owner, session)
            await session.commit()
        assert await _rows(CompetitorRanking, world) == 0

    run_async(go())


def test_a_line_shows_the_values_of_one_country():
    async def go():
        world = await _world()
        week_ago, day_ago = NOW - timedelta(days=7), NOW - timedelta(days=1)
        await world.load(
            {"keyword": "schlaf", "store": "de", "rank": 20, "popularity": 40, "recorded_at": week_ago},
            {"keyword": "schlaf", "store": "at", "rank": 3, "popularity": 60, "recorded_at": day_ago},
            {"keyword": "ruhe", "store": "at", "popularity": 30},
        )
        listed = await _list(world)
        assert {
            key: (r.latest_rank, r.keyword.popularity) for key, r in listed.items()
        } == {("schlaf", "DE"): (20, 40), ("ruhe", "AT"): (None, 30)}
        assert {
            key: (r.latest_rank, r.keyword.popularity) for key, r in (await _list(world, "AT")).items()
        } == {("schlaf", "AT"): (3, 60), ("ruhe", "AT"): (None, 30)}
        assert list(await _list(world, "US")) == []

    run_async(go())


def test_entered_and_left_the_top_200():
    async def go():
        world = await _world()
        old, new = NOW - timedelta(days=7), NOW
        history = {"in": (1000, 50), "out": (50, 1000), "up": (50, 20), "same": (1000, 1000), "first": (None, 9)}
        for keyword, (before, after) in history.items():
            for rank, day in ((before, old), (after, new)):
                if rank:
                    await world.load({"keyword": keyword, "store": "us", "rank": rank, "recorded_at": day})
        listed = {r.keyword.text: (r.rank_change, r.movement) for r in (await _list(world)).values()}
        assert listed == {
            "in": (None, "entered"), "out": (None, "left"), "up": (30, None), "same": (None, None),
            "first": (None, None),
        }

    run_async(go())


def test_visibility_score_weighs_ranks_by_popularity():
    assert visibility_score([(50, 1)]) == 100
    assert visibility_score([(50, None)]) == 0
    assert visibility_score([(80, 1), (20, None)]) == 80
    assert visibility_score([(50, 10)]) == 57
    assert visibility_score([(50, 200), (50, 250)]) == 0
    assert visibility_score([(None, 1), (0, 1)]) is None
    assert visibility_score([]) is None


def test_visibility_per_country():
    async def go():
        world = await _world()
        await world.load(
            {"keyword": "schlaf", "store": "de", "rank": 1, "popularity": 80},
            {"keyword": "ruhe", "store": "de", "rank": 1000, "popularity": 20},
            {"keyword": "yoga", "store": "de", "popularity": 90},
            {"keyword": "calm", "store": "us"},
        )
        scores = await _visibility(world)
        assert {
            code: (v.score, v.keywords, v.checked, v.ranked) for code, v in scores.items()
        } == {"DE": (80, 3, 2, 1), "US": (None, 1, 0, 0)}

    run_async(go())


def test_the_rival_comparison_reads_stored_ranks(itunes):  # noqa: F811
    requests = itunes(lambda _: _serp(OURS, RIVAL))

    async def go():
        world = await _world()
        # An app registered as its own competitor is no rival.
        await _add_rivals(world, OURS)
        await world.load({"keyword": "schlaf", "store": "de"})
        await _refresh(world)
        assert (await _list(world))["schlaf", "DE"].best_rival.rank == 2
        await world.load({"keyword": "neu", "store": "de", "rank": 9})
        requests.clear()
        async with async_session_factory() as session:
            rival = await session.scalar(select(CompetitorApp.id).where(CompetitorApp.app_id == world.app_id))
            rows = await rest.check_competitor_keywords(world.app_id, rival, world.owner, session)
        assert requests == []
        assert {
            r.keyword_text: (
                r.territory_code, r.our_rank, r.competitor_rank, r.our_checked_at is not None, r.checked_at is not None,
            ) for r in rows
        } == {"schlaf": ("DE", 1, 2, True, True), "neu": ("DE", 9, None, True, False)}

    run_async(go())


def test_the_newest_estimate_wins_and_apples_value_beats_both():
    def row(source: str, value: int, age: int) -> KeywordIntel:
        return KeywordIntel("t", "US", source, volume_score=value, fetched_at=NOW - timedelta(days=age))

    assert pick_popularity([row("audience", 30, 2), row("serp", 40, 1)], NOW) == (40, "audience")
    assert pick_popularity([row("audience", 30, 1), row("serp", 40, 2)], NOW) == (30, "audience")
    assert pick_popularity([row("serp", 40, 0), row("import", 50, 3)], NOW) == (50, "import")


def test_agents_page_through_the_list(monkeypatch):
    async def go():
        world = await _world()
        await world.load(*({"keyword": f"term {i}", "store": "us", "rank": i + 1} for i in range(5)))
        monkeypatch.setattr(
            mcp_context, "get_access_token", lambda: _fake_access_token(world.owner["user_id"]),
        )
        async with Client(mcp) as client:
            async def page(**arguments):
                out = await client.call_tool("keywords_list_for_app", {"app_id": world.app_id, **arguments})
                return [r["keyword"]["text"] for r in out.structured_content["result"]]

            assert len(await page()) == 5
            pages = [await page(limit=2, offset=offset) for offset in (0, 2, 4)]
            assert [len(p) for p in pages] == [2, 2, 1]
            assert {text for p in pages for text in p} == {f"term {i}" for i in range(5)}
            assert await page(country="DE") == []
            with pytest.raises(ToolError, match="Unknown storefront"):
                await page(country="Germany")
            [score] = (await client.call_tool(
                "keywords_visibility", {"app_id": world.app_id})).structured_content["result"]
            assert (score["territory_code"], score["ranked"]) == ("US", 5)
            gaps = (await client.call_tool("listing_gaps", {"app_id": world.app_id, "limit": 2})).structured_content
            assert (len(gaps["keywords"]), gaps["total_keywords"]) == (2, 5)

    run_async(go())
