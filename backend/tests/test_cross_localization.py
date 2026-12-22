from __future__ import annotations

import re
import uuid
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastmcp.exceptions import ToolError
from sqlalchemy import select

import app.mcp.tools.keywords as keyword_tools
from app.api.v1.keywords import add_tracked_keyword
from app.core.security import hash_password
from app.data.territories import TERRITORIES
from app.db.base import Base
from app.db.session import async_session_factory, engine
from app.mcp.server import mcp
from app.models.app import App
from app.models.credential import ASCCredential
from app.models.keyword import Keyword, KeywordTracking
from app.models.metadata import AppMetadataLocalization
from app.models.user import User
from app.schemas.keyword import KeywordCreate
from app.services.keyword_intel.free import (
    FreeKeywordIntel,
    clear_hint_cache,
    storefront_stopwords,
)
from app.services.keywords.cross_localization import (
    canonical_locale,
    get_cross_localization_table,
    get_indexed_locales_for_territory,
    get_territories_for_locale,
    same_language,
    storefront_for_locale,
)
from app.services.listing.service import ListingOptimizerService
from tests._async_harness import run_async

ALL_LOCALES = sorted({row["locale"] for row in get_cross_localization_table()})
TERMS = [f"term{i}" for i in range(10)]
LOCALE_LABELS_FILE = (
    Path(__file__).resolve().parents[2] / "frontend/src/components/metadata/localeLabel.ts"
)


# ---- the table ------------------------------------------------------------


@pytest.mark.parametrize(("territory", "locales"), [
    ("DE", ["de-DE", "en-GB"]),
    ("GB", ["en-GB"]),
    ("JP", ["ja", "en-US"]),
])
def test_storefront_lists_apples_languages(territory, locales):
    assert get_indexed_locales_for_territory(territory) == locales


def test_table_covers_every_storefront_and_locale():
    us = get_indexed_locales_for_territory("US")
    assert us[0] == "en-US" and len(us) == 10
    table = get_cross_localization_table()
    assert len({row["territory_code"] for row in table}) == 175
    assert len(ALL_LOCALES) == 50
    assert {row["territory_code"] for row in table} <= {t["code"] for t in TERRITORIES}
    assert set(table[0]) == {"territory_code", "locale", "is_indexed"}


@pytest.mark.skipif(not LOCALE_LABELS_FILE.exists(), reason="backend checked out alone")
def test_frontend_offers_the_same_locales():
    body = LOCALE_LABELS_FILE.read_text().split("LOCALE_LABELS", 1)[1].split("};", 1)[0]
    assert sorted(re.findall(r'^\s*"?([\w-]+)"?:', body, re.M)) == ALL_LOCALES


# ---- home storefronts -----------------------------------------------------


def test_every_locale_resolves_to_a_storefront_that_lists_it():
    for locale in ALL_LOCALES:
        assert locale in get_indexed_locales_for_territory(storefront_for_locale(locale)), locale


@pytest.mark.parametrize(("locale", "home"), [
    ("ca", "ES"), ("cs", "CZ"), ("da", "DK"), ("el", "GR"), ("fi", "FI"), ("he", "IL"),
    ("hi", "IN"), ("hr", "HR"), ("hu", "HU"), ("id", "ID"), ("it", "IT"), ("ja", "JP"),
    ("ko", "KR"), ("ms", "MY"), ("no", "NO"), ("pl", "PL"), ("ro", "RO"), ("ru", "RU"),
    ("sk", "SK"), ("sv", "SE"), ("th", "TH"), ("tr", "TR"), ("uk", "UA"), ("vi", "VN"),
    ("zh-Hans", "CN"), ("zh-Hant", "TW"), ("bn-BD", "IN"),
    ("nl-NL", "NL"), ("ar-SA", "SA"), ("ur-PK", "PK"), ("en-GB", "GB"), ("en-US", "US"),
    # Codes the Search tab used to store.
    ("jp-JP", "JP"), ("gb-GB", "GB"),
])
def test_home_storefront(locale, home):
    assert storefront_for_locale(locale) == home


@pytest.mark.parametrize(("old", "code"), [("nl", "nl-NL"), ("ar", "ar-SA"), ("nb", "no")])
def test_old_codes_behave_as_apples(old, code):
    assert code in ALL_LOCALES
    assert storefront_for_locale(old) == storefront_for_locale(code)
    assert get_territories_for_locale(old) == get_territories_for_locale(code) != []


