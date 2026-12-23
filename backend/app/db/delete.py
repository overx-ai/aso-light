from sqlalchemy import ColumnElement, Table, delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession


async def delete_with_dependents(
    session: AsyncSession, table: Table, where: ColumnElement[bool],
) -> None:
    """Delete rows and everything that points at them.

    Many foreign keys have no ``ON DELETE`` rule, so the database alone would refuse.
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
