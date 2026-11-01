"""chain_intents: pay from any chain (origin chain, token, refund address) and a timeline of the intent's lifecycle

Revision ID: 0030
Revises: 0029
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

revision = '0030'
down_revision = '0029'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('chain_intents', sa.Column('origin_chain', sa.Text(), server_default='sol', nullable=False))
    op.add_column('chain_intents', sa.Column('origin_symbol', sa.Text()))
    op.add_column('chain_intents', sa.Column('origin_contract', sa.Text()))
    op.add_column('chain_intents', sa.Column('origin_decimals', sa.Integer()))
    op.add_column('chain_intents', sa.Column('refund_to', sa.Text()))
    op.add_column('chain_intents', sa.Column('timeline', pg.JSONB(), server_default='[]', nullable=False))


def downgrade() -> None:
    for c in ('timeline', 'refund_to', 'origin_decimals', 'origin_contract', 'origin_symbol', 'origin_chain'):
        op.drop_column('chain_intents', c)
