"""add iam schema, tables, actor user_id columns, and visitor role

Revision ID: 9d4c2a1b8e01
Revises: 7a2e2f74aa57
Create Date: 2026-12-04 21:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '9d4c2a1b8e01'
down_revision: Union[str, None] = '7a2e2f74aa57'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _is_postgres() -> bool:
    return op.get_bind().dialect.name == 'postgresql'


def upgrade() -> None:
    pg = _is_postgres()
    schema = 'iam' if pg else None

    if pg:
        op.execute('CREATE SCHEMA IF NOT EXISTS iam')

    op.create_table(
        'users',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('username', sa.String(length=50), nullable=False),
        sa.Column('display_name', sa.String(length=100), nullable=False),
        sa.Column('password_hash', sa.String(length=255), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column('must_change_password', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('failed_login_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('lockout_count', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True),
        sa.Column('account_expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by_user_id', sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('username'),
        schema=schema,
    )
    op.create_index('ix_iam_users_username', 'users', ['username'], unique=True, schema=schema)

    op.create_table(
        'user_roles',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('role', sa.String(length=50), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], [f'{schema + "." if schema else ""}users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'role', name='uq_iam_user_role'),
        schema=schema,
    )
    op.create_index('ix_iam_user_roles_user_id', 'user_roles', ['user_id'], unique=False, schema=schema)

    op.create_table(
        'sessions',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('csrf_token', sa.String(length=64), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('ip_address', sa.String(length=64), nullable=True),
        sa.Column('user_agent', sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], [f'{schema + "." if schema else ""}users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash'),
        schema=schema,
    )
    op.create_index('ix_iam_sessions_token_hash', 'sessions', ['token_hash'], unique=True, schema=schema)
    op.create_index('ix_iam_sessions_user_id', 'sessions', ['user_id'], unique=False, schema=schema)

    op.create_table(
        'api_keys',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('key_prefix', sa.String(length=32), nullable=False),
        sa.Column('key_hash', sa.String(length=64), nullable=False),
        sa.Column('permissions', sa.JSON(), nullable=False),
        sa.Column('allowed_ips', sa.JSON(), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_by_user_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['created_by_user_id'], [f'{schema + "." if schema else ""}users.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('name'),
        sa.UniqueConstraint('key_hash'),
        schema=schema,
    )
    op.create_index('ix_iam_api_keys_key_prefix', 'api_keys', ['key_prefix'], unique=False, schema=schema)

    op.create_table(
        'sandboxes',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('schema_name', sa.String(length=32), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('source', sa.String(length=20), nullable=False),
        sa.Column('source_snapshot_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('last_activity_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('idle_expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('dropped_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], [f'{schema + "." if schema else ""}users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('schema_name'),
        schema=schema,
    )
    op.create_index('ix_iam_sandboxes_user_id', 'sandboxes', ['user_id'], unique=False, schema=schema)

    op.create_table(
        'audit_log',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False),
        sa.Column('category', sa.String(length=20), nullable=False),
        sa.Column('action', sa.String(length=60), nullable=False),
        sa.Column('entity', sa.String(length=60), nullable=False),
        sa.Column('entity_id', sa.Integer(), nullable=True),
        sa.Column('actor_kind', sa.String(length=20), nullable=False),
        sa.Column('actor_user_id', sa.Integer(), nullable=True),
        sa.Column('actor_username', sa.String(length=100), nullable=False),
        sa.Column('sandbox_id', sa.Integer(), nullable=True),
        sa.Column('ip_address', sa.String(length=64), nullable=True),
        sa.Column('details', sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        schema=schema,
    )
    op.create_index('ix_iam_audit_log_timestamp', 'audit_log', ['timestamp'], unique=False, schema=schema)
    op.create_index('ix_iam_audit_log_category', 'audit_log', ['category'], unique=False, schema=schema)
    op.create_index('ix_iam_audit_log_action', 'audit_log', ['action'], unique=False, schema=schema)
    op.create_index('ix_iam_audit_log_entity_id', 'audit_log', ['entity_id'], unique=False, schema=schema)
    op.create_index('ix_iam_audit_log_actor_user_id', 'audit_log', ['actor_user_id'], unique=False, schema=schema)
    op.create_index('ix_iam_audit_log_sandbox_id', 'audit_log', ['sandbox_id'], unique=False, schema=schema)

    # Soft user_id columns on business tables (no FK to iam.users so business tables remain sandbox-cloneable)
    op.add_column('purchase_requisitions', sa.Column('raised_by_user_id', sa.Integer(), nullable=True))
    op.add_column('purchase_requisitions', sa.Column('approved_by_user_id', sa.Integer(), nullable=True))
    op.add_column('purchase_requisitions', sa.Column('rejected_by_user_id', sa.Integer(), nullable=True))

    op.add_column('vendor_quotations', sa.Column('reviewed_by_user_id', sa.Integer(), nullable=True))
    op.add_column('vendor_quotations', sa.Column('rejected_by_user_id', sa.Integer(), nullable=True))

    op.add_column('purchase_orders', sa.Column('created_by', sa.String(length=100), nullable=True))
    op.add_column('purchase_orders', sa.Column('created_by_user_id', sa.Integer(), nullable=True))
    op.add_column('purchase_orders', sa.Column('approved_by_user_id', sa.Integer(), nullable=True))
    op.add_column('purchase_orders', sa.Column('cancelled_by_user_id', sa.Integer(), nullable=True))

    op.add_column('goods_receipts', sa.Column('received_by_user_id', sa.Integer(), nullable=True))

    op.add_column('quality_inspections', sa.Column('inspector_user_id', sa.Integer(), nullable=True))
    op.add_column('quality_inspections', sa.Column('deviation_approved_by_user_id', sa.Integer(), nullable=True))

    op.add_column('vendor_invoices', sa.Column('matched_by_user_id', sa.Integer(), nullable=True))
    op.add_column('vendor_invoices', sa.Column('approved_by_user_id', sa.Integer(), nullable=True))
    op.add_column('vendor_invoices', sa.Column('paid_by_user_id', sa.Integer(), nullable=True))

    if pg:
        op.execute(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_visitor') THEN
                    CREATE ROLE erp_visitor LOGIN PASSWORD 'erp_visitor_sandbox_only';
                END IF;
            END
            $$;
            REVOKE ALL ON SCHEMA iam FROM PUBLIC, erp_visitor;
            REVOKE ALL ON ALL TABLES IN SCHEMA iam FROM PUBLIC, erp_visitor;
            GRANT USAGE ON SCHEMA public TO erp_visitor;
            GRANT SELECT ON ALL TABLES IN SCHEMA public TO erp_visitor;
            REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER ON ALL TABLES IN SCHEMA public FROM erp_visitor;
            """
        )


