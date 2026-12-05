"""add weld screening tables

Revision ID: p3_01_weld_screening
Revises: p3_00_model_registry
Create Date: 2026-12-05 06:31:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'p3_01_weld_screening'
down_revision: Union[str, None] = 'p3_00_model_registry'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'weld_images',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('file_ref', sa.String(length=255), nullable=False),
        sa.Column('sha256', sa.String(length=64), nullable=False),
        sa.Column('width', sa.Integer(), nullable=False),
        sa.Column('height', sa.Integer(), nullable=False),
        sa.Column('grn_id', sa.Integer(), nullable=True),
        sa.Column('grn_item_id', sa.Integer(), nullable=True),
        sa.Column('gt_label', sa.String(length=32), nullable=True),
        sa.Column('captured_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['grn_id'], ['goods_receipts.id']),
        sa.ForeignKeyConstraint(['grn_item_id'], ['goods_receipt_items.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_weld_images_sha256', 'weld_images', ['sha256'], unique=False)

    op.create_table(
        'weld_predictions',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('image_id', sa.Integer(), nullable=False),
        sa.Column('run_id', sa.String(length=80), nullable=False),
        sa.Column('pipeline', sa.String(length=64), nullable=False),
        sa.Column('verdict', sa.Enum('PASS', 'REJECT', 'REVIEW', name='weld_verdict'), nullable=False),
        sa.Column('p_notok', sa.Float(), nullable=False),
        sa.Column('verdict_confidence', sa.Float(), nullable=False),
        sa.Column('sent_to_human', sa.Boolean(), nullable=False),
        sa.Column('s_any', sa.Float(), nullable=False),
        sa.Column('boxes', sa.JSON(), nullable=False),
        sa.Column('policy_hash', sa.String(length=64), nullable=True),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('prediction_source', sa.Enum('REPLAY', 'LIVE', name='weld_prediction_source'), nullable=False),
        sa.ForeignKeyConstraint(['image_id'], ['weld_images.id']),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_weld_predictions_image_id', 'weld_predictions', ['image_id'], unique=False)
    op.create_index('ix_weld_predictions_run_id', 'weld_predictions', ['run_id'], unique=False)

    op.create_table(
        'weld_screenings',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ws_number', sa.String(length=30), nullable=False),
        sa.Column('grn_id', sa.Integer(), nullable=False),
        sa.Column('grn_item_id', sa.Integer(), nullable=False),
        sa.Column('run_id', sa.String(length=80), nullable=False),
        sa.Column('status', sa.Enum('PENDING_REVIEW', 'IN_REVIEW', 'REVIEWED', name='weld_screening_status'), nullable=False),
        sa.Column('total_images', sa.Integer(), nullable=False),
        sa.Column('pass_count', sa.Integer(), nullable=False),
        sa.Column('reject_count', sa.Integer(), nullable=False),
        sa.Column('review_count', sa.Integer(), nullable=False),
        sa.Column('spot_check_image_ids', sa.JSON(), nullable=False),
        sa.Column('reviewed_count', sa.Integer(), nullable=False),
        sa.Column('is_simulated', sa.Boolean(), nullable=False),
        sa.Column('prediction_source', sa.Enum('REPLAY', 'LIVE', name='screening_prediction_source'), nullable=False),
        sa.Column('reviewed_by', sa.String(length=100), nullable=True),
        sa.Column('reviewed_by_user_id', sa.Integer(), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('qc_item_id', sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(['grn_id'], ['goods_receipts.id']),
        sa.ForeignKeyConstraint(['grn_item_id'], ['goods_receipt_items.id']),
        sa.ForeignKeyConstraint(['qc_item_id'], ['quality_inspection_items.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('grn_item_id', 'run_id', name='uq_weld_screening_grn_item_run'),
    )
    op.create_index('ix_weld_screenings_ws_number', 'weld_screenings', ['ws_number'], unique=True)
    op.create_index('ix_weld_screenings_grn_id', 'weld_screenings', ['grn_id'], unique=False)
    op.create_index('ix_weld_screenings_grn_item_id', 'weld_screenings', ['grn_item_id'], unique=False)

    op.create_table(
        'weld_reviews',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('screening_id', sa.Integer(), nullable=True),
        sa.Column('image_id', sa.Integer(), nullable=False),
        sa.Column('human_verdict', sa.Enum('OK', 'NOT_OK', name='weld_human_verdict'), nullable=False),
        sa.Column('agrees_with_ai', sa.Boolean(), nullable=True),
        sa.Column('comment', sa.String(length=500), nullable=True),
        sa.Column('reviewer', sa.String(length=100), nullable=False),
        sa.Column('reviewer_user_id', sa.Integer(), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['image_id'], ['weld_images.id']),
        sa.ForeignKeyConstraint(['screening_id'], ['weld_screenings.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('screening_id', 'image_id', name='uq_weld_review_screening_image'),
    )
    op.create_index('ix_weld_reviews_screening_id', 'weld_reviews', ['screening_id'], unique=False)
    op.create_index('ix_weld_reviews_image_id', 'weld_reviews', ['image_id'], unique=False)


def downgrade() -> None:
    op.drop_table('weld_reviews')
    op.drop_table('weld_screenings')
    op.drop_table('weld_predictions')
    op.drop_table('weld_images')
