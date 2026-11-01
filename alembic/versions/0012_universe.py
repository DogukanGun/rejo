"""universe: sector/market-cap on entities, sector+theme tags on claims and sources

Revision ID: 0012
Revises: 0011
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('entities', sa.Column('sector', sa.Text(), nullable=True))
    op.add_column('entities', sa.Column('sub_industry', sa.Text(), nullable=True))
    op.add_column('entities', sa.Column('country', sa.Text(), nullable=True))
    op.add_column('entities', sa.Column('domain', sa.Text(), nullable=True))
    op.add_column('entities', sa.Column('market_cap', sa.Float(), nullable=True))
    op.add_column('entities', sa.Column('in_universe', sa.Boolean(), server_default=sa.false(), nullable=False))
    op.create_index('ix_entities_sector', 'entities', ['sector'])
    op.create_index('ix_entities_in_universe', 'entities', ['in_universe'])
    op.add_column('claims', sa.Column('sectors', postgresql.ARRAY(sa.Text()), server_default='{}', nullable=False))
    op.add_column('claims', sa.Column('themes', postgresql.ARRAY(sa.Text()), server_default='{}', nullable=False))
    op.add_column('sources', sa.Column('sector', sa.Text(), nullable=True))
    op.add_column('sources', sa.Column('themes', postgresql.ARRAY(sa.Text()), server_default='{}', nullable=False))
    # Everything collected so far came from the AI-stack tracker.
    op.execute("UPDATE sources SET themes = '{ai_stack}'")
    op.execute("UPDATE claims SET themes = '{ai_stack}' WHERE cardinality(layers) > 0")


def downgrade() -> None:
    for t, c in (('sources', 'themes'), ('sources', 'sector'), ('claims', 'themes'), ('claims', 'sectors')):
        op.drop_column(t, c)
    op.drop_index('ix_entities_in_universe', table_name='entities')
    op.drop_index('ix_entities_sector', table_name='entities')
    for c in ('in_universe', 'market_cap', 'domain', 'country', 'sub_industry', 'sector'):
        op.drop_column('entities', c)