def downgrade() -> None:
    pg = _is_postgres()
    schema = 'iam' if pg else None

    op.drop_column('vendor_invoices', 'paid_by_user_id')
    op.drop_column('vendor_invoices', 'approved_by_user_id')
    op.drop_column('vendor_invoices', 'matched_by_user_id')
    op.drop_column('quality_inspections', 'deviation_approved_by_user_id')
    op.drop_column('quality_inspections', 'inspector_user_id')
    op.drop_column('goods_receipts', 'received_by_user_id')
    op.drop_column('purchase_orders', 'cancelled_by_user_id')
    op.drop_column('purchase_orders', 'approved_by_user_id')
    op.drop_column('purchase_orders', 'created_by_user_id')
    op.drop_column('purchase_orders', 'created_by')
    op.drop_column('vendor_quotations', 'rejected_by_user_id')
    op.drop_column('vendor_quotations', 'reviewed_by_user_id')
    op.drop_column('purchase_requisitions', 'rejected_by_user_id')
    op.drop_column('purchase_requisitions', 'approved_by_user_id')
    op.drop_column('purchase_requisitions', 'raised_by_user_id')

    op.drop_table('audit_log', schema=schema)
    op.drop_table('sandboxes', schema=schema)
    op.drop_table('api_keys', schema=schema)
    op.drop_table('sessions', schema=schema)
    op.drop_table('user_roles', schema=schema)
    op.drop_table('users', schema=schema)
    if pg:
        op.execute('DROP SCHEMA IF EXISTS iam CASCADE')
