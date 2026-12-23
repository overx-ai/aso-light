"""Bug 082: a sync does not put older text over what was saved while it was reading."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select, update

from app.api.v1 import metadata as metadata_routes
from app.db.session import async_session_factory
from app.mcp import context as mcp_context
from app.mcp.server import mcp
from app.mcp.tools import metadata as mcp_metadata
from app.models.app import App
from app.models.metadata import AppMetadataLocalization, AppMetadataState
from app.schemas.metadata import LocaleUpsertIn
from app.services.metadata.bulk import BulkMetadataService
from app.services.metadata.snapshot import MetadataSnapshotService
from tests._async_harness import run_async
from tests.test_pricing_fixes import _seed_iap_fixture, _StubClient

OLD, NEW, FRESH = "old text", "new text", "changed at Apple"
VERSION = {"id": "v1", "attributes": {"appStoreState": "PREPARE_FOR_SUBMISSION", "platform": "IOS"}}


class _Apple:
    """Answers the read, then runs ``meanwhile`` before the sync can store it."""

    def __init__(self, texts: dict[str, str], meanwhile: Callable[[], Awaitable[None]] | None = None):
        self.texts = texts
        self.meanwhile = meanwhile

    async def list_app_infos(self, _app_id: str) -> list[dict]:
        return []

    async def list_main_versions(self, _app_id: str) -> list[dict]:
        return [VERSION]

    async def list_version_localizations(self, _version_id: str) -> list[dict]:
        answer = [
            {"id": f"loc-{locale}", "attributes": {"locale": locale, "description": text}}
            for locale, text in self.texts.items()
        ]
        if self.meanwhile:
            await self.meanwhile()
        return answer

    async def update_version_localization(self, *_args, **_kwargs) -> dict:
        return {}

    async def create_version_localization(self, _parent_id: str, locale: str, _attrs: dict) -> dict:
        return {"id": f"loc-{locale}"}


async def _sync(app_id: int, apple: _Apple) -> None:
    async with async_session_factory() as session:
        app = await session.get(App, app_id)
        await MetadataSnapshotService(apple, session).sync_app(app)
        await session.commit()


async def _texts(app_id: int) -> dict[str, str | None]:
    async with async_session_factory() as session:
        rows = await session.scalars(
            select(AppMetadataLocalization).where(AppMetadataLocalization.app_id == app_id)
        )
        return {row.locale: row.description for row in rows}


async def _save_rest(app_id: int, user_id: int, locale: str) -> None:
    async with async_session_factory() as session:
        await metadata_routes.update_locale(
            app_id=app_id, kind="version", locale=locale, body=LocaleUpsertIn(description=NEW),
            current_user={"user_id": str(user_id)}, session=session,
        )


async def _save_mcp(app_id: int, _user_id: int, locale: str) -> None:
    tool = await mcp.get_tool("metadata_update_locale")
    await tool.fn(app_id=app_id, kind="version", locale=locale, fields={"description": NEW})


async def _save_bulk(app_id: int, _user_id: int, locale: str) -> None:
    async with async_session_factory() as session:
        app = await session.get(App, app_id)
        await BulkMetadataService(_Apple({}), session).apply(
            app, "description", NEW, [locale], create_missing=True,
        )


@pytest.fixture
def seeded(monkeypatch):
    async def client(_app, _session):
        return _StubClient()

    async def go() -> tuple[int, int]:
        app_id, _, user_id = await _seed_iap_fixture()
        monkeypatch.setattr(
            mcp_context, "get_access_token",
            lambda: SimpleNamespace(claims={"user_id": str(user_id)}),
        )
        await _sync(app_id, _Apple({"en-US": OLD, "de-DE": OLD, "fr-FR": OLD}))
        return app_id, user_id

    for module in (metadata_routes, mcp_metadata):
        monkeypatch.setattr(module, "_get_asc_client_for_app", client)
        monkeypatch.setattr(module, "ASCMetadataService", lambda _client: _Apple({}))
    return go


@pytest.mark.parametrize("save", [_save_rest, _save_mcp, _save_bulk], ids=["rest", "mcp", "bulk"])
def test_a_text_saved_during_a_sync_is_kept(seeded, save):
    async def go():
        app_id, user_id = await seeded()
        answer = {"en-US": OLD, "de-DE": FRESH}
        await _sync(app_id, _Apple(answer, lambda: save(app_id, user_id, "en-US")))
        during = await _texts(app_id)
        await _sync(app_id, _Apple({"en-US": FRESH}))
        return during, await _texts(app_id)

    during, after = run_async(go())
    assert during == {"en-US": NEW, "de-DE": FRESH}
    assert after == {"en-US": FRESH}


def test_a_locale_added_during_a_sync_is_kept(seeded):
    async def go():
        app_id, user_id = await seeded()
        await _sync(app_id, _Apple({"en-US": OLD}, lambda: _save_bulk(app_id, user_id, "es-ES")))
        return await _texts(app_id)

    assert run_async(go()) == {"en-US": OLD, "es-ES": NEW}


def test_a_sync_that_ends_last_does_not_undo_a_later_one(seeded):
    async def go():
        app_id, _ = await seeded()
        await _sync(app_id, _Apple({"en-US": OLD}, lambda: _sync(app_id, _Apple({"en-US": FRESH}))))
        return await _texts(app_id)

    assert run_async(go()) == {"en-US": FRESH}


def test_a_later_sync_replaces_what_an_earlier_one_stored_meanwhile(seeded):
    async def go():
        app_id, _ = await seeded()
        later_has_read, earlier_is_done = asyncio.Event(), asyncio.Event()

        async def wait_for_earlier() -> None:
            later_has_read.set()
            await earlier_is_done.wait()

        async def start_later() -> None:
            tasks.append(asyncio.create_task(_sync(app_id, _Apple({"en-US": FRESH}, wait_for_earlier))))
            await later_has_read.wait()

        tasks: list[asyncio.Task[None]] = []
        await _sync(app_id, _Apple({"en-US": OLD}, start_later))
        earlier_is_done.set()
        await tasks[0]
        return await _texts(app_id)

    assert run_async(go()) == {"en-US": FRESH}


def test_a_row_stamped_in_the_future_is_still_synced(seeded):
    async def go():
        app_id, _ = await seeded()
        async with async_session_factory() as session:
            await session.execute(
                update(AppMetadataLocalization)
                .where(AppMetadataLocalization.app_id == app_id)
                .values(synced_at=datetime.now(timezone.utc) + timedelta(days=1))
            )
            await session.commit()
        await _sync(app_id, _Apple({"en-US": FRESH}))
        return await _texts(app_id)

    assert run_async(go()) == {"en-US": FRESH}


def test_a_new_version_replaces_a_text_saved_to_the_previous_one(seeded, monkeypatch):
    async def go():
        app_id, user_id = await seeded()
        monkeypatch.setitem(VERSION, "id", "v2")
        await _sync(app_id, _Apple({"en-US": FRESH}, lambda: _save_rest(app_id, user_id, "en-US")))
        async with async_session_factory() as session:
            state = await session.scalar(select(AppMetadataState).where(AppMetadataState.app_id == app_id))
        return await _texts(app_id), state.editable_version_id

    assert run_async(go()) == ({"en-US": FRESH}, "v2")
