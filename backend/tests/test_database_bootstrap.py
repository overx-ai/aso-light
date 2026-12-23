from __future__ import annotations

import asyncio
import tempfile
import uuid
from pathlib import Path

from alembic import command
import pytest
from sqlalchemy import func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.data.territories import TERRITORIES
from app.models.metadata import AppMetadataLocalization, AppMetadataState
from app.models.territory import Territory


def _temp_database_url(prefix: str) -> tuple[Path, str]:
    db_path = Path(tempfile.gettempdir()) / f"{prefix}-{uuid.uuid4().hex}.db"
    return db_path, f"sqlite+aiosqlite:///{db_path}"


def test_bootstrap_database_runs_migrations_and_seeds_territories():
    from app.db.bootstrap import bootstrap_database

    async def go() -> tuple[set[str], int]:
        db_path, database_url = _temp_database_url("aso-light-bootstrap")
        engine = create_async_engine(database_url)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)

        try:
            await bootstrap_database(
                database_url=database_url,
                session_factory=session_factory,
            )

            async with engine.connect() as conn:
                table_names = await conn.run_sync(
                    lambda sync_conn: set(inspect(sync_conn).get_table_names()),
                )

            async with session_factory() as session:
                territory_count = await session.scalar(
                    select(func.count()).select_from(Territory),
                )

            return table_names, territory_count or 0
        finally:
            await engine.dispose()
            if db_path.exists():
                db_path.unlink()

    table_names, territory_count = asyncio.run(go())

    assert "alembic_version" in table_names
    assert "territories" in table_names
    assert territory_count == len(TERRITORIES)


def test_run_migrations_adds_personal_access_tokens_for_legacy_head():
    from app.db.bootstrap import _alembic_config, run_migrations

    async def go() -> tuple[set[str], set[str]]:
        db_path, database_url = _temp_database_url("aso-light-pat-migration")
        engine = create_async_engine(database_url)

        try:
            await asyncio.to_thread(
                command.upgrade,
                _alembic_config(database_url),
                "858cfcb132f1",
            )

            async with engine.connect() as conn:
                legacy_tables = await conn.run_sync(
                    lambda sync_conn: set(inspect(sync_conn).get_table_names()),
                )

            await run_migrations(database_url=database_url)

            async with engine.connect() as conn:
                head_tables = await conn.run_sync(
                    lambda sync_conn: set(inspect(sync_conn).get_table_names()),
                )

            return legacy_tables, head_tables
        finally:
            await engine.dispose()
            if db_path.exists():
                db_path.unlink()

    legacy_tables, head_tables = asyncio.run(go())

    assert "personal_access_tokens" not in legacy_tables
    assert "personal_access_tokens" in head_tables


def test_metric_grain_migration_keeps_the_newest_of_each_null_storefront_grain():
    from app.db.bootstrap import _alembic_config

    insert_metric = text(
        "INSERT INTO asa_metric_daily"
        " (id, dim_kind, dim_id, app_adam_id, date, storefront, impressions, spend_currency)"
        " VALUES (:id, 'CAMPAIGN', :dim_id, '999', '2026-08-01', :storefront, :id, 'USD')"
    )
    seeded = [
        (1, 1, None),
        (2, 1, None),
        (3, 1, None),
        (4, 1, "USA"),
        (5, 1, "DEU"),
        (6, 2, None),
    ]

    async def go() -> tuple[list[int], list[int]]:
        db_path, database_url = _temp_database_url("aso-light-metric-grain")
        engine = create_async_engine(database_url)
        config = _alembic_config(database_url)

        async def insert(row_id: int, dim_id: int, storefront: str | None) -> None:
            async with engine.begin() as conn:
                await conn.execute(
                    insert_metric,
                    {"id": row_id, "dim_id": dim_id, "storefront": storefront},
                )

        async def ids() -> list[int]:
            async with engine.connect() as conn:
                rows = await conn.execute(text("SELECT id FROM asa_metric_daily ORDER BY id"))
                return list(rows.scalars())

        try:
            await asyncio.to_thread(command.upgrade, config, "a7d3e9b1c5f4")
            for row in seeded:
                await insert(*row)

            await asyncio.to_thread(command.upgrade, config, "head")
            upgraded = await ids()
            for storefront in (None, "USA"):
                with pytest.raises(IntegrityError):
                    await insert(7, 1, storefront)

            await asyncio.to_thread(command.downgrade, config, "a7d3e9b1c5f4")
            await insert(7, 1, None)
            with pytest.raises(IntegrityError):
                await insert(8, 1, "USA")
            return upgraded, await ids()
        finally:
            await engine.dispose()
            if db_path.exists():
                db_path.unlink()

    upgraded, downgraded = asyncio.run(go())

    assert upgraded == [3, 4, 5, 6]
    assert downgraded == [3, 4, 5, 6, 7]


