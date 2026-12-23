from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from sqlalchemy import select

from app.core.security import encrypt_value, hash_password
from app.data.stopwords import stopwords_for_locales
from app.db.base import Base
from app.db.session import async_session_factory, engine
from app.mcp.server import mcp
from app.models.app import App
from app.models.credential import ASCCredential
from app.models.keyword import Keyword, KeywordTracking
from app.models.keyword_intel import KeywordIntelCache
from app.models.user import User
from app.services.keyword_intel import free
from app.services.keyword_intel.base import KeywordIntel, pick_popularity, upsert_intel
from app.services.keyword_intel.free import (
    FreeIntelProvider,
    FreeKeywordIntel,
    audience_score,
    extract_listing_terms,
    organic_difficulty,
    pick_variant,
    prefix_depth_score,
)
from app.services.keyword_intel.packer import PackCandidate, pack_storefront
from app.services.keyword_intel.service import run_providers
from app.services.keywords.cross_localization import (
    get_indexed_locales_for_territory,
)
from app.services.metadata.validation import FIELD_CHAR_LIMITS
from tests._async_harness import run_async


class _FakeHints:
    """Hints keyed by exact prefix; anything else returns no hints."""

    def __init__(self, by_prefix: dict[str, list[str]]) -> None:
        self.by_prefix = by_prefix
        self.calls: list[tuple[str, str]] = []

    async def get_suggestions(self, term: str, country: str = "us", **_: object) -> list[str]:
        self.calls.append((term, country))
        return self.by_prefix.get(term, [])


@pytest.fixture(autouse=True)
def _clear_hint_cache():
    free.clear_hint_cache()
    yield
    free.clear_hint_cache()


def test_prefix_depth_score_is_monotonic():
    term_len = 8
    scores = [
        prefix_depth_score(p, term_len, position=pos, list_size=10)
        for p in range(1, term_len + 1)
        for pos in (0, 9)
    ]
    assert scores == sorted(scores, reverse=True)
    assert len(set(scores)) == len(scores)
    assert scores[0] == 100
    assert scores[-1] > 0


def test_popularity_stops_on_first_hit_and_misses_score_zero():
    hints = _FakeHints({"me": ["meditation", "meme"], "x": ["xbox"]})
    intel = FreeKeywordIntel(suggestions=hints, search=None)

    hit = run_async(intel.popularity("meditation", "US"))
    assert hit > 0
    assert [c[0] for c in hints.calls] == ["m", "me"]

    miss = run_async(intel.popularity("zzq", "US"))
    assert miss == 0


def test_popularity_counts_a_hint_that_extends_the_whole_term():
    hints = _FakeHints({"br": ["breathwork", "breathing app"]})
    intel = FreeKeywordIntel(suggestions=hints, search=None)
    assert run_async(intel.popularity("breathing", "US")) > 0
    assert run_async(intel.popularity("breath", "US")) == 0


def test_seed_expansion_keeps_completions_scored_below_their_seed():
    hints = _FakeHints({
        "s": ["sleep"],
        "sleep": ["sleep", "sleep sounds", "slip", "sleep timer for babies with white noise"],
    })
    intel = FreeKeywordIntel(suggestions=hints, search=None)
    seed_score = run_async(intel.popularity("sleep", "US"))
    found = run_async(intel.seed_expansion(["sleep"], "US", exclude=set()))
    assert list(found) == ["sleep sounds", "sleep timer for babies with white noise"]
    assert seed_score > found["sleep sounds"] > found["sleep timer for babies with white noise"]


def test_popularity_does_not_cache_a_walk_that_saw_no_hints():
    hints = _FakeHints({})
    intel = FreeKeywordIntel(suggestions=hints, search=None)
    run_async(intel.popularity("sleep", "US"))
    hints.by_prefix = {"s": ["sleep"]}
    assert run_async(intel.popularity("sleep", "US")) == 100


class _LowCompetitionSearch:
    async def search_apps(self, term, country="us", limit=200, *, client=None):
        return [{"name": "Other", "rating_count": 10}]


