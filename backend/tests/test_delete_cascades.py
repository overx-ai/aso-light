"""Bug 046: SQLite refuses what PostgreSQL refuses, so a missing cascade shows in the tests."""

from __future__ import annotations

import sqlite3
from contextlib import closing

import pytest
from alembic import command
from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError

import app.models  # noqa: F401
from app.db.base import Base
from app.db.bootstrap import _alembic_config
from app.db.session import async_session_factory
from app.models.app import App
from app.models.price_version import PriceVersion
from tests._async_harness import run_async
from tests.test_pricing_fixes import _seed_iap_fixture


def test_an_app_with_a_price_version_cannot_be_deleted_alone():
    async def go():
        app_id, iap_id, user_id = await _seed_iap_fixture()
        async with async_session_factory() as session:
            session.add(PriceVersion(
                user_id=user_id, app_id=app_id, product_kind="iap", product_ref_id=iap_id,
                product_id="coins", version=1, source="apply", items=[],
            ))
            await session.commit()
            with pytest.raises(IntegrityError):
                await session.execute(delete(App).where(App.id == app_id))

    run_async(go())


def test_models_and_migrations_agree_on_every_foreign_key(tmp_path):
    path = tmp_path / "migrated.db"
    command.upgrade(_alembic_config(f"sqlite+aiosqlite:///{path}"), "head")

    models = {
        (table.name, fk.parent.name, fk.column.table.name, fk.ondelete or "NO ACTION")
        for table in Base.metadata.tables.values() for fk in table.foreign_keys
    }
    with closing(sqlite3.connect(path)) as db:
        migrated = {
            (table, row[3], row[2], row[6])
            for table in Base.metadata.tables
            for row in db.execute(f'PRAGMA foreign_key_list("{table}")')
        }
    assert migrated == models
