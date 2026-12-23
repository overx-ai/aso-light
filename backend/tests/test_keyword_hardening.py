"""Tests for the keyword-analysis hardening fix set.

Covers:
* I4 — ``_normalize_popularity`` boundary bug (5 must not inflate to 100).
* I1 — per-user rate-limit dependency returns 429 after the configured budget.
* I2 — competitor-keyword check caps the iTunes fan-out and bounds concurrency.
* I3 — ranking refresh caps (keyword x territory) work and bounds concurrency.
* M5 — ``add_competitor`` rejects a non-numeric ``asc_app_id``.
* Bug 068 — a failed iTunes request is reported, never read as "no results".
* Bug 090 — the same for search hints: never read as popularity 0.

Backend convention: keep the pytest entrypoint sync and drive coroutines via
``asyncio.run`` (see ``tests/conftest.py``).
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from functools import partial
from types import SimpleNamespace

import app.mcp.context as mcp_context
import httpx
import pytest
from fastapi import HTTPException
from fastmcp import Client
from fastmcp.exceptions import ToolError
from sqlalchemy import select

import app.api.v1.keywords as rest_keywords_module
import app.services.keywords.itunes_search as itunes_module
import app.services.keywords.suggestions as suggestions_module
from app.api.v1.clash import app_clash
from app.api.v1.keywords import (
    COMPETITOR_KEYWORD_CAP,
    add_competitor as rest_add_competitor,
    check_competitor_keywords as rest_check_competitor_keywords,
    get_suggestions as rest_get_suggestions,
    refresh_keyword_rankings,
    search_keywords,
)
from app.api.v1.visibility import poll_now
from app.core.ratelimit import rate_limit, reset_rate_limit_state
from app.core.security import encrypt_value, hash_password
from app.db.base import Base
from app.db.session import async_session_factory, engine
from app.mcp.server import mcp
from app.models.app import App
from app.models.competitor import CompetitorApp
from app.models.credential import ASCCredential
from app.models.keyword import Keyword, KeywordRanking, KeywordTracking
from app.models.keyword_intel import KeywordIntelCache
from app.models.personal_access_token import PersonalAccessToken
from app.models.territory import Territory
from app.models.user import User
from app.models.visibility import KeywordVisibilityWatch
from app.schemas.keyword import CompetitorCreate
from app.services.idea_digest import SEARCH_MAX_CONSECUTIVE_FAILURES, PacedSearch
from app.services.keyword_intel.asa_recommendations import _normalize_popularity
from app.services.keyword_intel.free import (
    FreeIntelProvider,
    FreeKeywordIntel,
    clear_hint_cache,
    pick_variant,
)
from app.services.keyword_intel.niche import HINTS_MAX_CONSECUTIVE_FAILURES, NicheFinder
from app.services.keyword_intel.service import run_providers
from app.services.keywords.tracker import (
    MAX_RANKING_CHECKS,
    KeywordRankingTracker,
)
from app.services.visibility.queries import latest_snapshot


# ---------------------------------------------------------------------------
# I4 — _normalize_popularity boundary bug
# ---------------------------------------------------------------------------


def test_normalize_popularity_boundary():
    # Dot scale (1-5) maps via x20, EXCEPT 5 which is the integer floor.
    assert _normalize_popularity(1) == 20
    assert _normalize_popularity(4) == 80
    # The ambiguous value: 5 must stay 5 (integer floor), NOT inflate to 100.
    assert _normalize_popularity(5) == 5
    # Integer scale (5-100) is used directly.
    assert _normalize_popularity(50) == 50
    assert _normalize_popularity(100) == 100
    # Out-of-range / missing.
    assert _normalize_popularity(0) is None
    assert _normalize_popularity(101) is None
    assert _normalize_popularity(None) is None


# ---------------------------------------------------------------------------
# I1 — per-user rate-limit dependency
# ---------------------------------------------------------------------------


def test_rate_limit_dependency_returns_429_after_budget():
    async def go() -> None:
        reset_rate_limit_state()
        dep = rate_limit("test.endpoint", per_min=3)
        user = {"user_id": "42"}
        other = {"user_id": "99"}

        # First 3 calls allowed for user 42.
        for _ in range(3):
            assert await dep(current_user=user) is user

        # 4th call for the same user is blocked with 429.
        with pytest.raises(HTTPException) as exc_info:
            await dep(current_user=user)
        assert exc_info.value.status_code == 429

        # A different user still has a fresh budget.
        assert await dep(current_user=other) is other

        # Resetting the bucket restores the original user's budget.
        reset_rate_limit_state()
        assert await dep(current_user=user) is user

    asyncio.run(go())


# ---------------------------------------------------------------------------
# Shared world seeding for competitor / ranking tests
# ---------------------------------------------------------------------------


async def _ensure_schema() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


async def _seed_app_with_keywords(n_keywords: int) -> dict[str, int]:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as session:
        owner = User(
            email=f"kw-hard-{suffix}@example.com",
            password_hash=hash_password("password-123"),
            name="KW Hardening Owner",
        )
        session.add(owner)
        await session.flush()

        pat = PersonalAccessToken(
            user_id=owner.id,
            name="kw-hard-pat",
            token_hash=f"kw-hard-hash-{suffix}",
        )
        session.add(pat)
        await session.flush()

        credential = ASCCredential(
            user_id=owner.id,
            name="KW Hardening ASC",
            issuer_id=f"kw-hard-issuer-{suffix}",
            key_id=f"kw-hard-key-{suffix}",
            private_key_encrypted=encrypt_value("fixture-private-key"),
        )
        session.add(credential)
        await session.flush()

        app = App(
            credential_id=credential.id,
            asc_app_id="1111111111",
            bundle_id="ai.overx.kw-hard",
            name="KW Hardening App",
            platform="ios",
        )
        session.add(app)
        await session.flush()

        competitor = CompetitorApp(
            app_id=app.id,
            asc_app_id="2222222222",
            name="Rival",
            bundle_id="ai.overx.rival",
        )
        session.add(competitor)
        await session.flush()

        territory = (
            await session.execute(select(Territory).where(Territory.code == "US"))
        ).scalar_one_or_none()
        if territory is None:
            territory = Territory(code="US", name="United States", currency_code="USD")
            session.add(territory)
            await session.flush()

        for i in range(n_keywords):
            keyword = Keyword(text=f"kw-{suffix}-{i}", locale="en-US")
            session.add(keyword)
            await session.flush()
            session.add(KeywordTracking(app_id=app.id, keyword_id=keyword.id))
        await session.commit()

        return {
            "owner_user_id": owner.id,
            "app_id": app.id,
            "competitor_id": competitor.id,
        }


def _fake_access_token(user_id: int) -> SimpleNamespace:
    return SimpleNamespace(claims={"user_id": str(user_id), "pat_id": "1"})


class _RecordingSearchService:
    """Stand-in for ITunesSearchService that records call volume and the peak
    in-flight concurrency, without touching the network."""

    def __init__(self) -> None:
        self.search_calls = 0
        self.batch_terms_seen = 0
        self.rank_calls = 0
        self.in_flight = 0
        self.peak_in_flight = 0

    async def _track(self) -> None:
        self.in_flight += 1
        self.peak_in_flight = max(self.peak_in_flight, self.in_flight)
        await asyncio.sleep(0)  # yield so concurrent tasks interleave
        self.in_flight -= 1

    async def search_apps(self, term, country="us", limit=200, *, client=None):
        self.search_calls += 1
        await self._track()
        return []

    async def search_apps_batch(self, terms, *, concurrency=5):
        # Mirror the real batch's bounded-concurrency semantics so the cap and
        # concurrency assertions are meaningful.
        self.batch_terms_seen = len(terms)
        semaphore = asyncio.Semaphore(concurrency)

        async def _one(_term, _country):
            async with semaphore:
                self.search_calls += 1
                await self._track()
                return []

        return await asyncio.gather(*(_one(t, c) for t, c in terms))

    async def get_app_rank(self, term, app_id, country="us", *, client=None):
        self.rank_calls += 1
        await self._track()
        return None


# ---------------------------------------------------------------------------
# I2 — competitor-keyword fan-out is capped + bounded
# ---------------------------------------------------------------------------


def test_competitor_keyword_check_caps_fanout(monkeypatch):
    async def go() -> None:
        await _ensure_schema()
        # Seed more keywords than the cap to prove truncation.
        seeded = await _seed_app_with_keywords(COMPETITOR_KEYWORD_CAP + 10)

        recorder = _RecordingSearchService()
        # The matrix helper builds the service via the name bound in the REST
        # module, so patch it there.
        monkeypatch.setattr(
            rest_keywords_module, "ITunesSearchService", lambda: recorder,
        )

        async with async_session_factory() as session:
            results = await rest_check_competitor_keywords(
                seeded["app_id"],
                seeded["competitor_id"],
                {"user_id": seeded["owner_user_id"]},
                session,
            )

        # Cap honoured: at most COMPETITOR_KEYWORD_CAP keywords processed.
        assert len(results) == COMPETITOR_KEYWORD_CAP
        assert recorder.batch_terms_seen == COMPETITOR_KEYWORD_CAP
        assert recorder.search_calls == COMPETITOR_KEYWORD_CAP
        # Concurrency bounded (never more than the batch's default of 5).
        assert 1 <= recorder.peak_in_flight <= 5

    asyncio.run(go())


# ---------------------------------------------------------------------------
# I3 — ranking refresh caps work + bounded concurrency
# ---------------------------------------------------------------------------


def test_refresh_rankings_caps_checks(monkeypatch):
    async def go() -> None:
        await _ensure_schema()
        # One territory (US) per keyword, so seed > MAX_RANKING_CHECKS keywords.
        seeded = await _seed_app_with_keywords(MAX_RANKING_CHECKS + 5)

        async with async_session_factory() as session:
            tracker = KeywordRankingTracker(session)
            recorder = _RecordingSearchService()
            tracker.search_service = recorder

            result = await tracker.refresh_rankings(seeded["app_id"])

        # Hard cap on external rank checks.
        assert (result.recorded, result.failed) == (MAX_RANKING_CHECKS, 0)
        assert recorder.rank_calls == MAX_RANKING_CHECKS
        # Concurrency bounded (refresh uses a Semaphore of 5).
        assert 1 <= recorder.peak_in_flight <= 5

    asyncio.run(go())


# ---------------------------------------------------------------------------
# M5 — add_competitor rejects non-numeric asc_app_id
# ---------------------------------------------------------------------------


def test_rest_add_competitor_rejects_non_numeric_id():
    async def go() -> None:
        await _ensure_schema()
        seeded = await _seed_app_with_keywords(0)

        body = CompetitorCreate(asc_app_id="com.evil.bundle", name="Bad")
        async with async_session_factory() as session:
            with pytest.raises(HTTPException) as exc_info:
                await rest_add_competitor(
                    seeded["app_id"],
                    body,
                    {"user_id": seeded["owner_user_id"]},
                    session,
                )
        assert exc_info.value.status_code == 400

    asyncio.run(go())


def test_mcp_add_competitor_rejects_non_numeric_id(monkeypatch):
    from app.mcp.tools.keywords import add_competitor as mcp_add_competitor

    async def go() -> None:
        await _ensure_schema()
        seeded = await _seed_app_with_keywords(0)

        monkeypatch.setattr(
            mcp_context,
            "get_access_token",
            lambda: _fake_access_token(seeded["owner_user_id"]),
        )

        with pytest.raises(ToolError, match="numeric iTunes track ID"):
            await mcp_add_competitor(
                app_id=seeded["app_id"],
                asc_app_id="not-a-number",
                name="Bad",
            )

    asyncio.run(go())


# ---------------------------------------------------------------------------
# Bug 068 — a failed iTunes request is reported, never read as "no results"
# ---------------------------------------------------------------------------

PRIVATE_BODY = "block page 10.0.0.5"


def _refused(_request: httpx.Request) -> httpx.Response:
    return httpx.Response(403, text=PRIVATE_BODY)


def _not_json(_request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, text=PRIVATE_BODY)


def _no_results_list(_request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"errorMessage": PRIVATE_BODY})


def _broken_entries(_request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"results": [PRIVATE_BODY]})


def _empty_with_error(_request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"results": [], "errorMessage": PRIVATE_BODY})


def _timeout(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout(PRIVATE_BODY, request=request)


def _serp(*track_ids: str) -> httpx.Response:
    return httpx.Response(200, json={"results": [
        {"trackId": int(t), "trackName": f"App {t}", "userRatingCount": 1000} for t in track_ids
    ]})


ITunesHandler = Callable[[httpx.Request], httpx.Response]


@pytest.fixture
def itunes(monkeypatch):
    """Route every iTunes request to a handler; returns the list of requests made."""
    async def no_throttle() -> None:
        return None

    monkeypatch.setattr(itunes_module, "itunes_throttle", no_throttle)
    monkeypatch.setattr(suggestions_module, "itunes_throttle", no_throttle)
    clear_hint_cache()

    def install(handler: ITunesHandler) -> list[httpx.Request]:
        requests: list[httpx.Request] = []

        def record(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            return handler(request)

        monkeypatch.setattr(
            httpx, "AsyncClient", partial(httpx.AsyncClient, transport=httpx.MockTransport(record)),
        )
        return requests

    return install


def _failing_for(suffix: str, failure: ITunesHandler, *track_ids: str) -> ITunesHandler:
    """``failure`` for terms ending in ``suffix``; the given results for every other term."""
    return lambda request: (
        failure(request) if request.url.params["term"].endswith(suffix) else _serp(*track_ids)
    )


async def _stored_ranks(app_id: int) -> dict[str, int | None]:
    async with async_session_factory() as session:
        rows = await session.execute(
            select(Keyword.text, KeywordRanking.rank)
            .join(KeywordTracking, KeywordTracking.keyword_id == Keyword.id)
            .join(KeywordRanking, KeywordRanking.tracking_id == KeywordTracking.id)
            .where(KeywordTracking.app_id == app_id)
        )
        return {text[-2:]: rank for text, rank in rows.all()}


async def _refresh(seeded: dict[str, int]) -> dict[str, int]:
    async with async_session_factory() as session:
        result = await refresh_keyword_rankings(
            seeded["app_id"], {"user_id": seeded["owner_user_id"]}, session,
        )
        await session.commit()
        return result


async def _call_tool(monkeypatch, user_id: int, name: str, args: dict[str, object]) -> str:
    """The error text an MCP client sees."""
    monkeypatch.setattr(mcp_context, "get_access_token", lambda: _fake_access_token(user_id))
    async with Client(mcp) as client:
        with pytest.raises(ToolError) as caught:
            await client.call_tool(name, args)
    return str(caught.value)


@pytest.mark.parametrize("failure", [
    _refused, _not_json, _no_results_list, _broken_entries, _empty_with_error, _timeout,
])
def test_refresh_skips_a_failed_search_and_keeps_an_empty_one(itunes, failure):
    itunes(_failing_for("-1", failure))

    async def go() -> None:
        await _ensure_schema()
        seeded = await _seed_app_with_keywords(2)
        assert await _refresh(seeded) == {"recorded": 1, "failed": 1}
        assert await _stored_ranks(seeded["app_id"]) == {"-0": None}

    asyncio.run(go())


def test_refresh_where_every_search_failed_is_an_error(itunes, monkeypatch):
    itunes(_refused)

    async def go() -> None:
        await _ensure_schema()
        seeded = await _seed_app_with_keywords(2)
        with pytest.raises(HTTPException) as caught:
            await _refresh(seeded)
        assert caught.value.status_code == 502
        text = await _call_tool(
            monkeypatch, seeded["owner_user_id"], "keywords_refresh_rankings", {"app_id": seeded["app_id"]},
        )
        assert text == itunes_module.ITUNES_UNAVAILABLE_DETAIL
        assert await _stored_ranks(seeded["app_id"]) == {}

    asyncio.run(go())


@pytest.mark.parametrize("failure", [_refused, _not_json])
def test_failed_keyword_search_is_an_error_with_fixed_text(itunes, monkeypatch, failure):
    itunes(failure)

    async def go() -> None:
        with pytest.raises(HTTPException) as caught:
            await search_keywords("sleep", "us", {"user_id": 1})
        assert caught.value.status_code == 502
        assert caught.value.detail == itunes_module.ITUNES_UNAVAILABLE_DETAIL
        text = await _call_tool(monkeypatch, 1, "keywords_search", {"term": "sleep"})
        assert text == itunes_module.ITUNES_UNAVAILABLE_DETAIL

    asyncio.run(go())


def test_competitor_cells_of_a_failed_search_are_marked_unknown(itunes):
    itunes(_failing_for("-1", _refused, "2222222222"))

    async def go() -> None:
        await _ensure_schema()
        seeded = await _seed_app_with_keywords(2)
        async with async_session_factory() as session:
            rows = await rest_check_competitor_keywords(
                seeded["app_id"], seeded["competitor_id"], {"user_id": seeded["owner_user_id"]}, session,
            )
        cells = {r.keyword_text[-2:]: (r.our_rank, r.competitor_rank, r.search_failed) for r in rows}
        assert cells == {"-0": (None, 1, False), "-1": (None, None, True)}

    asyncio.run(go())


class _Hints:
    """Every term is found by its full text only, so popularity is above zero."""

    async def get_suggestions(self, term: str, country: str = "us") -> list[str]:
        return [term]


def test_failed_search_has_null_difficulty_and_an_empty_one_keeps_zero(itunes):
    itunes(_failing_for("bad", _refused))
    out = asyncio.run(FreeKeywordIntel(suggestions=_Hints()).score_terms(["good", "bad"], "US"))
    assert {s.term: s.difficulty for s in out.scores} == {"good": 0, "bad": None}


def test_pack_leaves_out_a_term_whose_search_failed(itunes):
    itunes(_failing_for("bad", _refused, "1"))

    async def no_variants(_term: str, _locale: str) -> list[str]:
        return []

    out = asyncio.run(FreeKeywordIntel(suggestions=_Hints()).build_pack(
        terms=["good", "bad"], storefront="US", source_locale="en-US", locales=["en-US"],
        variants_for=no_variants, names_by_locale={}, subtitles_by_locale={},
    ))
    assert out.values_by_locale == {"en-US": "good"}
    assert out.warnings == ["en-US: App Store search failed for bad; left out"]


def test_failed_poll_writes_no_snapshot(itunes):
    itunes(_refused)

    async def go() -> None:
        await _ensure_schema()
        seeded = await _seed_app_with_keywords(0)
        async with async_session_factory() as session:
            watch = KeywordVisibilityWatch(app_id=seeded["app_id"], text="sleep", country="us")
            session.add(watch)
            await session.commit()
            with pytest.raises(HTTPException) as caught:
                await poll_now(seeded["app_id"], watch.id, {"user_id": seeded["owner_user_id"]}, session)
            assert caught.value.status_code == 502
            assert await latest_snapshot(session, watch.id) is None
            assert watch.last_polled_at is None

    asyncio.run(go())


def test_failed_lookup_is_not_shown_as_a_missing_app(itunes):
    itunes(_refused)

    async def go() -> None:
        await _ensure_schema()
        seeded = await _seed_app_with_keywords(0)
        async with async_session_factory() as session:
            with pytest.raises(HTTPException) as caught:
                await app_clash(seeded["app_id"], "us", {"user_id": seeded["owner_user_id"]}, session)
        assert caught.value.status_code == 502

    asyncio.run(go())


@pytest.mark.parametrize("failure", [_refused, _not_json])
def test_failed_icon_lookup_never_breaks_a_sync(itunes, failure):
    itunes(failure)
    app = SimpleNamespace(asc_app_id="1", icon_url="old")
    assert asyncio.run(itunes_module.ITunesSearchService().backfill_icons([app])) == 0
    assert app.icon_url == "old"


def test_refused_niche_scan_stops_searching_and_finds_nothing(itunes):
    requests = itunes(_refused)
    seeds = [f"seed{n}" for n in range(SEARCH_MAX_CONSECUTIVE_FAILURES + 2)]
    finder = NicheFinder(
        suggestions=_Hints(), search=PacedSearch(itunes_module.ITunesSearchService(), interval=0),
    )
    out = asyncio.run(finder.scan(seeds, "US"))
    assert out.niches == []
    assert out.skipped == len(seeds)
    assert len(requests) == SEARCH_MAX_CONSECUTIVE_FAILURES


# ---------------------------------------------------------------------------
# Bug 090 — a failed hints request is unknown popularity, never 0
# ---------------------------------------------------------------------------


def _hints_for(*failing: str, failure: ITunesHandler = _refused) -> ITunesHandler:
    """Hints name every asked prefix itself; probes of a ``failing`` term fail. Searches work."""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host != "search.itunes.apple.com":
            return _serp("1")
        probe = request.url.params["term"]
        if any(term.startswith(probe) for term in failing):
            return failure(request)
        return httpx.Response(200, json={"hints": [{"term": probe}]})

    return handler


def _body(content: bytes) -> ITunesHandler:
    return lambda _request: httpx.Response(200, content=content)


@pytest.mark.parametrize("failure", [
    _refused, _not_json, _timeout, _no_results_list, _body(b""), _body(b'{"hints": [null]}'),
    _body(b'<?xml version="1.0"?><html><body>Denied</body></html>'),
])
def test_a_failed_hint_is_unknown_popularity(itunes, failure):
    itunes(_hints_for("bad", failure=failure))
    good, bad = asyncio.run(FreeKeywordIntel().score_terms(["good", "bad"], "US")).scores
    assert (good.hints_popularity, bad.hints_popularity) == (25, None)
    assert bad.underserved is False


def test_a_failed_search_is_unknown_popularity_unless_apple_has_one(itunes):
    itunes(_failing_for("bad", _refused, "1"))
    cached = {"bad": [KeywordIntelCache(source="asa_recommendations", volume_score=40)]}
    intel = FreeKeywordIntel(suggestions=_Hints())
    [plain] = asyncio.run(intel.score_terms(["bad"], "US")).scores
    [apple] = asyncio.run(intel.score_terms(["bad"], "US", cached=cached)).scores
    assert (plain.popularity, plain.popularity_source, plain.audience) == (None, None, None)
    assert (apple.popularity, apple.popularity_source) == (40, "asa")


@pytest.mark.parametrize("body", [
    b'{"hints": []}', b'{"hints": null}', b"[]",
    b'<?xml version="1.0"?><plist version="1.0"><array/></plist>',
    b'<?xml version="1.0"?><plist version="1.0"><dict><key>hints</key><array/></dict></plist>',
])
def test_an_empty_hints_answer_is_popularity_zero(itunes, body):
    itunes(_body(body))
    assert asyncio.run(FreeKeywordIntel().popularity("sleep", "US")) == 0


def test_unreadable_entries_do_not_lose_the_readable_hints(itunes):
    itunes(_body(b'{"hints": [{"term": "sleep"}, null, {"term": 5}, "sleep app"]}'))
    service = suggestions_module.ITunesSuggestionsService()
    assert asyncio.run(service.get_suggestions("sleep")) == ["sleep", "sleep app"]


@pytest.mark.parametrize(("scored", "expected"), [
    ({"a": 0, "b": None}, ("b", None, False)),
    ({"a": None, "b": 5}, ("b", 5, False)),
])
def test_a_failed_variant_loses_only_to_a_positive_score(scored, expected):
    pick = pick_variant(scored)
    assert (pick.best, pick.score, pick.not_searched_here) == expected


def test_a_seed_without_a_score_is_not_expanded(itunes):
    requests = itunes(_hints_for("bad"))
    assert asyncio.run(FreeKeywordIntel().seed_expansion(["bad"], "US", exclude=set())) == {}
    assert [r.url.params["term"] for r in requests] == ["b"]


def test_failed_suggestions_are_an_error_with_fixed_text(itunes, monkeypatch):
    itunes(_refused)

    async def go() -> None:
        with pytest.raises(HTTPException) as caught:
            await rest_get_suggestions("sleep", "us", None, {"user_id": 1})
        assert caught.value.status_code == 502
        assert caught.value.detail == itunes_module.ITUNES_UNAVAILABLE_DETAIL
        text = await _call_tool(monkeypatch, 1, "keywords_suggestions", {"term": "sleep"})
        assert text == itunes_module.ITUNES_UNAVAILABLE_DETAIL

    asyncio.run(go())


def test_pack_leaves_out_a_term_whose_hints_failed(itunes):
    itunes(_hints_for("bad", "malo"))

    async def variants(term: str, _locale: str) -> list[str]:
        return {"good": ["hola", "malo"], "bad": ["malo"]}[term]

    out = asyncio.run(FreeKeywordIntel().build_pack(
        terms=["good", "bad"], storefront="US", source_locale="en-US", locales=["en-US", "es-MX"],
        variants_for=variants, names_by_locale={}, subtitles_by_locale={},
    ))
    assert out.values_by_locale == {"en-US": "good", "es-MX": "hola"}
    assert {(p.locale, p.source_term): (p.best, p.score is None, p.not_searched_here) for p in out.picks} == {
        ("en-US", "good"): ("good", False, False),
        ("en-US", "bad"): ("bad", True, False),
        ("es-MX", "good"): ("hola", False, False),
        ("es-MX", "bad"): ("malo", True, False),
    }
    assert out.warnings == [
        "en-US: popularity lookup failed for bad; left out",
        "es-MX: popularity lookup failed for bad; left out",
    ]


def test_provider_keeps_the_last_known_values_of_a_failed_lookup(itunes):
    async def go() -> None:
        await _ensure_schema()
        seeded = await _seed_app_with_keywords(2)

        async def refresh():
            clear_hint_cache()
            async with async_session_factory() as session:
                out = await run_providers(session, seeded["app_id"], provider=FreeIntelProvider.name)
                await session.commit()
                rows = (await session.execute(
                    select(Keyword.text, Keyword.popularity, KeywordIntelCache.volume_score,
                           KeywordIntelCache.difficulty_score, KeywordIntelCache.popularity_source)
                    .join(KeywordTracking, KeywordTracking.keyword_id == Keyword.id)
                    .outerjoin(KeywordIntelCache, KeywordIntelCache.keyword == Keyword.text)
                    .where(KeywordTracking.app_id == seeded["app_id"])
                    .order_by(Keyword.text)
                )).all()
                return out, {text: tuple(rest) for text, *rest in rows}

        itunes(_hints_for())
        out, known = await refresh()
        assert out.failed_lookups == 0
        failing = max(known)
        assert all(None not in values for values in known.values())

        itunes(lambda request: (
            _refused(request) if request.url.params["term"] == failing
            else _hints_for()(request)
        ))
        out, after = await refresh()
        assert (out.failed_lookups, out.skipped_sources) == (1, {})
        assert after == known

        itunes(_refused)
        out, after = await refresh()
        assert out.skipped_sources == {FreeIntelProvider.name: itunes_module.ITUNES_UNAVAILABLE_DETAIL}
        assert out.failed_lookups == 2
        assert after == known

    asyncio.run(go())


def test_provider_scores_a_shared_text_once_and_writes_no_empty_row(itunes):
    async def go() -> None:
        await _ensure_schema()
        seeded = await _seed_app_with_keywords(1)
        shared = f"yoga {uuid.uuid4().hex[:6]}"
        async with async_session_factory() as session:
            twins = [Keyword(text=shared, locale=locale) for locale in ("en-CA", "fr-CA")]
            session.add_all(twins)
            await session.flush()
            session.add_all(KeywordTracking(app_id=seeded["app_id"], keyword_id=k.id) for k in twins)
            await session.commit()

            requests = itunes(lambda request: (
                _refused(request) if request.url.params["term"].startswith("k") else _hints_for()(request)
            ))
            out = await run_providers(session, seeded["app_id"], provider=FreeIntelProvider.name)
            await session.commit()
            rows = (await session.execute(
                select(KeywordIntelCache).where(KeywordIntelCache.app_id == seeded["app_id"])
            )).scalars().all()
        assert [(r.keyword, r.locale) for r in rows] == [(shared, "CA")]
        assert (out.written_total, out.failed_lookups) == (1, 1)
        assert all(k.popularity == rows[0].volume_score for k in twins)
        searched = [r for r in requests if r.url.path == "/search" and r.url.params["term"] == shared]
        assert len(searched) == 1

    asyncio.run(go())


def test_refused_niche_scan_stops_asking_for_hints_and_counts_the_seed_as_skipped(itunes):
    requests = itunes(_refused)
    out = asyncio.run(NicheFinder().scan(["bad"], "US"))
    assert (out.niches, out.skipped) == ([], 1)
    assert len(requests) == HINTS_MAX_CONSECUTIVE_FAILURES


def test_one_failed_prefix_does_not_sink_a_niche_scan(itunes):
    failed: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params["term"] == "b" and not failed:
            failed.append("b")
            return _refused(request)
        return _hints_for()(request)

    itunes(handler)
    out = asyncio.run(NicheFinder().scan(["bad"], "US"))
    assert failed and out.skipped == 0
    assert "bad" in {n.term for n in out.niches}