def test_build_pack_validates_variants_and_packs_each_locale():
    hints = _FakeHints({
        "sl": ["sleep timer"], "sleep timer": ["sleep timer", "sleep timer app"], "te": ["temporizador"],
    })
    intel = FreeKeywordIntel(suggestions=hints, search=_LowCompetitionSearch())

    async def variants_for(term: str, locale: str) -> list[str]:
        return ["zzqx", "temporizador"] if term == "sleep timer" else []

    out = run_async(intel.build_pack(
        terms=["sleep timer", "qqqq"],
        storefront="US",
        source_locale="en-US",
        locales=["en-US", "es-MX"],
        variants_for=variants_for,
        names_by_locale={},
        subtitles_by_locale={},
    ))
    picks = {(p.locale, p.source_term): p for p in out.picks}
    assert picks[("es-MX", "sleep timer")].best == "temporizador"
    assert picks[("es-MX", "sleep timer")].alternatives == ["zzqx"]
    assert picks[("en-US", "qqqq")].not_searched_here is True
    assert out.expansion["en-US"] == ["sleep timer app"]
    assert out.values_by_locale == {"en-US": "app,sleep,timer", "es-MX": "temporizador"}
    assert out.bulk_preview["field"] == "keywords"
    assert out.warnings == ["es-MX: no translation for qqqq; packed as-is"]


def test_difficulty_rises_with_rating_counts_and_title_matches():
    titles_none = ["Calm", "Headspace", "Balance"]
    titles_all = ["Sleep Timer", "Sleep Timer Pro", "Best Sleep Timer"]
    low = organic_difficulty([10, 20, 30], titles_none, "sleep timer")
    more_ratings = organic_difficulty([10_000, 50_000, 90_000], titles_none, "sleep timer")
    more_titles = organic_difficulty([10, 20, 30], titles_all, "sleep timer")
    assert low < more_ratings
    assert low < more_titles
    assert 0 <= low <= 100 and more_ratings <= 100


def test_packer_respects_limit_name_words_and_cross_locale_repeats():
    locales = get_indexed_locales_for_territory("US")[:3]
    words = [f"word{i:02d}" for i in range(40)] + ["sleep", "timer"]
    candidates = {
        loc: [PackCandidate(term=w, popularity=50 + i % 7, difficulty=10) for i, w in enumerate(words)]
        for loc in locales
    }
    fields = pack_storefront(
        candidates,
        names_by_locale={locales[0]: "Sleep Timer"},
        subtitles_by_locale={locales[0]: "Word00 relax"},
        spent_texts=["word01,word02"],
    )
    seen: list[str] = []
    for loc in locales:
        value = fields[loc]
        assert len(value) <= FIELD_CHAR_LIMITS["keywords"]
        assert " " not in value
        terms = value.split(",") if value else []
        assert not {"sleep", "timer", "word00", "word01", "word02"} & set(terms)
        seen.extend(terms)
    assert len(seen) == len(set(seen))
    assert seen


def _rows(**scores: int | None) -> list[KeywordIntel]:
    sources = {"asa": "asa_recommendations"}
    return [KeywordIntel("t", "US", sources.get(s, s), volume_score=v) for s, v in scores.items()]


@pytest.mark.parametrize(("rows", "picked"), [
    (_rows(audience=40), (40, "audience")),
    (_rows(audience=40, asa=5), (40, "audience")),
    (_rows(audience=40, asa=62), (62, "asa")),
    (_rows(audience=0, asa=None), (0, "audience")),
    (_rows(audience=None, asa=5), (None, None)),
])
def test_popularity_is_apple_above_its_floor_then_audience(rows, picked):
    assert pick_popularity(rows, datetime.now(timezone.utc)) == picked


def _found(*apps: tuple[str, int]) -> list[dict]:
    return [{"app_id": str(i), "name": name, "rating_count": count} for i, (name, count) in enumerate(apps)]


def test_audience_counts_the_ratings_of_apps_with_every_word_in_the_title():
    small = _found(("Sleep Timer", 100), ("Timer for Sleep", 100), ("Calm", 900_000))
    large = _found(("Sleep Timer", 100_000), ("Timer for Sleep", 100_000))
    assert 0 < audience_score(small, "sleep timer") < audience_score(large, "sleep timer") <= 100
    assert audience_score(small, "sleep timer free") == audience_score(small, "sleep timer")
    assert audience_score(small, "breathwork") == 0


