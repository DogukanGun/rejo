"""chain: multi-chain nodes (chain, coin id, category, TVL), each linked to an entity; strategies linked to a thesis

Revision ID: 0029
Revises: 0028
"""
from alembic import op
import sqlalchemy as sa

revision = '0029'
down_revision = '0028'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('chain_nodes', sa.Column('chain', sa.Text()))
    op.add_column('chain_nodes', sa.Column('coin_id', sa.Text()))
    op.add_column('chain_nodes', sa.Column('category', sa.Text()))
    op.add_column('chain_nodes', sa.Column('tvl', sa.Float()))
    op.add_column('chain_nodes', sa.Column('entity_id', sa.Integer(), sa.ForeignKey('entities.id', ondelete='SET NULL')))
    op.create_index('ix_chain_nodes_chain', 'chain_nodes', ['chain'])
    op.create_index('ix_chain_nodes_entity_id', 'chain_nodes', ['entity_id'])
    op.add_column('chain_strategies', sa.Column('thesis_id', sa.Integer(), sa.ForeignKey('theses.id', ondelete='SET NULL')))


def downgrade() -> None:
    op.drop_column('chain_strategies', 'thesis_id')
    op.drop_index('ix_chain_nodes_entity_id', 'chain_nodes')
    op.drop_index('ix_chain_nodes_chain', 'chain_nodes')
    for c in ('entity_id', 'tvl', 'category', 'coin_id', 'chain'):
        op.drop_column('chain_nodes', c)
