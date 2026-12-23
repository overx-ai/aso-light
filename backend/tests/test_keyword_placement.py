"""Bug 097: a tracked phrase is placed when its words are, because Apple combines them."""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager

import pytest

import app.mcp.tools.aso as aso_tools
from app.api.v1.aso_check import run_aso_check
from app.db.base import Base
from app.db.session import async_session_factory, engine
from app.models.app import App
from app.models.credential import ASCCredential
from app.models.keyword import Keyword, KeywordTracking
from app.models.metadata import AppMetadataLocalization
from app.models.user import User
from app.services.metadata.coloring import classify_keyword
from tests._async_harness import run_async


@pytest.mark.parametrize(("keyword", "name", "subtitle", "field", "placement"), [
    ("sleep timer", "Calm", "Relax", "sleep,timer", "keywords"),
    ("breathing", "Calm", "Relax", "breathing timer,calm", "keywords"),
    ("sleep timer", "Sleep & Relax", "Calm", "timer", "keywords"),
    ("timer sleep", "Sleep Timer", None, None, "title"),
    ("sleep timer", "Calm", "Timer for Sleep", None, "subtitle"),
    ("art", "Smart Timer", "Party", "start", "none"),
    ("sleep timer", "Sleep", "Relax", "sounds", "none"),
])
def test_a_phrase_is_placed_by_its_words(keyword, name, subtitle, field, placement):
    assert classify_keyword(keyword, name, subtitle, field) == placement


@pytest.mark.parametrize(("keyword", "name", "field", "placement"), [
    ("瞑想", "やさしい瞑想アプリ", None, "title"),
    ("冥想", "每日冥想", None, "title"),
    ("สมาธิ", "แอปสมาธิ", None, "title"),
    ("명상", "명상과 수면", None, "title"),
    ("تأمل", "التأمل والنوم", None, "title"),
    ("מדיטציה", "המדיטציה שלי", None, "title"),
    ("睡眠", "ヨガ", "睡眠音,呼吸", "keywords"),
    ("yoga", "Yogaヨガ", None, "title"),
    ("yoga ヨガ", "Yogaヨガ", None, "title"),
    ("art", "Smartヨガ", None, "none"),
    ("5分", "15分瞑想", None, "none"),
    ("瞑想", "ヨガ", "呼吸", "none"),
])
def test_scripts_without_spaces_match_inside_longer_text(keyword, name, field, placement):
    assert classify_keyword(keyword, name, None, field) == placement


async def _seed_phrase_tracked_in_two_locales() -> tuple[int, int]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    suffix = uuid.uuid4().hex[:8]
    async with async_session_factory() as session:
        owner = User(email=f"placement-{suffix}@example.com", password_hash="x", name="Owner")
        session.add(owner)
        await session.flush()
        cred = ASCCredential(
            user_id=owner.id, name="ASC", issuer_id=suffix, key_id=suffix, private_key_encrypted="enc",
        )
        session.add(cred)
        await session.flush()
        app = App(
            credential_id=cred.id, asc_app_id=suffix, bundle_id=f"ai.overx.{suffix}", name="Calm", platform="ios",
        )
        session.add(app)
        await session.flush()
        for locale in ("en-US", "en-GB"):
            keyword = Keyword(text=f"missing phrase {suffix}", locale=locale)
            session.add(keyword)
            await session.flush()
            session.add(KeywordTracking(app_id=app.id, keyword_id=keyword.id))
        session.add(AppMetadataLocalization(
            app_id=app.id, kind="app_info", locale="en-US", name="Calm", subtitle="Relax",
            asc_localization_id=f"info-{suffix}", asc_parent_id="info",
        ))
        await session.commit()
        return owner.id, app.id


@pytest.mark.parametrize("surface", ["rest", "mcp"])
def test_a_phrase_tracked_in_two_locales_is_reported_once(monkeypatch, surface):
    async def go() -> list[str]:
        user_id, app_id = await _seed_phrase_tracked_in_two_locales()
        async with async_session_factory() as session:
            if surface == "rest":
                out = await run_aso_check(app_id=app_id, current_user={"user_id": user_id}, session=session)
            else:
                @asynccontextmanager
                async def scope():
                    yield session

                async def resolve(app_id, session):
                    return await session.get(App, app_id)

                monkeypatch.setattr(aso_tools, "session_scope", scope)
                monkeypatch.setattr(aso_tools, "resolve_app", resolve)
                monkeypatch.setattr(aso_tools, "get_user_id", lambda: user_id)
                out = await aso_tools.aso_check_tool(app_id=app_id)
        return [item.locale for item in out.items if item.code == "tracked-not-placed"]

    assert run_async(go()) == ["en-US"]
