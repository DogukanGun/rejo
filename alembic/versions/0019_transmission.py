"""transmission desk + book x-ray: earnings history, events, impacts (gaps), calibration, positions

Revision ID: 0019
Revises: 0018
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('earnings_history',
    sa.Column('ticker', sa.Text(), nullable=False),
    sa.Column('at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('reaction_day', sa.Date(), nullable=False),
    sa.Column('eps_est', sa.Float(), nullable=True),
    sa.Column('eps_actual', sa.Float(), nullable=True),
    sa.Column('surprise', sa.Float(), nullable=True),
    sa.PrimaryKeyConstraint('ticker', 'at'),
    )
    op.create_index('ix_earnings_history_day', 'earnings_history', ['reaction_day'])
    op.create_table('transmission_events',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('entity_id', sa.Integer(), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('nature', sa.Text(), nullable=False),
    sa.Column('shock', sa.Float(), nullable=False),
    sa.Column('direction', sa.Integer(), nullable=False),
    sa.Column('title', sa.Text(), nullable=False),
    sa.Column('claim_id', sa.BigInteger(), nullable=True),
    sa.Column('meta', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['entity_id'], ['entities.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('entity_id', 'day', 'kind', name='uq_transmission_event'),
    )
    op.create_index('ix_transmission_events_day', 'transmission_events', ['day'])
    op.create_table('transmission_impacts',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('event_id', sa.Integer(), nullable=False),
    sa.Column('target_id', sa.Integer(), nullable=False),
    sa.Column('exposure', sa.Float(), nullable=False),
    sa.Column('hops', sa.Integer(), nullable=False),
    sa.Column('link_class', sa.Text(), nullable=False),
    sa.Column('paths', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('expected', sa.Float(), nullable=True),
    sa.Column('expected_drift', sa.Float(), nullable=True),
    sa.Column('realized', sa.Float(), nullable=True),
    sa.Column('gap', sa.Float(), nullable=True),
    sa.Column('gap_z', sa.Float(), nullable=True),
    sa.Column('consensus_rev', sa.Float(), nullable=True),
    sa.Column('next_report', sa.Date(), nullable=True),
    sa.Column('window_end', sa.Date(), nullable=True),
    sa.Column('hedge', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('status', sa.Text(), server_default='open', nullable=False),
    sa.Column('outcome', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['event_id'], ['transmission_events.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['target_id'], ['entities.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('event_id', 'target_id', name='uq_transmission_impact'),
    )
    op.create_index('ix_transmission_impacts_target', 'transmission_impacts', ['target_id', 'status'])
    op.create_table('transmission_calibration',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('link_class', sa.Text(), nullable=False),
    sa.Column('window', sa.Text(), nullable=False),
    sa.Column('beta', sa.Float(), nullable=False),
    sa.Column('se', sa.Float(), nullable=False),
    sa.Column('n', sa.Integer(), nullable=False),
    sa.Column('oos_beta', sa.Float(), nullable=True),
    sa.Column('oos_se', sa.Float(), nullable=True),
    sa.Column('oos_n', sa.Integer(), nullable=True),
    sa.Column('resid_sd', sa.Float(), nullable=True),
    sa.Column('tradable', sa.Boolean(), server_default=sa.false(), nullable=False),
    sa.Column('fitted_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('link_class', 'window', name='uq_transmission_calibration'),
    )
    op.create_table('book_positions',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('book', sa.Text(), server_default='main', nullable=False),
    sa.Column('entity_id', sa.Integer(), nullable=False),
    sa.Column('side', sa.Text(), nullable=False),
    sa.Column('weight', sa.Float(), nullable=False),
    sa.Column('entry_date', sa.Date(), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('source', sa.Text(), server_default='manual', nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['entity_id'], ['entities.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('book', 'entity_id', name='uq_book_position'),
    )


def downgrade() -> None:
    for t in ('book_positions', 'transmission_calibration', 'transmission_impacts', 'transmission_events', 'earnings_history'):
        op.drop_table(t)
