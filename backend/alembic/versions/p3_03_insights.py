"""add analytics insight tables

Revision ID: p3_03_insights
Revises: p3_02_maintenance
Create Date: 2026-12-05 06:33:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'p3_03_insights'
down_revision: Union[str, None] = 'p3_02_maintenance'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'ml_demand_forecast',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('product_id', sa.Integer(), nullable=False),
        sa.Column('run_id', sa.String(length=80), nullable=False),
        sa.Column('month', sa.String(length=16), nullable=False),
        sa.Column('forecast_units', sa.Float(), nullable=False),
        sa.Column('plan_units', sa.Float(), nullable=False),
        sa.Column('reliability_grade', sa.Enum('A', 'B', 'C', name='reliability_grade'), nullable=False),
        sa.Column('grade_reason', sa.String(length=255), nullable=True),
        sa.Column('currency', sa.String(length=12), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('prediction_source', sa.Enum('REPLAY', 'LIVE', name='demand_prediction_source'), nullable=False),
        sa.ForeignKeyConstraint(['product_id'], ['products.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_ml_demand_forecast_product_id', 'ml_demand_forecast', ['product_id'], unique=False)

    op.create_table(
        'ml_replenishment',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('product_id', sa.Integer(), nullable=False),
        sa.Column('run_id', sa.String(length=80), nullable=False),
        sa.Column('order_up_to', sa.Float(), nullable=False),
        sa.Column('safety_stock', sa.Float(), nullable=False),
        sa.Column('recommended_order_qty', sa.Float(), nullable=False),
        sa.Column('as_of', sa.String(length=32), nullable=False),
        sa.Column('reliability_grade', sa.Enum('A', 'B', 'C', name='replenish_reliability_grade'), nullable=False),
        sa.Column('grade_reason', sa.String(length=255), nullable=True),
        sa.Column('currency', sa.String(length=12), nullable=False),
        sa.Column('order_value_pln', sa.Float(), nullable=True),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('prediction_source', sa.Enum('REPLAY', 'LIVE', name='replenish_prediction_source'), nullable=False),
        sa.ForeignKeyConstraint(['product_id'], ['products.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_ml_replenishment_product_id', 'ml_replenishment', ['product_id'], unique=False)

    op.create_table(
        'ml_po_risk',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('po_id', sa.Integer(), nullable=False),
        sa.Column('run_id', sa.String(length=80), nullable=False),
        sa.Column('expected_lead_days', sa.Float(), nullable=False),
        sa.Column('p50_lead_days', sa.Float(), nullable=False),
        sa.Column('p90_lead_days', sa.Float(), nullable=False),
        sa.Column('p_late', sa.Float(), nullable=False),
        sa.Column('expected_defect_rate', sa.Float(), nullable=False),
        sa.Column('expected_defect_units', sa.Float(), nullable=False),
        sa.Column('p_breach', sa.Float(), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('prediction_source', sa.Enum('REPLAY', 'LIVE', name='po_risk_prediction_source'), nullable=False),
        sa.ForeignKeyConstraint(['po_id'], ['purchase_orders.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_ml_po_risk_po_id', 'ml_po_risk', ['po_id'], unique=False)

    op.create_table(
        'ml_supplier_risk',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('supplier_id', sa.Integer(), nullable=False),
        sa.Column('run_id', sa.String(length=80), nullable=False),
        sa.Column('risk_percentile', sa.Float(), nullable=False),
        sa.Column('band', sa.Enum('GREEN', 'AMBER', 'RED', name='supplier_risk_band'), nullable=False),
        sa.Column('contributions', sa.JSON(), nullable=False),
        sa.Column('trend', sa.JSON(), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('prediction_source', sa.Enum('REPLAY', 'LIVE', name='supplier_risk_prediction_source'), nullable=False),
        sa.ForeignKeyConstraint(['supplier_id'], ['suppliers.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_ml_supplier_risk_supplier_id', 'ml_supplier_risk', ['supplier_id'], unique=False)

    op.create_table(
        'ml_spend_forecast',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('run_id', sa.String(length=80), nullable=False),
        sa.Column('month', sa.String(length=16), nullable=False),
        sa.Column('category', sa.String(length=64), nullable=False),
        sa.Column('forecast_spend', sa.Float(), nullable=False),
        sa.Column('ci_low', sa.Float(), nullable=False),
        sa.Column('ci_high', sa.Float(), nullable=False),
        sa.Column('currency', sa.String(length=12), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('prediction_source', sa.Enum('REPLAY', 'LIVE', name='spend_prediction_source'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )

    op.create_table(
        'ml_price_anomalies',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('po_id', sa.Integer(), nullable=False),
        sa.Column('po_item_id', sa.Integer(), nullable=True),
        sa.Column('run_id', sa.String(length=80), nullable=False),
        sa.Column('anomaly_score', sa.Float(), nullable=False),
        sa.Column('reason', sa.String(length=120), nullable=False),
        sa.Column('unit_price', sa.Float(), nullable=False),
        sa.Column('reference_price', sa.Float(), nullable=False),
        sa.Column('quantity', sa.Float(), nullable=False),
        sa.Column('disposition', sa.Enum('PENDING', 'CONFIRMED', 'FALSE_POSITIVE', name='anomaly_disposition'), nullable=False),
        sa.Column('disposition_note', sa.String(length=500), nullable=True),
        sa.Column('disposition_by', sa.String(length=100), nullable=True),
        sa.Column('disposition_by_user_id', sa.Integer(), nullable=True),
        sa.Column('disposition_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('prediction_source', sa.Enum('REPLAY', 'LIVE', name='anomaly_prediction_source'), nullable=False),
        sa.ForeignKeyConstraint(['po_id'], ['purchase_orders.id']),
        sa.ForeignKeyConstraint(['po_item_id'], ['purchase_order_items.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_ml_price_anomalies_po_id', 'ml_price_anomalies', ['po_id'], unique=False)


def downgrade() -> None:
    op.drop_table('ml_price_anomalies')
    op.drop_table('ml_spend_forecast')
    op.drop_table('ml_supplier_risk')
    op.drop_table('ml_po_risk')
    op.drop_table('ml_replenishment')
    op.drop_table('ml_demand_forecast')
