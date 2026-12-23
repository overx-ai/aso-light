"""What has to hold before Alembic changes a database; called from ``alembic/env.py``."""

from __future__ import annotations

import logging
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.util.exc import CommandError
from sqlalchemy import Connection, inspect, text

# A child of "alembic": env.py's fileConfig silences every logger that alembic.ini does not name.
logger = logging.getLogger("alembic.backup")

KEPT_VERSIONS = 3
DROP_FLAG = "drop-everything"
_COPY_SUFFIX = ".before-migration-"
_COPY_STAMP = re.compile(r"\d{8}T\d{12}Z-\w+")


def guard_migration(connection: Connection, target: str | tuple[str, ...] | None, flags: dict[str, str]) -> None:
    """``target`` is the version to go to, ``None`` the state before the first one."""
    # An open transaction would make Alembic leave the commit to us, and its changes would be lost.
    with connection.begin():
        tables = inspect(connection).get_table_names()
        current = MigrationContext.configure(connection).get_current_heads()
        accounts = connection.scalar(text("SELECT count(*) FROM users")) if "users" in tables else 0
        # Asked from SQLite, because the URL may be a "file:" URI. Empty for a database in memory.
        sqlite = connection.dialect.name == "sqlite"
        file = connection.exec_driver_sql("PRAGMA database_list").first().file if sqlite else ""
    if not tables or current == (target if isinstance(target, tuple) else (target,)):
        return
    if target is None and accounts and flags.get(DROP_FLAG) != "yes":
        raise CommandError(
            "Refused: this drops every table, and the database holds accounts. "
            f"If you mean it: alembic -x {DROP_FLAG}=yes downgrade base"
        )
    if file:
        _copy(Path(file), "_".join(current) or "unversioned")


def _copy(database: Path, version: str) -> None:
    prefix = database.name + _COPY_SUFFIX
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    copy = database.with_name(f"{prefix}{stamp}-{version}")
    unfinished = copy.with_name(f"{copy.name}.unfinished")
    # It holds accounts and encrypted keys, so only the owner may read it.
    unfinished.touch(mode=0o600)
    try:
        with closing(sqlite3.connect(database)) as source, closing(sqlite3.connect(unfinished)) as target:
            source.backup(target)
        unfinished.rename(copy)
    finally:
        unfinished.unlink(missing_ok=True)
    logger.info("Copied the database before the migration: %s", copy)

    own = sorted(
        path for path in database.parent.iterdir()
        if path.name.startswith(prefix) and _COPY_STAMP.fullmatch(path.name.removeprefix(prefix))
    )
    # A migration that fails is tried again at every start: its later copies may be half migrated,
    # so they must not push out the first one.
    first_of_version = [next(paths) for _, paths in groupby(own, key=lambda path: path.name.rpartition("-")[2])]
    for old in set(own) - {*first_of_version[-KEPT_VERSIONS:], copy}:
        old.unlink(missing_ok=True)  # Another process may be migrating too.
