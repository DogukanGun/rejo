"""chain_intents.slippage_bps: per-intent slippage (a refund test uses 1 bp)

Revision ID: 0031
Revises: 0030
"""
from alembic import op
import sqlalchemy as sa

revision = '0031'
down_revision = '0030'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('chain_intents', sa.Column('slippage_bps', sa.Integer()))


def downgrade() -> None:
    op.drop_column('chain_intents', 'slippage_bps')
