"""Spec 035: the audit score per country and its top fixes."""

from __future__ import annotations

import httpx
import pytest
from fastmcp import Client

import app.mcp.context as mcp_context
from app.api.v1.aso_check import run_aso_check
from app.db.session import async_session_factory
from app.mcp.server import mcp
from app.models.metadata import AppMetadataLocalization, AppMetadataState
from app.services.aso_check.score import Listing, Market, evaluate
from app.services.aso_check.service import _markets
from app.services.growth.recommendations import GrowthRecommendationService
from app.services.keyword_intel.tokenize import holds, terms
from app.services.keywords.tracked import CountryTerm
from tests._async_harness import run_async
from tests.test_keyword_hardening import _fake_access_token
from tests.test_keyword_import import _World, _world


def _term(text: str, popularity: int | None = 50, difficulty: int | None = 0, rank: int | None = None, checked=False):
    return CountryTerm(text, popularity, difficulty, rank, checked or rank is not None)


def _market(*tracked: CountryTerm, keywords: str = "", others=(), empty=()) -> Market:
    return Market(
        "US", "United States", main=Listing("en-US", "Calm", "Sleep better", keywords),
        others=list(others), empty_locales=list(empty), terms=list(tracked),
    )


def _fixes(market: Market) -> dict[str, list]:
    found: dict[str, list] = {}
    for fix in evaluate(market).fixes:
        found.setdefault(fix.code, []).append(fix)
    return found


def test_missing_parts_are_left_out_and_never_zero():
    alone = evaluate(_market())
    assert (alone.rankings, alone.competition) == (None, None) and alone.score == alone.listing > 0

    unranked = evaluate(_market(_term("calm", 50, 30)))
    assert (unranked.rankings, unranked.competition) == (None, 70)
    assert unranked.score == round((40 * unranked.listing + 20 * 70) / 60)

    full = evaluate(_market(_term("calm", 50, 30, rank=1)))
    assert full.rankings == 100
    assert full.score == round((40 * 100 + 40 * full.listing + 20 * 70) / 100)


def test_the_listing_part_grows_with_coverage_and_used_space():
    tracked = [_term("calm", 60), _term("yoga", 40)]
    scores = [evaluate(_market(*tracked, keywords=k)).listing for k in ("", "yoga", "yoga," + "x" * 90)]
    assert scores == sorted(scores) and scores[0] < scores[1] < scores[2]
    assert evaluate(_market(*tracked)).uncovered == 1


def test_a_term_without_popularity_is_counted_as_unchecked():
    result = evaluate(_market(_term("yoga", None, None), _term("calm")))
    assert (result.terms, result.unchecked) == (2, 1)
    assert "yoga" not in str(result.fixes)


def test_the_new_keyword_field_fits_and_covers_what_it_names():
    old = "calm, relax , the,relax,quiet mind"
    tracked = [_term(f"word{i} long{i}", 90 - i) for i in range(20)]
    [fix] = _fixes(_market(*tracked, keywords=old))["keyword-room"]
    assert len(fix.value) <= 100
    # "calm" is in the name, "the" is filler, "relax" was there twice.
    assert fix.value.startswith("relax,quiet mind,word0,long0")
    assert " ," not in fix.value and ", " not in fix.value
    assert all(holds(terms(fix.value), terms(text)) for text in fix.terms)
    assert fix.gain == sum(90 - int(text.split()[0][4:]) for text in fix.terms)


def test_a_filler_word_of_a_tracked_term_stays():
    [fix] = _fixes(_market(_term("the mind"), _term("yoga"), keywords="the,mind"))["keyword-room"]
    assert fix.value == "the,mind,yoga"


def test_the_new_field_keeps_the_spelling_and_every_covered_keyword():
    tracked = [_term("瞑想app", 90), _term("Fußball", 80), _term("l'eau", 70), _term("🧘", 60)]
    result = evaluate(_market(*tracked, keywords="瞑想,app"))
    assert [(f.code, f.value) for f in result.fixes] == [("keyword-room", "瞑想,app,Fußball,l'eau")]
    assert result.uncovered == 2


def test_extra_space_never_costs_a_larger_market():
    def markets(*locales: str) -> dict[str, Market]:
        return {m.country: m for m in _markets({code: Listing(code) for code in locales}, {}, {})}

    assert markets("ja")["JP"].empty_locales == []
    assert markets("en-US")["US"].empty_locales[0] == "es-MX"
    assert markets("bn-BD", "hi")["IN"].main.locale == "hi"


def test_extra_locale_takes_only_what_the_main_field_has_no_room_for():
    tracked = [_term("yoga", 80), _term("breathing", 60)]
    full = "k" * 95
    fixes = _fixes(_market(*tracked, keywords=full, empty=["es-MX", "fr-FR"]))
    assert [(f.value, f.terms) for f in fixes["keyword-room"]] == [(f"{full},yoga", ["yoga"])]
    assert [(f.locale, f.value) for f in fixes["extra-locale"]] == [("es-MX", "breathing")]
    assert "extra-locale" not in _fixes(_market(_term("yoga"), empty=["es-MX"]))


