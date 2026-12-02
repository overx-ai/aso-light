"""Bug 004: a review translation must not be served from a cached app-description translation."""
from __future__ import annotations

import pytest

import app.api.v1.reviews as rest_reviews
import app.mcp.tools.reviews as mcp_reviews
from app.db.session import async_session_factory
from app.models.metadata import MetadataTranslationCache
from app.services.metadata.translate import source_hash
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

REVIEW_BODY = f"Body for {REVIEW_ID}"
DESCRIPTION_TRANSLATION = "cached description translation"


async def _cache_description_translation(app_id: int) -> None:
    async with async_session_factory() as session:
        session.add(
            MetadataTranslationCache(
                app_id=app_id,
                source_locale="en-US",
                target_locale=TARGET_LOCALE,
                source_hash=source_hash(REVIEW_BODY),
                field_kind="description",
                translated_text=DESCRIPTION_TRANSLATION,
                model="stub:model",
            )
        )
        await session.commit()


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
        return await translate(world)

    out = run_async(go())
    assert out.translation == "translated"
    assert out.cached is False
    assert translator.calls == 1
