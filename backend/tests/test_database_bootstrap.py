from __future__ import annotations

import asyncio
import sqlite3
import uuid
from argparse import Namespace
from contextlib import closing
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.util.exc import CommandError
import pytest
from sqlalchemy import func, inspect, make_url, select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.data.territories import TERRITORIES
from app.db.bootstrap import _alembic_config
from app.db.migration_guard import KEPT_VERSIONS
from app.models.metadata import AppMetadataLocalization, AppMetadataState
from app.models.territory import Territory
from tests import _TEST_DB_DIR


def _temp_database_url(prefix: str) -> tuple[Path, str]:
    # A folder that is deleted with the process: a migration leaves copies beside its database.
    db_path = _TEST_DB_DIR / f"{prefix}-{uuid.uuid4().hex}.db"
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


OLD_VERSION = "d8a1f3c5b7e9"


def _database_with_a_user(version: str) -> tuple[Path, Config]:
    db_path, database_url = _temp_database_url("aso-light-backup")
    config = _alembic_config(database_url)
    command.upgrade(config, version)
    with sqlite3.connect(db_path) as db:
        db.execute("INSERT INTO users (email, password_hash, name) VALUES ('a@b.c', 'x', 'A')")
    db.close()
    return db_path, config


def _copies(db_path: Path) -> list[Path]:
    return sorted(db_path.parent.glob(f"{db_path.name}.before-migration-*"))


def _users(db_path: Path) -> int:
    db = sqlite3.connect(db_path)
    try:
        return db.execute("SELECT count(*) FROM users").fetchone()[0]
    finally:
        db.close()


def test_an_older_database_is_copied_before_the_upgrade_and_a_current_one_is_not():
    db_path, config = _database_with_a_user(OLD_VERSION)
    assert _copies(db_path) == []

    command.upgrade(config, "head")
    command.upgrade(config, "head")
    command.current(config)

    [copy] = _copies(db_path)
    assert OLD_VERSION in copy.name
    assert copy.stat().st_mode & 0o077 == 0
    db = sqlite3.connect(copy)
    assert db.execute("SELECT version_num FROM alembic_version").fetchone() == (OLD_VERSION,)
    db.close()
    assert _users(copy) == 1


def test_only_its_own_oldest_copies_are_removed():
    db_path, config = _database_with_a_user("head")
    mine = db_path.with_name(f"{db_path.name}.bak-20200101")
    also_mine = db_path.with_name(f"{db_path.name}.before-migration-my-own-copy")
    for path in (mine, also_mine):
        path.write_text("kept")

    for version in (OLD_VERSION, "head", OLD_VERSION, "head"):
        command.downgrade(config, version) if version == OLD_VERSION else command.upgrade(config, version)

    assert mine.exists() and also_mine.exists()
    assert len(_copies(db_path)) == KEPT_VERSIONS + 1


def test_a_migration_that_keeps_failing_does_not_push_out_the_first_copy():
    db_path, config = _database_with_a_user(OLD_VERSION)
    with closing(sqlite3.connect(db_path)) as db:
        db.execute("CREATE INDEX uq_asa_negative_campaign ON users (name)")

    copies = []
    for _ in range(KEPT_VERSIONS + 2):
        with pytest.raises(OperationalError, match="already exists"):
            command.upgrade(config, "head")
        copies.append(_copies(db_path)[-1])

    assert _copies(db_path) == [copies[0], copies[-1]]


def test_a_database_given_as_a_uri_is_copied():
    db_path, _ = _database_with_a_user(OLD_VERSION)

    command.upgrade(_alembic_config(f"sqlite+aiosqlite:///file:{db_path}?uri=true"), "head")

    assert len(_copies(db_path)) == 1


def test_going_back_to_an_empty_database_is_refused_while_it_holds_an_account():
    db_path, config = _database_with_a_user("head")

    with pytest.raises(CommandError, match="drop-everything"):
        command.downgrade(config, "base")
    assert _users(db_path) == 1

    config.cmd_opts = Namespace(x=["drop-everything=yes"])
    command.downgrade(config, "base")
    db = sqlite3.connect(db_path)
    assert db.execute("SELECT name FROM sqlite_master WHERE name = 'users'").fetchone() is None
    db.close()
    [copy] = _copies(db_path)
    assert _users(copy) == 1


def test_the_default_database_does_not_depend_on_the_start_folder():
    path = make_url(Settings.model_fields["DATABASE_URL"].default).database
    assert Path(path) == Path(__file__).resolve().parents[1] / "aso_light.db"
