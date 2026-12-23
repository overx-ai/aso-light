from sqlalchemy import ColumnElement, Table, delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession


async def delete_with_dependents(
    session: AsyncSession, table: Table, where: ColumnElement[bool],
) -> None:
    """Delete rows and everything that points at them, without relying on database rules.

    SQLite runs with foreign keys off, so its ``ON DELETE`` rules do nothing and it can give a
    deleted row's id to a new row, which would then inherit whatever still points at that id.
    """
    for child in table.metadata.tables.values():
        for fk in child.foreign_keys:
            if fk.column.table is not table:
                continue
            points_here = fk.parent.in_(select(fk.column).where(where))
            if fk.ondelete == "SET NULL":
                await session.execute(
                    update(child).where(points_here).values({fk.parent: None})
                )
            else:
                await delete_with_dependents(session, child, points_here)
    await session.execute(delete(table).where(where))
