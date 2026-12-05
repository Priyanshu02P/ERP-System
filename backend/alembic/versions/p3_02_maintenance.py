"""add maintenance domain tables

Revision ID: p3_02_maintenance
Revises: p3_01_weld_screening
Create Date: 2026-12-05 06:32:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'p3_02_maintenance'
down_revision: Union[str, None] = 'p3_01_weld_screening'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'machines',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('code', sa.String(length=40), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('plant', sa.String(length=120), nullable=False),
        sa.Column('cycle_unit', sa.String(length=30), nullable=False),
        sa.Column('provider', sa.Enum('REPLAY', 'LIVE', name='machine_provider'), nullable=False),
        sa.Column('engine_unit', sa.Integer(), nullable=True),
        sa.Column('trajectory_ref', sa.String(length=255), nullable=True),
        sa.Column('post_service_trajectory_ref', sa.String(length=255), nullable=True),
        sa.Column('sensor_labels', sa.JSON(), nullable=False),
        sa.Column('replay_cursor', sa.Integer(), nullable=False),
        sa.Column('status', sa.Enum('ACTIVE', 'MAINTENANCE', 'RETIRED', name='machine_status'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code'),
    )
    op.create_index('ix_machines_code', 'machines', ['code'], unique=True)

    op.create_table(
        'machine_spare_parts',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('machine_id', sa.Integer(), nullable=False),
        sa.Column('product_id', sa.Integer(), nullable=False),
        sa.Column('qty_per_service', sa.Numeric(precision=14, scale=3), nullable=False),
        sa.ForeignKeyConstraint(['machine_id'], ['machines.id']),
        sa.ForeignKeyConstraint(['product_id'], ['products.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('machine_id', 'product_id', name='uq_machine_spare_part'),
    )
    op.create_index('ix_machine_spare_parts_machine_id', 'machine_spare_parts', ['machine_id'], unique=False)

    op.create_table(
        'machine_health_snapshots',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('machine_id', sa.Integer(), nullable=False),
        sa.Column('cycle', sa.Integer(), nullable=False),
        sa.Column('rul_pred', sa.Float(), nullable=False),
        sa.Column('rul_spread', sa.Float(), nullable=False),
        sa.Column('p_fail_30', sa.Float(), nullable=False),
        sa.Column('tier', sa.Enum('LOW', 'MODERATE', 'HIGH', 'CRITICAL', name='health_tier'), nullable=False),
        sa.Column('confidence', sa.Enum('HIGH', 'MEDIUM', 'LOW', name='confidence_tier'), nullable=False),
        sa.Column('top_sensors', sa.JSON(), nullable=False),
        sa.Column('rul_true', sa.Float(), nullable=True),
        sa.Column('run_id', sa.String(length=80), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('prediction_source', sa.Enum('REPLAY', 'LIVE', name='health_prediction_source'), nullable=False),
        sa.ForeignKeyConstraint(['machine_id'], ['machines.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_machine_health_snapshots_machine_id', 'machine_health_snapshots', ['machine_id'], unique=False)

    op.create_table(
        'maintenance_alerts',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ma_number', sa.String(length=30), nullable=False),
        sa.Column('machine_id', sa.Integer(), nullable=False),
        sa.Column('snapshot_id', sa.Integer(), nullable=False),
        sa.Column('tier', sa.Enum('LOW', 'MODERATE', 'HIGH', 'CRITICAL', name='alert_health_tier'), nullable=False),
        sa.Column('confidence', sa.Enum('HIGH', 'MEDIUM', 'LOW', name='alert_confidence_tier'), nullable=False),
        sa.Column('needs_verification', sa.Boolean(), nullable=False),
        sa.Column('status', sa.Enum('OPEN', 'ACKNOWLEDGED', 'WO_CREATED', 'RESOLVED', 'DISMISSAL_PROPOSED', 'DISMISSED', name='maint_alert_status'), nullable=False),
        sa.Column('ack_by', sa.String(length=100), nullable=True),
        sa.Column('ack_by_user_id', sa.Integer(), nullable=True),
        sa.Column('ack_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('dismiss_reason', sa.String(length=500), nullable=True),
        sa.Column('dismiss_proposed_by', sa.String(length=100), nullable=True),
        sa.Column('dismiss_proposed_by_user_id', sa.Integer(), nullable=True),
        sa.Column('dismiss_proposed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('dismiss_approved_by', sa.String(length=100), nullable=True),
        sa.Column('dismiss_approved_by_user_id', sa.Integer(), nullable=True),
        sa.Column('dismiss_approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['machine_id'], ['machines.id']),
        sa.ForeignKeyConstraint(['snapshot_id'], ['machine_health_snapshots.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('ma_number'),
    )
    op.create_index('ix_maintenance_alerts_ma_number', 'maintenance_alerts', ['ma_number'], unique=True)
    op.create_index('ix_maintenance_alerts_machine_id', 'maintenance_alerts', ['machine_id'], unique=False)

    op.create_table(
        'maintenance_work_orders',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('mwo_number', sa.String(length=30), nullable=False),
        sa.Column('alert_id', sa.Integer(), nullable=True),
        sa.Column('machine_id', sa.Integer(), nullable=False),
        sa.Column('status', sa.Enum('PLANNED', 'IN_PROGRESS', 'COMPLETED', name='work_order_status'), nullable=False),
        sa.Column('scheduled_for', sa.Date(), nullable=True),
        sa.Column('parts_pr_id', sa.Integer(), nullable=True),
        sa.Column('created_by', sa.String(length=100), nullable=True),
        sa.Column('created_by_user_id', sa.Integer(), nullable=True),
        sa.Column('started_by', sa.String(length=100), nullable=True),
        sa.Column('started_by_user_id', sa.Integer(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('completed_by', sa.String(length=100), nullable=True),
        sa.Column('completed_by_user_id', sa.Integer(), nullable=True),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('notes', sa.String(length=500), nullable=True),
        sa.ForeignKeyConstraint(['alert_id'], ['maintenance_alerts.id']),
        sa.ForeignKeyConstraint(['machine_id'], ['machines.id']),
        sa.ForeignKeyConstraint(['parts_pr_id'], ['purchase_requisitions.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('mwo_number'),
    )
    op.create_index('ix_maintenance_work_orders_mwo_number', 'maintenance_work_orders', ['mwo_number'], unique=True)
    op.create_index('ix_maintenance_work_orders_machine_id', 'maintenance_work_orders', ['machine_id'], unique=False)


def downgrade() -> None:
    op.drop_table('maintenance_work_orders')
    op.drop_table('maintenance_alerts')
    op.drop_table('machine_health_snapshots')
    op.drop_table('machine_spare_parts')
    op.drop_table('machines')
