"""add ml_models and ml_model_runs tables

Revision ID: p3_00_model_registry
Revises: 9d4c2a1b8e01
Create Date: 2026-12-05 06:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'p3_00_model_registry'
down_revision: Union[str, None] = '9d4c2a1b8e01'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'ml_models',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('code', sa.String(length=64), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('module', sa.Enum('WMS', 'PROCUREMENT', 'QUALITY', 'MAINTENANCE', name='ml_module'), nullable=False),
        sa.Column('doc_status', sa.Enum('RESULTS', 'PARTIAL', 'PENDING', name='ml_doc_status'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code'),
    )
    op.create_index('ix_ml_models_code', 'ml_models', ['code'], unique=True)

    op.create_table(
        'ml_model_runs',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('run_id', sa.String(length=80), nullable=False),
        sa.Column('model_id', sa.Integer(), nullable=False),
        sa.Column('run_date', sa.Date(), nullable=False),
        sa.Column('data_through', sa.String(length=32), nullable=True),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('prediction_source', sa.Enum('REPLAY', 'LIVE', name='prediction_source'), nullable=False),
        sa.Column('source_uri', sa.String(length=255), nullable=True),
        sa.Column('pack_checksum', sa.String(length=64), nullable=False),
        sa.Column('loaded_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('loaded_by_user_id', sa.Integer(), nullable=True),
        sa.Column('status', sa.Enum('ACTIVE', 'SUPERSEDED', name='ml_run_status'), nullable=False),
        sa.Column('metadata_json', sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(['model_id'], ['ml_models.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('model_id', 'run_id', 'pack_checksum', name='uq_ml_model_run_idempotent'),
    )
    op.create_index('ix_ml_model_runs_run_id', 'ml_model_runs', ['run_id'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_ml_model_runs_run_id', table_name='ml_model_runs')
    op.drop_table('ml_model_runs')
    op.drop_index('ix_ml_models_code', table_name='ml_models')
    op.drop_table('ml_models')
