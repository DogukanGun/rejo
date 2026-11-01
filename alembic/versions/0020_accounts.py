"""accounts: users, access requests, login tokens, sessions; per-user prefs, book, watchlists, saved searches

Revision ID: 0020
Revises: 0019
"""
from alembic import op
import sqlalchemy as sa

revision = '0020'
down_revision = '0019'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('users',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('email', sa.Text(), nullable=False),
    sa.Column('name', sa.Text(), nullable=True),
    sa.Column('firm', sa.Text(), nullable=True),
    sa.Column('role', sa.Text(), nullable=True),
    sa.Column('status', sa.Text(), server_default='active', nullable=False),
    sa.Column('is_admin', sa.Boolean(), server_default=sa.false(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('last_login_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('email'),
    )
    op.create_table('access_requests',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('email', sa.Text(), nullable=False),
    sa.Column('name', sa.Text(), nullable=True),
    sa.Column('firm', sa.Text(), nullable=True),
    sa.Column('role', sa.Text(), nullable=True),
    sa.Column('aum', sa.Text(), nullable=True),
    sa.Column('note', sa.Text(), nullable=True),
    sa.Column('status', sa.Text(), server_default='pending', nullable=False),
    sa.Column('ip', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    )
    op.create_table('login_tokens',
    sa.Column('hash', sa.Text(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('used_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('hash'),
    )
    op.create_table('sessions',
    sa.Column('hash', sa.Text(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('ua', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('hash'),
    )
    # Per-user data. user_id 0 = the owner / house workspace (all data from before accounts).
    op.add_column('user_prefs', sa.Column('user_id', sa.Integer(), server_default='0', nullable=False))
    op.drop_constraint('user_prefs_pkey', 'user_prefs', type_='primary')
    op.create_primary_key('user_prefs_pkey', 'user_prefs', ['user_id', 'key'])
    op.add_column('book_positions', sa.Column('user_id', sa.Integer(), server_default='0', nullable=False))
    op.drop_constraint('uq_book_position', 'book_positions', type_='unique')
    op.create_unique_constraint('uq_book_position', 'book_positions', ['user_id', 'book', 'entity_id'])
    op.add_column('watchlists', sa.Column('user_id', sa.Integer(), server_default='0', nullable=False))
    op.drop_constraint('watchlists_name_key', 'watchlists', type_='unique')
    op.create_unique_constraint('uq_watchlist_name', 'watchlists', ['user_id', 'name'])
    op.add_column('saved_searches', sa.Column('user_id', sa.Integer(), server_default='0', nullable=False))
    op.add_column('llm_calls', sa.Column('user_id', sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column('llm_calls', 'user_id')
    op.drop_column('saved_searches', 'user_id')
    op.drop_constraint('uq_watchlist_name', 'watchlists', type_='unique')
    op.create_unique_constraint('watchlists_name_key', 'watchlists', ['name'])
    op.drop_column('watchlists', 'user_id')
    op.drop_constraint('uq_book_position', 'book_positions', type_='unique')
    op.create_unique_constraint('uq_book_position', 'book_positions', ['book', 'entity_id'])
    op.drop_column('book_positions', 'user_id')
    op.drop_constraint('user_prefs_pkey', 'user_prefs', type_='primary')
    op.create_primary_key('user_prefs_pkey', 'user_prefs', ['key'])
    op.drop_column('user_prefs', 'user_id')
    for t in ('sessions', 'login_tokens', 'access_requests', 'users'):
        op.drop_table(t)
