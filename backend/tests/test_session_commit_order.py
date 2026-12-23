"""Bug 047: a request is answered only after its session is committed."""

from __future__ import annotations

import uuid

import httpx
from fastapi.routing import APIRoute
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.db.session import async_session_factory, get_session
from app.main import app
from app.models.preset import PricePreset
from app.models.user import User
from tests._async_harness import run_async
from tests.test_app_analytics_upsert_dedupe import _ensure_schema


class _Commits:
    """Records commits and answers in the order they happen during one request."""

    def __init__(self, monkeypatch, fail: bool = False) -> None:
        self.events: list[str] = []
        self.watching = False
        commit = AsyncSession.commit

        async def watched(session):
            if self.watching:
                self.events.append("commit")
                if fail:
                    raise RuntimeError("the disk is full")
            await commit(session)

        monkeypatch.setattr(AsyncSession, "commit", watched)

    async def app(self, scope, receive, send):
        async def answer(message):
            if message["type"] == "http.response.start":
                self.events.append("answer")
            await send(message)

        self.watching = True
        try:
            await app(scope, receive, answer)
        finally:
            self.watching = False


async def _create_preset(commits: _Commits) -> tuple[int, int]:
    """Status code, and how many presets are stored afterwards."""
    await _ensure_schema()
    async with async_session_factory() as session:
        user = User(email=f"{uuid.uuid4().hex}@x.x", password_hash="x", name="Owner")
        session.add(user)
        await session.commit()
    transport = httpx.ASGITransport(app=commits.app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/api/v1/presets", json={"name": "Europe", "index_type": "ppp", "base_price": 4.99},
            headers={"Authorization": f"Bearer {create_access_token({'sub': str(user.id)})}"},
        )
    async with async_session_factory() as session:
        stored = await session.scalar(
            select(func.count()).select_from(PricePreset).where(PricePreset.user_id == user.id)
        )
    return response.status_code, stored


def test_the_answer_waits_for_the_commit(monkeypatch):
    commits = _Commits(monkeypatch)

    assert run_async(_create_preset(commits)) == (201, 1)
    assert commits.events == ["commit", "answer"]


def test_a_failed_commit_is_not_reported_as_success(monkeypatch):
    assert run_async(_create_preset(_Commits(monkeypatch, fail=True))) == (500, 0)


def test_every_route_commits_before_it_answers():
    def late(dependant):
        for sub in dependant.dependencies:
            if sub.call is get_session and sub.computed_scope != "function":
                yield sub
            yield from late(sub)

    routes = [route for route in app.routes if isinstance(route, APIRoute)]
    assert len(routes) > 100
    assert [route.path for route in routes if any(late(route.dependant))] == []
