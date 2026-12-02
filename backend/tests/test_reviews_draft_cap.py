"""Bug 002: an AI review draft must be refused at the per-app AI call cap and counted below it."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import ModuleType
from typing import Any

import pytest
from fastapi import HTTPException, status
from fastmcp.exceptions import ToolError
from sqlalchemy import func, select

import app.api.v1.reviews as rest_reviews
import app.mcp.tools.reviews as mcp_reviews
from app.db.session import async_session_factory
from app.models.metadata import MetadataTranslationCache
from app.schemas.review import DraftIn, DraftOut
from app.services.metadata.translate import MONTHLY_AI_CALL_CAP
from tests._async_harness import run_async
from tests.test_review_app_map import _mcp_world, _request_session, _rest_world

REVIEW_ID = "rev-A1"
DRAFT_TEXT = "drafted reply"


def _record_drafter_calls(monkeypatch: pytest.MonkeyPatch, module: ModuleType) -> list[dict]:
    calls: list[dict] = []

    async def _fake_draft_reply(**kwargs: Any) -> str:
        calls.append(kwargs)
        return DRAFT_TEXT

    monkeypatch.setattr(module.settings, "ANTHROPIC_API_KEY", "fake-anthropic-key")
    monkeypatch.setattr(module, "draft_reply", _fake_draft_reply)
    return calls


async def _seed_usage(app_id: int, rows: int) -> None:
    recent = datetime.now(timezone.utc) - timedelta(days=1)
    async with async_session_factory() as session:
        session.add_all(
            MetadataTranslationCache(
                app_id=app_id,
                source_locale="en-US",
                target_locale="de-DE",
                source_hash=f"seed-{i}",
                field_kind="description",
                translated_text="seed",
                model="stub:model",
                created_at=recent,
            )
            for i in range(rows)
        )
        await session.commit()


async def _usage_count(app_id: int) -> int:
    async with async_session_factory() as session:
        stmt = (
            select(func.count())
            .select_from(MetadataTranslationCache)
            .where(MetadataTranslationCache.app_id == app_id)
        )
        return (await session.execute(stmt)).scalar_one()


async def _rest_draft(world: dict[str, Any]) -> DraftOut:
    async with _request_session() as session:
        return await rest_reviews.draft_review_reply(
            app_id=world["app_a_id"],
            review_id=REVIEW_ID,
            body=DraftIn(),
            current_user={"user_id": world["user_a_id"]},
            session=session,
        )


async def _mcp_draft(world: dict[str, Any]) -> DraftOut:
    return await mcp_reviews.draft_review_reply(
        app_id=world["app_a_id"], review_id=REVIEW_ID,
    )


def test_rest_draft_at_cap_is_429_and_never_calls_the_drafter(monkeypatch: pytest.MonkeyPatch):
    calls: list[dict] = []

    async def go():
        world = await _rest_world(monkeypatch)
        recorded = _record_drafter_calls(monkeypatch, rest_reviews)
        await _seed_usage(world["app_a_id"], MONTHLY_AI_CALL_CAP)
        try:
            await _rest_draft(world)
        finally:
            calls.extend(recorded)

    with pytest.raises(HTTPException) as exc_info:
        run_async(go())
    assert exc_info.value.status_code == status.HTTP_429_TOO_MANY_REQUESTS
    assert calls == []


def test_mcp_draft_at_cap_is_tool_error_and_never_calls_the_drafter(
    monkeypatch: pytest.MonkeyPatch,
):
    calls: list[dict] = []

    async def go():
        world = await _mcp_world(monkeypatch)
        recorded = _record_drafter_calls(monkeypatch, mcp_reviews)
        await _seed_usage(world["app_a_id"], MONTHLY_AI_CALL_CAP)
        try:
            await _mcp_draft(world)
        finally:
            calls.extend(recorded)

    with pytest.raises(ToolError, match=str(MONTHLY_AI_CALL_CAP)):
        run_async(go())
    assert calls == []


def test_rest_draft_below_cap_is_counted_and_the_next_one_is_refused(
    monkeypatch: pytest.MonkeyPatch,
):
    async def go():
        world = await _rest_world(monkeypatch)
        calls = _record_drafter_calls(monkeypatch, rest_reviews)
        await _seed_usage(world["app_a_id"], MONTHLY_AI_CALL_CAP - 1)

        draft = await _rest_draft(world)
        assert draft.suggestion == DRAFT_TEXT
        assert await _usage_count(world["app_a_id"]) == MONTHLY_AI_CALL_CAP

        with pytest.raises(HTTPException) as exc_info:
            await _rest_draft(world)
        assert exc_info.value.status_code == status.HTTP_429_TOO_MANY_REQUESTS
        assert len(calls) == 1

    run_async(go())


def test_mcp_draft_below_cap_is_counted_and_the_next_one_is_refused(
    monkeypatch: pytest.MonkeyPatch,
):
    async def go():
        world = await _mcp_world(monkeypatch)
        calls = _record_drafter_calls(monkeypatch, mcp_reviews)
        await _seed_usage(world["app_a_id"], MONTHLY_AI_CALL_CAP - 1)

        draft = await _mcp_draft(world)
        assert draft.suggestion == DRAFT_TEXT
        assert await _usage_count(world["app_a_id"]) == MONTHLY_AI_CALL_CAP

        with pytest.raises(ToolError):
            await _mcp_draft(world)
        assert len(calls) == 1

    run_async(go())