@pytest.mark.parametrize(("stored", "code"), [
    ("en_us", "en-US"), ("ZH-hant", "zh-Hant"), ("jp-JP", "ja"), ("gb_gb", "en-GB"),
    ("de-AT", "de-AT"), ("", ""),
])
def test_other_spellings_become_apples_code(stored, code):
    assert canonical_locale(stored) == code


def test_only_the_chinese_scripts_split_a_language():
    assert not same_language("zh-Hans", "zh-Hant")
    assert same_language("zh-Hant", "zh-Hant")
    for a, b in (("pt-BR", "pt-PT"), ("es-ES", "es-MX"), ("fr-FR", "fr-CA"), ("en-US", "en-GB")):
        assert same_language(a, b)


def test_stopwords_follow_the_storefronts_languages():
    assert {"het", "the"} <= storefront_stopwords("SR")
    assert {"votre", "the"} <= storefront_stopwords("EG")


def test_a_variant_is_scored_in_the_storefront_and_the_locales_home():
    asked: list[tuple[str, str]] = []

    class Intel(FreeKeywordIntel):
        async def popularity(self, term: str, storefront: str) -> int:
            asked.append((term, storefront))
            return 1

    run_async(Intel().pick_best_variant(["temporizador"], "es-MX", "US"))
    run_async(Intel().pick_best_variant(["schlaf"], "de-DE", "DE"))
    assert asked == [("temporizador", "US"), ("temporizador", "MX"), ("schlaf", "DE")]


# ---- packing --------------------------------------------------------------


class _Hints:
    async def get_suggestions(self, term: str, country: str = "us") -> list[str]:
        return [term]


class _Search:
    async def search_apps(self, term: str, country: str = "us", limit: int = 10) -> list[dict]:
        return []


async def _seed_app(live: list[str]) -> tuple[int, int]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as session:
        user = User(email=f"loc-{suffix}@example.com", password_hash=hash_password("pw-123456"), name="loc")
        session.add(user)
        await session.flush()
        cred = ASCCredential(
            user_id=user.id, name="loc", issuer_id=f"i-{suffix}", key_id=f"k-{suffix}",
            private_key_encrypted="unused",
        )
        session.add(cred)
        await session.flush()
        app = App(
            credential_id=cred.id, asc_app_id=f"adam-{suffix}", bundle_id=f"ai.overx.{suffix}",
            name="Zenly", platform="ios",
        )
        session.add(app)
        await session.flush()
        session.add_all([
            AppMetadataLocalization(
                app_id=app.id, kind="app_info", asc_localization_id=f"ai-{locale}",
                asc_parent_id="info", locale=locale, name="Zenly term0",
            )
            for locale in live
        ])
        await session.commit()
        return app.id, user.id


@pytest.fixture
def pack(monkeypatch):
    """Runs the MCP tool; returns its output and the (term, locale) pairs sent to the paid translator."""
    clear_hint_cache()
    paid: list[tuple[str, str]] = []

    async def variants(_translator, _session, _app_id, term, _source, locale):
        paid.append((term, locale))
        return [f"{term}{locale.replace('-', '').lower()}"]

    async def resolve(app_id, session):
        return await session.get(App, app_id)

    monkeypatch.setattr(keyword_tools, "keyword_variants", variants)
    monkeypatch.setattr(keyword_tools, "resolve_app", resolve)
    monkeypatch.setattr(keyword_tools, "FreeKeywordIntel", lambda: FreeKeywordIntel(_Hints(), _Search()))

    def run(storefront: str, live: list[str], **kwargs):
        async def go():
            app_id, _ = await _seed_app(live)
            tool = await mcp.get_tool("keyword_intel_pack_fields")
            return await tool.fn(app_id=app_id, terms=TERMS, storefront=storefront, **kwargs)

        paid.clear()
        return run_async(go()), list(paid)

    yield run
    clear_hint_cache()


@pytest.mark.parametrize(("storefront", "planned"), [
    ("US", 30), ("DE", 10), ("IN", 10), ("CH", 30), ("ES", 10), ("RU", 10),
    ("EG", 10), ("BE", 20),
])
def test_default_pack_pays_only_for_the_planned_translations(pack, storefront, planned):
    out, paid = pack(storefront, ALL_LOCALES)
    assert len(paid) == planned
    left_out = set(get_indexed_locales_for_territory(storefront)) - set(out.values_by_locale)
    assert all(any(loc in w for w in out.warnings) for loc in left_out)


