"""clone_operations.swap_revenuecat + new_name

Revision ID: f1a2c3d4e5b6
Revises: e7c1a3b5d9f2
Create Date: 2026-11-29 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f1a2c3d4e5b6'
down_revision: Union[str, None] = 'e7c1a3b5d9f2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('clone_operations') as batch_op:
        batch_op.add_column(sa.Column('swap_revenuecat', sa.Boolean(), nullable=True))
        batch_op.add_column(sa.Column('new_name', sa.String(length=64), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('clone_operations') as batch_op:
        batch_op.drop_column('new_name')
        batch_op.drop_column('swap_revenuecat')
