"""app_metadata_state: forget the stored version until the next sync (bug 094)

The stored version can be the Mac version of an app that is also on the iPhone, and nothing in
the database says which apps are affected. Until its next metadata sync an app keeps its texts
readable, but only the fields of the app itself can be edited.

Revision ID: c4f7a9d2e6b8
Revises: b5e2c8d4f6a1
Create Date: 2026-12-23 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'c4f7a9d2e6b8'
down_revision: Union[str, None] = 'b5e2c8d4f6a1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_STATE = sa.table(
    'app_metadata_state',
    sa.column('editable_version_id', sa.String),
    sa.column('editable_version_state', sa.String),
    sa.column('editable_fields_json', sa.JSON),
)


def upgrade() -> None:
    op.execute(_STATE.update().values(
        editable_version_id=None,
        editable_version_state=None,
        editable_fields_json=['name', 'subtitle', 'privacy_policy_url'],
    ))


def downgrade() -> None:
    """The next sync fills the state again."""
