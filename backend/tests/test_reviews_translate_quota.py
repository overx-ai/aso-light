"""Bug 003: reviews translate must report the per-app AI call cap as a quota error, not an outage."""
from __future__ import annotations

from types import ModuleType
from typing import Any

import pytest
from fastapi import HTTPException, status
from fastmcp.exceptions import ToolError

import app.api.v1.reviews as rest_reviews
import app.mcp.tools.reviews as mcp_reviews
from app.schemas.review import TranslateReviewIn, TranslateReviewOut
from app.services.metadata.translate import MONTHLY_AI_CALL_CAP, TranslatorUnavailableError
from tests._async_harness import run_async
from tests.test_review_app_map import _mcp_world, _request_session, _rest_world
from tests.test_reviews_draft_cap import REVIEW_ID, _seed_usage

TARGET_LOCALE = "de-DE"
CAP_TEXT = f"cap: {MONTHLY_AI_CALL_CAP}"
UNAVAILABLE_DETAIL = "AI translation service unavailable"
PROVIDER_ERRORS = [
    TranslatorUnavailableError("All configured translation providers failed"),
    RuntimeError("raw-python-detail"),
]


class _FakeTranslator:
    model_name = "stub:model"

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls = 0

    async def translate(self, *args: Any, **kwargs: Any) -> str:
        self.calls += 1
        if self.error is not None:
            raise self.error
        return "translated"


def _install_translator(
    monkeypatch: pytest.MonkeyPatch, module: ModuleType, translator: _FakeTranslator,
) -> None:
    monkeypatch.setattr(module, "build_translator", lambda settings: translator)


async def _rest_translate(world: dict[str, Any]) -> TranslateReviewOut:
    async with _request_session() as session:
        return await rest_reviews.translate_review(
            app_id=world["app_a_id"],
            review_id=REVIEW_ID,
            body=TranslateReviewIn(target_locale=TARGET_LOCALE),
            current_user={"user_id": world["user_a_id"]},
            session=session,
        )


async def _mcp_translate(world: dict[str, Any]) -> TranslateReviewOut:
    return await mcp_reviews.translate_review(
        app_id=world["app_a_id"], review_id=REVIEW_ID, target_locale=TARGET_LOCALE,
    )


def test_rest_translate_at_cap_is_429_with_the_cap_message(monkeypatch: pytest.MonkeyPatch):
    translator = _FakeTranslator()

    async def go():
        world = await _rest_world(monkeypatch)
        _install_translator(monkeypatch, rest_reviews, translator)
        await _seed_usage(world["app_a_id"], MONTHLY_AI_CALL_CAP)
        await _rest_translate(world)

    with pytest.raises(HTTPException) as exc_info:
        run_async(go())
    assert exc_info.value.status_code == status.HTTP_429_TOO_MANY_REQUESTS
    assert CAP_TEXT in exc_info.value.detail
    assert translator.calls == 0


def test_mcp_translate_at_cap_is_tool_error_with_the_cap_message(monkeypatch: pytest.MonkeyPatch):
    translator = _FakeTranslator()

    async def go():
        world = await _mcp_world(monkeypatch)
        _install_translator(monkeypatch, mcp_reviews, translator)
        await _seed_usage(world["app_a_id"], MONTHLY_AI_CALL_CAP)
        await _mcp_translate(world)

    with pytest.raises(ToolError) as exc_info:
        run_async(go())
    assert CAP_TEXT in str(exc_info.value)
    assert translator.calls == 0


@pytest.mark.parametrize("error", PROVIDER_ERRORS, ids=lambda e: type(e).__name__)
def test_rest_translate_provider_failure_is_502_with_a_fixed_detail(
    monkeypatch: pytest.MonkeyPatch, error: Exception,
):
    async def go():
        world = await _rest_world(monkeypatch)
        _install_translator(monkeypatch, rest_reviews, _FakeTranslator(error))
        await _rest_translate(world)

    with pytest.raises(HTTPException) as exc_info:
        run_async(go())
    assert exc_info.value.status_code == status.HTTP_502_BAD_GATEWAY
    assert exc_info.value.detail == UNAVAILABLE_DETAIL


@pytest.mark.parametrize("error", PROVIDER_ERRORS, ids=lambda e: type(e).__name__)
def test_mcp_translate_provider_failure_is_tool_error_with_a_fixed_message(
    monkeypatch: pytest.MonkeyPatch, error: Exception,
):
    async def go():
        world = await _mcp_world(monkeypatch)
        _install_translator(monkeypatch, mcp_reviews, _FakeTranslator(error))
        await _mcp_translate(world)

    with pytest.raises(ToolError) as exc_info:
        run_async(go())
    assert str(exc_info.value) == UNAVAILABLE_DETAIL
