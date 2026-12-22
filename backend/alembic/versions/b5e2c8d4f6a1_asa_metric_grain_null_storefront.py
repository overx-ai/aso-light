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
    # The highest id is the latest sync, so it holds Apple's most recent figures.
    op.execute(
        "DELETE FROM asa_metric_daily WHERE id NOT IN ("
        " SELECT MAX(id) FROM asa_metric_daily"
        " GROUP BY dim_kind, dim_id, date, coalesce(storefront, ''))"
    )
    with op.batch_alter_table(_TABLE) as batch_op:
        batch_op.drop_constraint(_GRAIN, type_='unique')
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
