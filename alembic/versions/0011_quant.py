"""quant layer: fundamentals and market snapshots

Revision ID: 0011
Revises: 0010
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('fundamentals',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('entity_id', sa.Integer(), nullable=True),
    sa.Column('ticker', sa.Text(), nullable=False),
    sa.Column('metric_key', sa.Text(), nullable=False),
    sa.Column('period_end', sa.Date(), nullable=False),
    sa.Column('period', sa.Text(), nullable=False),
    sa.Column('fiscal', sa.Text(), nullable=True),
    sa.Column('value', sa.Float(), nullable=False),
    sa.Column('unit', sa.Text(), nullable=False),
    sa.Column('source', sa.Text(), nullable=False),
    sa.Column('filed', sa.Date(), nullable=True),
    sa.Column('accn', sa.Text(), nullable=True),
    sa.Column('claim_id', sa.BigInteger(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['entity_id'], ['entities.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('ticker', 'metric_key', 'period', 'period_end', name='uq_fundamental'),
    )
    op.create_index('ix_fundamentals_ticker_metric', 'fundamentals', ['ticker', 'metric_key'])
    op.create_table('market_snapshots',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('ticker', sa.Text(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('data', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('ticker', 'day', name='uq_market_snapshot'),
    )


def downgrade() -> None:
    op.drop_table('market_snapshots')
    op.drop_index('ix_fundamentals_ticker_metric', table_name='fundamentals')
    op.drop_table('fundamentals')
