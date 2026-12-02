"""Bug 004: a review translation must not be served from a cached app-description translation."""
from __future__ import annotations

import pytest
from sqlalchemy import select

import app.api.v1.reviews as rest_reviews
import app.mcp.tools.reviews as mcp_reviews
from app.db.session import async_session_factory
from app.models.metadata import MetadataTranslationCache
from app.services.metadata.translate import REVIEW_BODY_FIELD_KIND, source_hash
from tests._async_harness import run_async
from tests.test_review_app_map import _mcp_world, _rest_world
from tests.test_reviews_draft_cap import REVIEW_ID
from tests.test_reviews_translate_quota import (
    TARGET_LOCALE,
    _FakeTranslator,
    _install_translator,
    _mcp_translate,
    _rest_translate,
)

SOURCE_LOCALE = "en-US"
REVIEW_BODY = f"Body for {REVIEW_ID}"
DESCRIPTION_FIELD_KIND = "description"
DESCRIPTION_TRANSLATION = "cached description translation"


async def _cache_description_translation(app_id: int) -> None:
    async with async_session_factory() as session:
        session.add(
            MetadataTranslationCache(
                app_id=app_id,
                source_locale=SOURCE_LOCALE,
                target_locale=TARGET_LOCALE,
                source_hash=source_hash(REVIEW_BODY),
                field_kind=DESCRIPTION_FIELD_KIND,
                translated_text=DESCRIPTION_TRANSLATION,
                model="stub:model",
            )
        )
        await session.commit()


async def _kinds_cached_for_review_body(app_id: int) -> list[str]:
    async with async_session_factory() as session:
        stmt = select(MetadataTranslationCache.field_kind).where(
            MetadataTranslationCache.app_id == app_id,
            MetadataTranslationCache.source_locale == SOURCE_LOCALE,
            MetadataTranslationCache.target_locale == TARGET_LOCALE,
            MetadataTranslationCache.source_hash == source_hash(REVIEW_BODY),
        )
        return sorted((await session.execute(stmt)).scalars())


@pytest.mark.parametrize(
    ("build_world", "module", "translate"),
    [(_rest_world, rest_reviews, _rest_translate), (_mcp_world, mcp_reviews, _mcp_translate)],
    ids=["rest", "mcp"],
)
def test_review_translate_ignores_a_cached_description(
    monkeypatch: pytest.MonkeyPatch, build_world, module, translate,
):
    translator = _FakeTranslator()

    async def go():
        world = await build_world(monkeypatch)
        _install_translator(monkeypatch, module, translator)
        await _cache_description_translation(world["app_a_id"])
        out = await translate(world)
        return out, await _kinds_cached_for_review_body(world["app_a_id"])

    out, kinds = run_async(go())
    assert out.translation == "translated"
    assert out.cached is False
    assert translator.calls == 1
    # Without this the test passes vacuously once the fake's body or territory drifts:
    # the review's row must share the seeded row's whole key except the kind.
    assert kinds == [DESCRIPTION_FIELD_KIND, REVIEW_BODY_FIELD_KIND]
