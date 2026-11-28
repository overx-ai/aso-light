"""Record the SQL an engine issues, for tests that bound what a code path loads."""
from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine


class QueryLog:
    def __init__(self) -> None:
        self.statements: list[str] = []

    def touching(self, *tables: str) -> list[str]:
        pattern = re.compile(r"\b(" + "|".join(map(re.escape, tables)) + r")\b")
        return [s for s in self.statements if pattern.search(s)]


@contextmanager
def capture_sql(engine: AsyncEngine) -> Iterator[QueryLog]:
    log = QueryLog()

    def _record(conn, cursor, statement, parameters, context, executemany) -> None:
        log.statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", _record)
    try:
        yield log
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", _record)