def test_one_giant_app_cannot_carry_the_audience_of_a_phrase():
    others = [("Post Maker for Instagram", 2_000), ("Instagram Post Maker", 1_000)]
    giant = _found(("Instagram Post Maker by Giant", 20_000_000), *others)
    shared = _found(*(("Instagram Post Maker", 1_000_000) for _ in range(20)))
    assert audience_score(giant, "instagram post maker") < audience_score(shared, "instagram post maker") - 20


def test_audience_leaves_out_the_own_app():
    found = _found(("Sleep Timer", 500_000), ("Sleep Timer Pro", 300), ("My Sleep Timer", 200))
    assert audience_score(found, "sleep timer", "0") < audience_score(found, "sleep timer")
    assert audience_score(found, "sleep timer", "0") == audience_score(found[1:], "sleep timer")


def test_audience_finds_words_in_titles_without_spaces():
    found = _found(("寝たまんまヨガ瞑想アプリ", 5_000), ("冥想星球", 5_000))
    assert audience_score(found, "瞑想") > 0
    assert audience_score(_found(("Sleeping Timer", 5_000)), "sleep") == 0


class _CountingSearch:
    def __init__(self, results: list[dict]) -> None:
        self.results = results
        self.calls: list[str] = []

    async def search_apps(self, term, country="us", limit=200, *, client=None):
        self.calls.append(term)
        return self.results[:limit]


def test_scoring_makes_one_search_and_keeps_difficulty_on_the_top_ten():
    tail = _found(*[("Calm", 10)] * 10, *[("Sleep Timer", 900_000)] * 10)
    search = _CountingSearch(tail)
    intel = FreeKeywordIntel(suggestions=_FakeHints({"s": ["sleep timer"]}), search=search)
    [score] = run_async(intel.score_terms(["sleep timer"], "US")).scores
    assert search.calls == ["sleep timer"]
    assert score.difficulty == organic_difficulty([10] * 10, ["Calm"] * 10, "sleep timer")
    assert (score.popularity, score.popularity_source) == (score.audience, "audience")
    assert score.audience > 50 and score.underserved is False


def test_a_term_people_type_without_apps_for_it_is_underserved():
    intel = FreeKeywordIntel(
        suggestions=_FakeHints({"s": ["sleep timer"]}), search=_CountingSearch(_found(("Calm", 900_000))),
    )
    [score] = run_async(intel.score_terms(["sleep timer"], "US")).scores
    assert (score.hints_popularity, score.popularity, score.underserved) == (100, 0, True)


def test_variant_picker_picks_best_and_flags_all_miss():
    pick = pick_variant({"schlaf timer": 30, "einschlafhilfe": 70, "schlafuhr": 0})
    assert pick.best == "einschlafhilfe"
    assert pick.score == 70
    assert set(pick.alternatives) == {"schlaf timer", "schlafuhr"}
    assert pick.not_searched_here is False

    miss = pick_variant({"a": 0, "b": 0})
    assert miss.not_searched_here is True


def test_own_listing_extraction_drops_stopwords_and_brand():
    terms = extract_listing_terms(
        name="Zenly: Sleep Timer",
        subtitle="Relax and fall asleep",
        keywords="white noise,rain",
        description="The best sleep timer for the night.",
        stopwords=stopwords_for_locales(["en-US"]),
        brand="zenly",
    )
    assert {"sleep", "timer", "sleep timer", "white noise", "rain", "fall asleep"} <= terms
    assert "zenly" not in terms
    assert not any(t in terms for t in ("and", "the", "for"))
    assert not any("zenly" in t.split() for t in terms)


