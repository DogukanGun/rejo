"""invites into companies; sales outreach (prospects, messages, events, suppressions)

Revision ID: 0025
Revises: 0024
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0025'
down_revision = '0024'
branch_labels = None
depends_on = None


def _now():
    return sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False)


def upgrade() -> None:
    op.create_table(
        'invites',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('org_id', sa.Integer(), sa.ForeignKey('orgs.id', ondelete='CASCADE'), nullable=False),
        sa.Column('role', sa.Text(), server_default='editor', nullable=False),
        sa.Column('invited_by', sa.Integer(), nullable=True),
        sa.Column('status', sa.Text(), server_default='pending', nullable=False),
        sa.Column('sent_count', sa.Integer(), server_default='0', nullable=False),
        sa.Column('last_sent_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('accepted_at', sa.DateTime(timezone=True), nullable=True),
        _now(),
    )
    op.create_index('ix_invites_user_id', 'invites', ['user_id'])
    op.create_index('ix_invites_org_id', 'invites', ['org_id'])
    op.add_column('login_tokens', sa.Column('invite_id', sa.Integer(), nullable=True))

    op.create_table(
        'prospects',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('slug', sa.Text(), nullable=False, unique=True),
        sa.Column('firm', sa.Text(), nullable=False),
        *[sa.Column(c, sa.Text(), nullable=True) for c in ('country', 'city', 'priority', 'contact_name', 'contact_title', 'email')],
        sa.Column('language', sa.Text(), server_default='en', nullable=False),
        sa.Column('hook', sa.Text(), nullable=True),
        sa.Column('hook_facts', postgresql.JSONB(), server_default='[]', nullable=False),
        sa.Column('channel', sa.Text(), server_default='linkedin', nullable=False),
        sa.Column('rule', sa.Text(), nullable=True),
        sa.Column('status', sa.Text(), server_default='draft', nullable=False),
        sa.Column('page_token', sa.Text(), nullable=False, unique=True),
        sa.Column('notes', sa.Text(), server_default='', nullable=False),
        _now(),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    )
    op.create_table(
        'outreach_messages',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('prospect_id', sa.Integer(), sa.ForeignKey('prospects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.Text(), server_default='first', nullable=False),
        sa.Column('subject', sa.Text(), server_default='', nullable=False),
        sa.Column('body_md', sa.Text(), server_default='', nullable=False),
        sa.Column('status', sa.Text(), server_default='draft', nullable=False),
        sa.Column('resend_id', sa.Text(), nullable=True),
        sa.Column('scheduled_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('sent_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        _now(),
    )
    op.create_index('ix_outreach_messages_prospect_id', 'outreach_messages', ['prospect_id'])
    op.create_index('ix_outreach_messages_resend_id', 'outreach_messages', ['resend_id'])
    op.create_table(
        'outreach_events',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('prospect_id', sa.Integer(), sa.ForeignKey('prospects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.Text(), nullable=False),
        sa.Column('meta', postgresql.JSONB(), server_default='{}', nullable=False),
        sa.Column('at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    )
    op.create_index('ix_outreach_events_prospect_id', 'outreach_events', ['prospect_id'])
    op.create_table(
        'suppressions',
        sa.Column('value', sa.Text(), primary_key=True),
        sa.Column('reason', sa.Text(), nullable=False),
        sa.Column('at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    )


def downgrade() -> None:
    for t in ('suppressions', 'outreach_events', 'outreach_messages', 'prospects'):
        op.drop_table(t)
    op.drop_column('login_tokens', 'invite_id')
    op.drop_table('invites')
