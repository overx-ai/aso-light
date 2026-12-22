"""asa_metric_daily: one row per grain when storefront is NULL

Revision ID: b5e2c8d4f6a1
Revises: a7d3e9b1c5f4
Create Date: 2026-12-22 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'b5e2c8d4f6a1'
down_revision: Union[str, None] = 'a7d3e9b1c5f4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = 'asa_metric_daily'
_GRAIN = 'uq_asa_metric_daily_grain'


def upgrade() -> None:
    # Dropped before the dedupe: on PostgreSQL this locks the table, so a sync still running on the
    # old release cannot commit new duplicates between the DELETE and the unique index.
    with op.batch_alter_table(_TABLE) as batch_op:
        batch_op.drop_constraint(_GRAIN, type_='unique')
    # The highest id is the latest sync, so it holds Apple's most recent figures. Not a NOT IN:
    # PostgreSQL goes quadratic on it once the id list outgrows work_mem.
    op.execute(
        "DELETE FROM asa_metric_daily WHERE id IN ("
        " SELECT id FROM ("
        "  SELECT id, row_number() OVER ("
        "   PARTITION BY dim_kind, dim_id, date, coalesce(storefront, '') ORDER BY id DESC"
        "  ) AS recency FROM asa_metric_daily"
        " ) AS ranked WHERE recency > 1)"
    )
    op.create_index(
        _GRAIN,
        _TABLE,
        ['dim_kind', 'dim_id', 'date', sa.text("coalesce(storefront, '')")],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(_GRAIN, table_name=_TABLE)
    with op.batch_alter_table(_TABLE) as batch_op:
        batch_op.create_unique_constraint(
            _GRAIN, ['dim_kind', 'dim_id', 'date', 'storefront']
        )
