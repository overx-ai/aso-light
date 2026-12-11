"""Google Play credentials, change log, and Play apps in the apps table

Revision ID: a7d3e9b1c5f4
Revises: f1a2c3d4e5b6
Create Date: 2026-12-11 22:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'a7d3e9b1c5f4'
down_revision: Union[str, None] = 'f1a2c3d4e5b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)
        for name in ('created_at', 'updated_at')
    ]


def upgrade() -> None:
    op.create_table(
        'play_credentials',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('client_email', sa.String(length=320), nullable=False),
        sa.Column('private_key_id', sa.String(length=255), nullable=False),
        sa.Column('private_key_encrypted', sa.Text(), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_play_credentials_user_id', 'play_credentials', ['user_id'])

    with op.batch_alter_table('apps') as batch_op:
        batch_op.add_column(sa.Column('play_credential_id', sa.Integer(), nullable=True))
        batch_op.alter_column('credential_id', existing_type=sa.Integer(), nullable=True)
        batch_op.alter_column('asc_app_id', existing_type=sa.String(length=255), nullable=True)
        batch_op.create_foreign_key(
            'fk_apps_play_credential_id', 'play_credentials', ['play_credential_id'], ['id'],
        )
        batch_op.create_index('ix_apps_play_credential_id', ['play_credential_id'])
        batch_op.create_check_constraint(
            'ck_apps_one_store', '(credential_id IS NULL) <> (play_credential_id IS NULL)',
        )
        batch_op.create_unique_constraint(
            'uq_apps_play_credential_bundle', ['play_credential_id', 'bundle_id'],
        )

    op.create_table(
        'play_changes',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('app_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('target', sa.String(length=255), nullable=False),
        sa.Column('before', sa.JSON(), nullable=False),
        sa.Column('after', sa.JSON(), nullable=False),
        sa.Column('result', sa.JSON(), nullable=True),
        *_timestamps(),
        sa.ForeignKeyConstraint(['user_id'], ['users.id']),
        sa.ForeignKeyConstraint(['app_id'], ['apps.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_play_changes_user_id', 'play_changes', ['user_id'])
    op.create_index('ix_play_changes_app_id', 'play_changes', ['app_id'])


def downgrade() -> None:
    op.drop_table('play_changes')
    # Play rows have no Apple credential, so NOT NULL cannot return while they exist.
    op.execute(sa.text(
        'DELETE FROM metadata_translation_cache WHERE app_id IN '
        '(SELECT id FROM apps WHERE play_credential_id IS NOT NULL)'
    ))
    op.execute(sa.text('DELETE FROM apps WHERE play_credential_id IS NOT NULL'))
    with op.batch_alter_table('apps') as batch_op:
        batch_op.drop_constraint('uq_apps_play_credential_bundle', type_='unique')
        batch_op.drop_constraint('ck_apps_one_store', type_='check')
        batch_op.drop_index('ix_apps_play_credential_id')
        batch_op.drop_constraint('fk_apps_play_credential_id', type_='foreignkey')
        batch_op.drop_column('play_credential_id')
        batch_op.alter_column('asc_app_id', existing_type=sa.String(length=255), nullable=False)
        batch_op.alter_column('credential_id', existing_type=sa.Integer(), nullable=False)
    op.drop_table('play_credentials')