def test_fixes_are_ordered_by_gain_with_at_most_three_per_rule():
    tracked = [_term(f"term{i}", 40 + i, 50) for i in range(8)]
    fixes = evaluate(_market(*tracked, keywords="k" * 100)).fixes
    assert [f.terms for f in fixes] == [["term7"], ["term6"], ["term5"]]
    assert [f.gain for f in fixes] == sorted((f.gain for f in fixes), reverse=True)


def test_a_term_covered_by_another_locale_of_the_store_is_covered():
    other = Listing("es-MX", "Calma", None, "yoga")
    assert evaluate(_market(_term("yoga"), others=[other])).uncovered == 0


async def _listing(world: _World, texts: dict[str, tuple[str, str, str]], editable=("name", "keywords")) -> None:
    async with async_session_factory() as session:
        for locale, (name, subtitle, keywords) in texts.items():
            session.add(AppMetadataLocalization(
                app_id=world.app_id, kind="app_info", asc_localization_id=f"i-{locale}", asc_parent_id="i", locale=locale, name=name, subtitle=subtitle,
            ))
            session.add(AppMetadataLocalization(
                app_id=world.app_id, kind="version", asc_localization_id=f"v-{locale}", asc_parent_id="v", locale=locale, description="d", keywords=keywords,
            ))
        session.add(AppMetadataState(app_id=world.app_id, editable_fields_json=list(editable)))
        await session.commit()


async def _check(world: _World):
    async with async_session_factory() as session:
        return await run_aso_check(world.app_id, world.owner, session)


@pytest.fixture
def offline(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the audit made a request")

    monkeypatch.setattr(httpx, "AsyncClient", refuse)


def test_a_word_in_two_locales_of_a_store_is_reported_once_for_it(offline):
    async def go():
        world = await _world()
        await _listing(world, {
            "en-US": ("Calm", "Sleep", "yoga,relax"), "es-MX": ("Calma", "Dormir", "yoga,respirar"),
            # Mexico reads en-GB too, but that is no extra space for it.
            "en-GB": ("Calm", "Sleep", "yoga"),
        })
        out = await _check(world)
        repeats = [i for i in out.items if i.code == "kw-repeated-locale"]
        assert [(i.severity, i.locale) for i in repeats] == [("info", "es-MX")]
        [us] = [c.name for c in out.countries if c.territory_code == "US"]
        assert repeats[0].message.startswith(us) and "yoga" in repeats[0].message
        assert "respirar" not in repeats[0].message

    run_async(go())


def test_spaces_and_filler_words_are_reported_per_locale(offline):
    async def go():
        world = await _world()
        await _listing(world, {"en-US": ("Calm", "Sleep", "yoga, relax ,free,app"), "de-DE": ("Ruhe", "Schlaf", "yoga")})
        items = {(i.code, i.locale): i for i in (await _check(world)).items}
        assert "2 spaces" in items["kw-spaces", "en-US"].message
        assert all(word in items["kw-filler", "en-US"].message for word in ("free", "app"))
        assert ("kw-spaces", "de-DE") not in items and ("kw-filler", "de-DE") not in items

    run_async(go())


def test_countries_rest_mcp_and_growth_agree(offline, monkeypatch):
    async def go():
        world = await _world()
        await _listing(world, {"en-US": ("Calm", "Sleep", "relax"), "de-DE": ("Ruhe", "Schlaf", "")}, editable=("name",))
        await world.load(
            {"keyword": "calm", "store": "us", "popularity": 60, "difficulty": 40, "rank": 1},
            {"keyword": "yoga", "store": "us", "popularity": 50, "difficulty": 20, "rank": 1000},
            {"keyword": "schlaf", "store": "de", "popularity": 30, "difficulty": 10},
            {"keyword": "ruhig", "store": "de", "popularity": 10, "difficulty": 10},
            {"keyword": "unknown", "store": "de"},
        )
        out = await _check(world)
        countries = {c.territory_code: c for c in out.countries}
        assert list(countries) == ["US", "DE"] and not out.keywords_editable
        us, de = countries["US"], countries["DE"]
        assert (us.rankings, us.competition, us.missing) == (55, 69, [])
        assert (de.rankings, de.missing, de.unchecked) == (None, ["rankings"], 1)
        assert [f.value for f in us.fixes if f.code == "keyword-room"] == ["relax,yoga"]
        assert min(us.score, de.score) < out.score < max(us.score, de.score)

        monkeypatch.setattr(
            mcp_context, "get_access_token", lambda: _fake_access_token(world.owner["user_id"]),
        )
        async with Client(mcp) as client:
            tool = (await client.call_tool("aso_aso_check", {"app_id": world.app_id})).structured_content
        assert tool["countries"] == [c.model_dump() for c in out.countries]

        async with async_session_factory() as session:
            tips = await GrowthRecommendationService(session).recommendations_for_app(world.app_id)
        assert [t.title.removeprefix("Cover more searches in ") for t in tips] == [us.name, de.name]
        assert tips[0].cta_path == f"/apps/{world.app_id}/aso-check"

    run_async(go())
