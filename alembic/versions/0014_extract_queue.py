"""extraction queue: when an item was extracted, and a headline signature for same-story dedup

Revision ID: 0014
Revises: 0013
"""
from alembic import op
import sqlalchemy as sa

revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('items', sa.Column('extracted_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('items', sa.Column('story', sa.Text(), nullable=True))
    op.create_index('ix_items_extracted_at', 'items', ['extracted_at'])
    op.create_index('ix_items_story', 'items', ['story'])


def downgrade() -> None:
    op.drop_index('ix_items_story', table_name='items')
    op.drop_index('ix_items_extracted_at', table_name='items')
    op.drop_column('items', 'story')
    op.drop_column('items', 'extracted_at')