def test_stored_versions_are_forgotten_and_the_texts_stay():
    from app.db.bootstrap import _alembic_config

    async def go() -> tuple:
        db_path, database_url = _temp_database_url("aso-light-stored-version")
        engine = create_async_engine(database_url)
        config = _alembic_config(database_url)
        try:
            await asyncio.to_thread(command.upgrade, config, "b5e2c8d4f6a1")
            async with engine.begin() as conn:
                await conn.execute(text(
                    "INSERT INTO app_metadata_state (app_id, editable_version_id,"
                    " editable_version_state, app_info_id, editable_fields_json)"
                    " VALUES (1, 'mac', 'PREPARE_FOR_SUBMISSION', 'info', '[\"keywords\"]')"
                ))
                await conn.execute(text(
                    "INSERT INTO app_metadata_localizations"
                    " (app_id, kind, asc_localization_id, asc_parent_id, locale, keywords)"
                    " VALUES (1, 'version', 'loc', 'mac', 'en-US', 'a,b')"
                ))
            await asyncio.to_thread(command.upgrade, config, "head")
            async with async_sessionmaker(engine)() as session:
                state = (await session.scalars(select(AppMetadataState))).one()
                keywords = await session.scalar(select(AppMetadataLocalization.keywords))
                return (
                    state.editable_version_id, state.editable_version_state, state.app_info_id,
                    state.editable_fields_json, keywords,
                )
        finally:
            await engine.dispose()
            if db_path.exists():
                db_path.unlink()

    assert asyncio.run(go()) == (
        None, None, "info", ["name", "subtitle", "privacy_policy_url"], "a,b",
    )


def test_duplicate_negative_keywords_collapse_to_the_newest():
    from app.db.bootstrap import _alembic_config

    async def go() -> list[int]:
        db_path, database_url = _temp_database_url("aso-light-negatives")
        engine = create_async_engine(database_url)
        config = _alembic_config(database_url)

        async def insert(campaign_id: int | None, ad_group_id: int | None, apple_id: int) -> None:
            async with engine.begin() as conn:
                await conn.execute(
                    text(
                        "INSERT INTO asa_negative_keywords"
                        " (campaign_id, ad_group_id, asa_negative_keyword_id, text, match_type)"
                        " VALUES (:campaign_id, :ad_group_id, :apple_id, 'a', 'EXACT')"
                    ),
                    {"campaign_id": campaign_id, "ad_group_id": ad_group_id, "apple_id": apple_id},
                )

        try:
            await asyncio.to_thread(command.upgrade, config, "d8a1f3c5b7e9")
            for row in [(1, None, 7), (1, None, 7), (2, None, 7), (None, 1, 7), (None, 1, 7), (None, 1, 8)]:
                await insert(*row)
            await asyncio.to_thread(command.upgrade, config, "head")
            for row in [(1, None, 7), (None, 1, 7)]:
                with pytest.raises(IntegrityError):
                    await insert(*row)
            async with engine.connect() as conn:
                kept = await conn.scalars(text("SELECT id FROM asa_negative_keywords ORDER BY id"))
            await asyncio.to_thread(command.downgrade, config, "d8a1f3c5b7e9")
            await insert(1, None, 7)
            return list(kept)
        finally:
            await engine.dispose()
            if db_path.exists():
                db_path.unlink()

    assert asyncio.run(go()) == [2, 3, 5, 6]


def test_bootstrap_database_rejects_database_url_override_without_session_factory():
    from app.db.bootstrap import bootstrap_database

    async def go() -> None:
        db_path, database_url = _temp_database_url("aso-light-bootstrap-target")

        try:
            with pytest.raises(
                ValueError,
                match="database_url and session_factory",
            ):
                await bootstrap_database(database_url=database_url)
        finally:
            if db_path.exists():
                db_path.unlink()

    asyncio.run(go())


def test_bootstrap_database_rejects_session_factory_override_without_database_url():
    from app.db.bootstrap import bootstrap_database

    async def go() -> None:
        db_path, database_url = _temp_database_url("aso-light-bootstrap-target")
        engine = create_async_engine(database_url)
        session_factory = async_sessionmaker(engine, expire_on_commit=False)

        try:
            with pytest.raises(
                ValueError,
                match="database_url and session_factory",
            ):
                await bootstrap_database(session_factory=session_factory)
        finally:
            await engine.dispose()
            if db_path.exists():
                db_path.unlink()

    asyncio.run(go())