async def _seed_tracked_app(term: str) -> tuple[int, int]:
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as session:
        user = User(email=f"free-{suffix}@example.com", password_hash=hash_password("pw-123456"), name="F")
        session.add(user)
        await session.flush()
        cred = ASCCredential(
            user_id=user.id, name="c", issuer_id=f"i-{suffix}", key_id=f"k-{suffix}",
            private_key_encrypted=encrypt_value("fixture"),
        )
        session.add(cred)
        await session.flush()
        app = App(credential_id=cred.id, asc_app_id=f"9{suffix}", bundle_id="b", name="Zen Timer", platform="ios")
        keyword = Keyword(text=term, locale="en-US")
        session.add_all([app, keyword])
        await session.flush()
        session.add(KeywordTracking(app_id=app.id, keyword_id=keyword.id))
        await upsert_intel(session, app.id, [
            KeywordIntel(keyword=term, locale="US", source="asa_recommendations", volume_score=5),
        ])
        await session.commit()
        return app.id, keyword.id


def test_free_provider_writes_blended_row_and_keyword_popularity(monkeypatch):
    term = f"focus{uuid.uuid4().hex[:4]}"

    class _FakeSearch:
        async def search_apps(self, term, country="us", limit=200, *, client=None):
            return [{"name": f"{term} app", "rating_count": 1000}, {"name": "Other", "rating_count": 10}]

    monkeypatch.setattr(
        free, "_default_services",
        lambda: (_FakeHints({term[:2]: [term]}), _FakeSearch()),
    )
    monkeypatch.setattr(
        "app.services.keyword_intel.service.PROVIDER_FACTORIES", (FreeIntelProvider,),
    )

    async def go() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        app_id, keyword_id = await _seed_tracked_app(term)
        async with async_session_factory() as session:
            result = await run_providers(session, app_id)
            await session.commit()
        assert result.by_source == {FreeIntelProvider.name: 1}
        async with async_session_factory() as session:
            row = (await session.execute(select(KeywordIntelCache).where(
                KeywordIntelCache.app_id == app_id,
                KeywordIntelCache.source == FreeIntelProvider.name,
            ))).scalar_one()
            keyword = (await session.execute(select(Keyword).where(Keyword.id == keyword_id))).scalar_one()
        assert row.locale == "US"
        assert row.popularity_source == "audience"
        assert row.raw_score == 89
        assert row.volume_score and row.volume_score > 5
        assert row.difficulty_score is not None
        assert keyword.popularity == row.volume_score
        assert keyword.popularity_updated_at is not None

    run_async(go())


def test_competitor_keywords_alias_is_gone_and_free_tools_registered():
    async def names() -> set[str]:
        getter = getattr(mcp, "list_tools", None) or getattr(mcp, "_list_tools")
        return {t.name for t in await getter()}

    registered = run_async(names())
    assert "keywords_add_competitor_keywords" not in registered
    assert {"keyword_intel_score_free", "keyword_intel_pack_fields"} <= registered


def test_split_variants_drops_explanations():
    from app.services.metadata.translate import split_variants

    text = "coherencia cardiaca\nthe source term is french for heart coherence, so use this\n- respiración"
    assert split_variants(text) == ["coherencia cardiaca", "respiración"]


def test_seed_expansion_skips_app_titles():
    hints = _FakeHints({"w": ["wim hof"], "wim hof": ["wim hof method: breathwork", "wim hof breathing"]})
    intel = FreeKeywordIntel(suggestions=hints, search=None)
    assert list(run_async(intel.seed_expansion(["wim hof"], "US", exclude=set()))) == ["wim hof breathing"]


def test_difficulty_ignores_modifier_words():
    titles = ["Rain Rain Sleep Sounds", "Sleep Sounds - Relax & Sleep"]
    bare = organic_difficulty([5000, 5000], titles, "sleep sounds")
    assert organic_difficulty([5000, 5000], titles, "sleep sounds free") == bare
    assert organic_difficulty([5000, 5000], titles, "sleep sounds kids") < bare


def test_difficulty_matches_words_in_any_order_but_not_word_parts():
    none = organic_difficulty([5000], ["Calm"], "sleep timer")
    assert organic_difficulty([5000], ["Timer: Calm & Sleep"], "sleep timer") > none
    assert organic_difficulty([5000], ["Sleeping Timer"], "sleep timer") == none
