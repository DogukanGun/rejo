"""prospects.holdings: the firm's disclosed holdings (for its supply map on the personal page)

Revision ID: 0026
Revises: 0025
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0026'
down_revision = '0025'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('prospects', sa.Column('holdings', postgresql.JSONB(), server_default='[]', nullable=False))
    op.add_column('prospects', sa.Column('holdings_basis', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('prospects', 'holdings_basis')
    op.drop_column('prospects', 'holdings')
