"""chain: Solana nodes, sourced dependency edges, strategies and Aurora intents

Revision ID: 0028
Revises: 0027
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql as pg

revision = '0028'
down_revision = '0027'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'chain_nodes',
        sa.Column('id', sa.String(40), primary_key=True),
        sa.Column('name', sa.Text(), nullable=False),
        sa.Column('kind', sa.Text(), nullable=False),
        sa.Column('symbol', sa.Text()),
        sa.Column('mint', sa.Text()),
        sa.Column('aurora_asset', sa.Text()),
        sa.Column('decimals', sa.Integer()),
        sa.Column('llama_slug', sa.Text()),
        sa.Column('docs', pg.ARRAY(sa.Text()), server_default='{}', nullable=False),
        sa.Column('blurb', sa.Text(), server_default='', nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        'chain_edges',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('src', sa.String(40), sa.ForeignKey('chain_nodes.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('dst', sa.String(40), sa.ForeignKey('chain_nodes.id', ondelete='CASCADE'), nullable=False, index=True),
        sa.Column('kind', sa.Text(), nullable=False),
        sa.Column('quote', sa.Text(), nullable=False),
        sa.Column('source_url', sa.Text(), nullable=False),
        sa.Column('verified', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('exposure_usd', sa.Float()),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint('src', 'dst', 'kind'),
    )
    op.create_table(
        'chain_strategies',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), nullable=False, index=True),
        sa.Column('name', sa.Text(), nullable=False),
        sa.Column('node_id', sa.String(40), sa.ForeignKey('chain_nodes.id'), nullable=False),
        sa.Column('rule', sa.Text(), nullable=False),
        sa.Column('params', pg.JSONB(), server_default='{}', nullable=False),
        sa.Column('kill_facts', pg.JSONB(), server_default='[]', nullable=False),
        sa.Column('thesis', sa.Text(), server_default='', nullable=False),
        sa.Column('wallet', sa.Text()),
        sa.Column('confidential', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('active', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('last_eval_at', sa.DateTime(timezone=True)),
        sa.Column('last_check', pg.JSONB(), server_default='{}', nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_table(
        'chain_intents',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), nullable=False, index=True),
        sa.Column('strategy_id', sa.Integer(), sa.ForeignKey('chain_strategies.id', ondelete='SET NULL'), index=True),
        sa.Column('side', sa.Text(), nullable=False),
        sa.Column('origin_asset', sa.Text(), nullable=False),
        sa.Column('destination_asset', sa.Text(), nullable=False),
        sa.Column('amount', sa.Text(), nullable=False),
        sa.Column('amount_usd', sa.Float(), nullable=False),
        sa.Column('reason', sa.Text(), server_default='', nullable=False),
        sa.Column('wallet', sa.Text()),
        sa.Column('confidential', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('status', sa.Text(), server_default='proposed', nullable=False, index=True),
        sa.Column('preview', pg.JSONB()),
        sa.Column('quote', pg.JSONB()),
        sa.Column('deposit_address', sa.Text(), index=True),
        sa.Column('deposit_tx', sa.Text()),
        sa.Column('swap', pg.JSONB()),
        sa.Column('error', sa.Text()),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    for t in ('chain_intents', 'chain_strategies', 'chain_edges', 'chain_nodes'):
        op.drop_table(t)
