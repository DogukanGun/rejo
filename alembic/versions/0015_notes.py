"""living knowledge notes (company and edge), with every version kept

Revision ID: 0015
Revises: 0014
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('notes',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.Text(), nullable=False),
    sa.Column('key', sa.Text(), nullable=False),
    sa.Column('entity_id', sa.Integer(), nullable=True),
    sa.Column('src_id', sa.Integer(), nullable=True),
    sa.Column('dst_id', sa.Integer(), nullable=True),
    sa.Column('link_kind', sa.Text(), nullable=True),
    sa.Column('path', sa.Text(), nullable=False),
    sa.Column('version', sa.Integer(), server_default='0', nullable=False),
    sa.Column('content_hash', sa.Text(), nullable=True),
    sa.Column('headline', sa.Text(), nullable=True),
    sa.Column('basis', sa.Text(), nullable=True),
    sa.Column('evidence_claim_ids', postgresql.ARRAY(sa.Integer()), server_default='{}', nullable=False),
    sa.Column('priority', sa.Float(), server_default='0', nullable=False),
    sa.Column('dirty', sa.Boolean(), server_default=sa.true(), nullable=False),
    sa.Column('dirty_since', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=True),
    sa.Column('last_built_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('usd', sa.Float(), server_default='0', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['entity_id'], ['entities.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['src_id'], ['entities.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['dst_id'], ['entities.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('key'),
    )
    op.create_index('ix_notes_dirty', 'notes', ['dirty', 'priority'])
    op.create_index('ix_notes_entity', 'notes', ['entity_id'])
    op.create_index('ix_notes_pair', 'notes', ['src_id', 'dst_id'])
    op.create_table('note_versions',
    sa.Column('id', sa.BigInteger(), nullable=False),
    sa.Column('note_id', sa.Integer(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('markdown', sa.Text(), nullable=False),
    sa.Column('changed', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['note_id'], ['notes.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('note_id', 'version', name='uq_note_version'),
    )


def downgrade() -> None:
    op.drop_table('note_versions')
    op.drop_table('notes')
