"""add active flag and resume events

Revision ID: 0a1b2c3d4e5f
Revises: cc8ceeaa567a
Create Date: 2026-05-25 03:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import sqlite

# revision identifiers, used by Alembic.
revision: str = '0a1b2c3d4e5f'
down_revision: Union[str, Sequence[str], None] = 'cc8ceeaa567a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('resumes', sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_table(
        'resume_events',
        sa.Column('id', sa.String(), nullable=False),
        sa.Column('resume_id', sa.String(), nullable=False),
        sa.Column('event_type', sa.String(), nullable=False),
        sa.Column('message', sa.Text(), nullable=True),
        sa.Column('payload', sqlite.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['resume_id'], ['resumes.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_resume_events_resume_id'), 'resume_events', ['resume_id'], unique=False)
    op.create_index(op.f('ix_resume_events_created_at'), 'resume_events', ['created_at'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_resume_events_created_at'), table_name='resume_events')
    op.drop_index(op.f('ix_resume_events_resume_id'), table_name='resume_events')
    op.drop_table('resume_events')
    op.drop_column('resumes', 'is_active')
