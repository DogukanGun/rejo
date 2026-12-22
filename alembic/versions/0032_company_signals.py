"""signals: officers, insider trades, processed filings, company signals

Revision ID: 0032
Revises: 0031
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = '0032'
down_revision = '0031'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'officers',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('entity_id', sa.Integer(), sa.ForeignKey('entities.id', ondelete='CASCADE'), nullable=False),
        sa.Column('owner_cik', sa.Text(), nullable=False),
        sa.Column('name', sa.Text(), nullable=False),
        sa.Column('role', sa.Text(), nullable=False, server_default=''),
        sa.Column('is_officer', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('is_director', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('first_seen', sa.Date(), nullable=False),
        sa.Column('last_seen', sa.Date(), nullable=False),
        sa.UniqueConstraint('entity_id', 'owner_cik', name='uq_officer'),
    )
    op.create_index('ix_officers_entity_id', 'officers', ['entity_id'])
    op.create_table(
        'insider_trades',
        sa.Column('id', sa.BigInteger(), primary_key=True),
        sa.Column('accession', sa.Text(), nullable=False),
        sa.Column('line', sa.Integer(), nullable=False),
        sa.Column('form', sa.Text(), nullable=False),
        sa.Column('entity_id', sa.Integer(), sa.ForeignKey('entities.id', ondelete='CASCADE'), nullable=False),
        sa.Column('officer_id', sa.Integer(), sa.ForeignKey('officers.id', ondelete='SET NULL')),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('filed', sa.Date(), nullable=False),
        sa.Column('code', sa.Text(), nullable=False),
        sa.Column('acquired', sa.Boolean(), nullable=False),
        sa.Column('shares', sa.Float(), nullable=False),
        sa.Column('price', sa.Float()),
        sa.Column('value', sa.Float()),
        sa.Column('held_after', sa.Float()),
        sa.Column('plan_10b5_1', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('superseded', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('url', sa.Text(), nullable=False),
        sa.UniqueConstraint('accession', 'line', name='uq_insider_trade'),
    )
    op.create_index('ix_insider_trades_entity_id', 'insider_trades', ['entity_id'])
    op.create_index('ix_insider_trades_officer_id', 'insider_trades', ['officer_id'])
    op.create_index('ix_insider_trades_filed', 'insider_trades', ['filed'])
    op.create_table(
        'signal_filings',
        sa.Column('accession', sa.Text(), primary_key=True),
        sa.Column('entity_id', sa.Integer(), sa.ForeignKey('entities.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('form', sa.Text(), nullable=False),
        sa.Column('filed', sa.Date(), nullable=False),
        sa.Column('status', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        'company_signals',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('dedupe_key', sa.Text(), nullable=False, unique=True),
        sa.Column('entity_id', sa.Integer(), sa.ForeignKey('entities.id', ondelete='CASCADE'), nullable=False),
        sa.Column('officer_id', sa.Integer(), sa.ForeignKey('officers.id', ondelete='SET NULL')),
        sa.Column('kind', sa.Text(), nullable=False),
        sa.Column('day', sa.Date(), nullable=False),
        sa.Column('title', sa.Text(), nullable=False),
        sa.Column('detail', sa.Text(), nullable=False, server_default=''),
        sa.Column('value', sa.Float()),
        sa.Column('severity', sa.Integer(), nullable=False, server_default='1'),
        sa.Column('url', sa.Text(), nullable=False),
        sa.Column('item_id', sa.BigInteger(), sa.ForeignKey('items.id', ondelete='SET NULL')),
        sa.Column('claim_id', sa.BigInteger(), sa.ForeignKey('claims.id', ondelete='SET NULL')),
        sa.Column('meta', JSONB(), nullable=False, server_default='{}'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index('ix_company_signals_entity_day', 'company_signals', ['entity_id', 'day'])
    op.create_index('ix_company_signals_kind', 'company_signals', ['kind'])
    op.create_index('ix_company_signals_day', 'company_signals', ['day'])


def downgrade() -> None:
    for t in ('company_signals', 'signal_filings', 'insider_trades', 'officers'):
        op.drop_table(t)
