"""competitor_rankings: rivals' ranks from the same search as ours (spec 034)

Revision ID: d8a1f3c5b7e9
Revises: c4f7a9d2e6b8
Create Date: 2026-12-23 14:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'd8a1f3c5b7e9'
down_revision: Union[str, None] = 'c4f7a9d2e6b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'competitor_rankings',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('tracking_id', sa.Integer(), nullable=False),
        sa.Column('competitor_id', sa.Integer(), nullable=False),
        sa.Column('territory_id', sa.Integer(), nullable=False),
        sa.Column('rank', sa.Integer(), nullable=True),
        sa.Column(
            'recorded_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False,
        ),
        sa.ForeignKeyConstraint(['tracking_id'], ['keyword_trackings.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['competitor_id'], ['competitor_apps.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['territory_id'], ['territories.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        op.f('ix_competitor_rankings_tracking_id'), 'competitor_rankings', ['tracking_id'],
    )
    op.create_index(
        op.f('ix_competitor_rankings_competitor_id'), 'competitor_rankings', ['competitor_id'],
    )


def downgrade() -> None:
    op.drop_table('competitor_rankings')
