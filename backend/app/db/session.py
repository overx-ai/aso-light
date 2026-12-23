from collections.abc import AsyncGenerator

from fastapi import Depends
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=False,
    future=True,
)

if engine.dialect.name == "sqlite":

    # Migrations have their own engine and stay without it: rebuilding a table there drops the
    # old one, which would delete every row that points at it.
    @event.listens_for(engine.sync_engine, "connect")
    def _enforce_foreign_keys(connection, _record) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# FastAPI's default scope runs the commit after the response is sent and after background tasks:
# a failed commit would look like success, and the next request might not see the change yet.
DbSession = Depends(get_session, scope="function")
