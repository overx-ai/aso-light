"""asa_negative_keywords: one row per scope and Apple id (bug 127)

Revision ID: e3b7d1f9a2c6
Revises: d8a1f3c5b7e9
Create Date: 2026-12-23 15:00:00

"""
from typing import Sequence, Union

from alembic import op


revision: str = 'e3b7d1f9a2c6'
down_revision: Union[str, None] = 'd8a1f3c5b7e9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = 'asa_negative_keywords'
_INDEXES = {
    'uq_asa_negative_campaign': ['campaign_id', 'asa_negative_keyword_id'],
    'uq_asa_negative_ad_group': ['ad_group_id', 'asa_negative_keyword_id'],
}


def upgrade() -> None:
    op.execute(
        "DELETE FROM asa_negative_keywords WHERE id IN ("
        " SELECT id FROM ("
        "  SELECT id, row_number() OVER ("
        "   PARTITION BY campaign_id, ad_group_id, asa_negative_keyword_id ORDER BY id DESC"
        "  ) AS recency FROM asa_negative_keywords"
        " ) AS ranked WHERE recency > 1)"
    )
    for name, columns in _INDEXES.items():
        op.create_index(name, _TABLE, columns, unique=True)


def downgrade() -> None:
    for name in _INDEXES:
        op.drop_index(name, table_name=_TABLE)
