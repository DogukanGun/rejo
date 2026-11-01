"""industries: entity industry/stage, claim stage/industries, user prefs (the lens)

Revision ID: 0017
Revises: 0016
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('entities', sa.Column('industry', sa.Text(), nullable=True))
    op.add_column('entities', sa.Column('stage', sa.Text(), nullable=True))
    op.create_index('ix_entities_industry', 'entities', ['industry'])
    op.add_column('claims', sa.Column('stage', sa.Text(), nullable=True))
    op.add_column('claims', sa.Column('kpi', sa.Text(), nullable=True))
    op.add_column('claims', sa.Column('industries', postgresql.ARRAY(sa.Text()), server_default='{}', nullable=False))
    op.create_index('ix_claims_industries', 'claims', ['industries'], postgresql_using='gin')
    op.create_index('ix_claims_sectors', 'claims', ['sectors'], postgresql_using='gin')
    op.create_table('user_prefs',
    sa.Column('key', sa.Text(), nullable=False),
    sa.Column('value', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('key'),
    )


def downgrade() -> None:
    op.drop_table('user_prefs')
    op.drop_index('ix_claims_sectors', 'claims')
    op.drop_index('ix_claims_industries', 'claims')
    op.drop_column('claims', 'industries')
    op.drop_column('claims', 'kpi')
    op.drop_column('claims', 'stage')
    op.drop_index('ix_entities_industry', 'entities')
    op.drop_column('entities', 'stage')
    op.drop_column('entities', 'industry')
