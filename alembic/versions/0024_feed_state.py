"""feed state on sources: conditional-GET validators, adaptive cadence, WebSub

Revision ID: 0024
Revises: 0023
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0024'
down_revision = '0023'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('sources', sa.Column('feed_state', postgresql.JSONB(), server_default='{}', nullable=False))
    op.add_column('sources', sa.Column('poll_seconds', sa.Integer(), nullable=True))
    op.add_column('sources', sa.Column('next_fetch_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('sources', sa.Column('misses', sa.Integer(), server_default='0', nullable=False))
    op.create_index('ix_sources_next_fetch_at', 'sources', ['next_fetch_at'])


def downgrade() -> None:
    op.drop_index('ix_sources_next_fetch_at', table_name='sources')
    for c in ('misses', 'next_fetch_at', 'poll_seconds', 'feed_state'):
        op.drop_column('sources', c)