def test_default_us_pack_keeps_its_locales(pack):
    out, _ = pack("US", ALL_LOCALES)
    assert list(out.values_by_locale) == ["en-US", "es-MX", "fr-FR", "pt-BR"]


def test_app_without_en_gb_is_told_to_add_it_for_germany(pack):
    out, paid = pack("DE", ["en-US"])
    assert paid == []
    assert list(out.values_by_locale) == ["en-GB"]
    assert any("en-GB" in w and "no metadata" in w for w in out.warnings)
    assert "term0" not in out.values_by_locale["en-GB"].split(",")

    with pytest.raises(ToolError, match="not listed for DE"):
        pack("DE", ["en-US"], locales=["en-US"])

    us, _ = pack("US", ["en-US"])
    assert us.values_by_locale["en-US"]


def test_a_taiwan_pack_translates_simplified_terms(pack):
    out, paid = pack("TW", ["zh-Hans"], source_locale="zh-Hans")
    assert paid == [(term, "zh-Hant") for term in TERMS]
    packed = out.values_by_locale["zh-Hant"].split(",")
    assert packed != [""] and all(word.endswith("zhhant") for word in packed)


def test_pack_accepts_an_old_code(pack):
    out, _ = pack("NL", ["en-US", "nl-NL"], locales=["nl"])
    assert list(out.values_by_locale) == ["nl-NL"]


# ---- listing optimizer ----------------------------------------------------


@pytest.mark.parametrize(("storefront", "live", "source"), [
    ("DE", ["en-US"], "en-US"),
    ("DE", ["de-DE", "en-US"], "de-DE"),
    ("TR", ["en-GB", "tr"], "tr"),
    ("NO", ["en-US", "no"], "no"),
    ("IN", ["en-US", "hi"], "en-US"),
    ("US", ["ar-SA", "en-US"], "en-US"),
    ("TW", ["en-US", "zh-Hans"], "en-US"),
    ("AU", ["en-CA", "en-GB"], "en-GB"),
    ("DE", ["en-AU", "en-US"], "en-US"),
])
def test_source_locale_is_one_the_app_has(storefront, live, source):
    async def go():
        app_id, _ = await _seed_app(live)
        async with async_session_factory() as session:
            service = ListingOptimizerService(session, await session.get(App, app_id), translator=None)
            assert await service._source_locale(storefront) == source

    run_async(go())


def test_rank_refresh_cap_never_drops_the_us():
    async def go():
        app_id, _ = await _seed_app(ALL_LOCALES)
        async with async_session_factory() as session:
            service = ListingOptimizerService(session, await session.get(App, app_id), translator=None)
            assert (await service.live_storefronts())[0] == "US"

    run_async(go())


# ---- tracked keywords -----------------------------------------------------


@pytest.mark.parametrize("surface", ["rest", "mcp"])
def test_new_keywords_get_apples_code_and_old_rows_count_as_duplicates(monkeypatch, surface):
    text = f"slaap {uuid.uuid4().hex[:6]}"
    old_text = f"wekker {uuid.uuid4().hex[:6]}"
    search_tab_text = f"timer {uuid.uuid4().hex[:6]}"

    async def go():
        app_id, user_id = await _seed_app([])

        async def resolve(app_id, session):
            return await session.get(App, app_id)

        monkeypatch.setattr(keyword_tools, "resolve_app", resolve)

        async def add(term: str, locale: str):
            if surface == "mcp":
                tool = await mcp.get_tool("keywords_add")
                return await tool.fn(app_id=app_id, text=term, locale=locale)
            async with async_session_factory() as session:
                out = await add_tracked_keyword(
                    app_id, KeywordCreate(text=term, locale=locale), {"user_id": user_id}, session,
                )
                await session.commit()
                return out

        async with async_session_factory() as session:
            for term, locale in ((old_text, "nl"), (search_tab_text, "jp-JP")):
                old = Keyword(text=term, locale=locale)
                session.add(old)
                await session.flush()
                session.add(KeywordTracking(app_id=app_id, keyword_id=old.id))
            await session.commit()

        assert (await add(text, "nl")).keyword.locale == "nl-NL"
        duplicates = (
            (text, "nl-NL"), (old_text, "nl-NL"), (old_text, "nl"), (search_tab_text, "ja"),
        )
        for term, locale in duplicates:
            with pytest.raises((HTTPException, ToolError), match="already being tracked"):
                await add(term, locale)
        async with async_session_factory() as session:
            rows = (await session.execute(select(Keyword.locale).where(Keyword.text == old_text))).scalars().all()
            assert rows == ["nl"]

    run_async(go())
