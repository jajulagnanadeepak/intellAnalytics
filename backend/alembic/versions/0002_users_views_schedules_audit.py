"""users, saved views, report schedules and audit events

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa

from alembic import op

revision = '0002'
down_revision = '0001'
branch_labels = None
depends_on = None

TS = sa.DateTime(timezone=True)
NOW = sa.text('CURRENT_TIMESTAMP')


def upgrade() -> None:
    op.create_table(
        'users',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('email', sa.String(254), nullable=False, unique=True),
        sa.Column('full_name', sa.String(120), nullable=False),
        sa.Column('role', sa.String(32), nullable=False),
        sa.Column('password_hash', sa.String(255), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False),
        sa.Column('token_version', sa.Integer(), nullable=False),
        sa.Column('failed_logins', sa.Integer(), nullable=False),
        sa.Column('locked_until', TS),
        sa.Column('last_login_at', TS),
        sa.Column('created_at', TS, server_default=NOW, nullable=False),
    )
    op.create_table(
        'saved_views',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(16), nullable=False),
        sa.Column('name', sa.String(80), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('created_at', TS, server_default=NOW, nullable=False),
        sa.UniqueConstraint('user_id', 'kind', 'name', name='uq_saved_views_owner_name'),
    )
    op.create_table(
        'report_schedules',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('report_key', sa.String(40), nullable=False),
        sa.Column('file_format', sa.String(8), nullable=False),
        sa.Column('weekday', sa.Integer(), nullable=False),
        sa.Column('hour_ist', sa.Integer(), nullable=False),
        sa.Column('enabled', sa.Boolean(), nullable=False),
        sa.Column('last_run_at', TS),
        sa.Column('last_file', sa.String(255)),
        sa.Column('created_at', TS, server_default=NOW, nullable=False),
    )
    op.create_table(
        'audit_events',
        sa.Column('id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('created_at', TS, server_default=NOW, nullable=False),
        sa.Column('user_id', sa.Integer(), sa.ForeignKey('users.id', ondelete='SET NULL')),
        sa.Column('user_email', sa.String(254)),
        sa.Column('action', sa.String(40), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('duration_ms', sa.Float()),
        sa.Column('detail', sa.JSON(), nullable=False),
    )
    op.create_index('ix_audit_events_action_created', 'audit_events', ['action', 'created_at'])


def downgrade() -> None:
    op.drop_table('audit_events')
    op.drop_table('report_schedules')
    op.drop_table('saved_views')
    op.drop_table('users')
