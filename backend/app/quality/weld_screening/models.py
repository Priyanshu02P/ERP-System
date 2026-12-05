from datetime import datetime
from typing import Any, List, Optional, TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Enum as SAEnum, Float, ForeignKey, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.connection import Base
from app.shared.enums import PredictionSource, WeldHumanVerdict, WeldScreeningStatus, WeldVerdict
from app.shared.mixins import IDMixin, TimestampMixin

if TYPE_CHECKING:
    from app.quality.inspection.models import QualityInspectionItem
    from app.wms.goods_receipt.models import GoodsReceipt, GoodsReceiptItem


class WeldImage(Base, IDMixin, TimestampMixin):
    """Registered weld photograph stored under ML_ARTIFACTS_DIR."""

    __tablename__ = "weld_images"

    file_ref: Mapped[str] = mapped_column(String(255), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    width: Mapped[int] = mapped_column(Integer, nullable=False, default=640)
    height: Mapped[int] = mapped_column(Integer, nullable=False, default=640)
    grn_id: Mapped[Optional[int]] = mapped_column(ForeignKey("goods_receipts.id"), nullable=True)
    grn_item_id: Mapped[Optional[int]] = mapped_column(ForeignKey("goods_receipt_items.id"), nullable=True)
    gt_label: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    captured_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    grn: Mapped[Optional["GoodsReceipt"]] = relationship()
    grn_item: Mapped[Optional["GoodsReceiptItem"]] = relationship()
    predictions: Mapped[List["WeldPrediction"]] = relationship(
        back_populates="image", cascade="all, delete-orphan", order_by="WeldPrediction.id.desc()"
    )

    def __repr__(self) -> str:
        return f"<WeldImage id={self.id} file_ref={self.file_ref}>"


class WeldPrediction(Base, IDMixin, TimestampMixin):
    """Model inference output for a single WeldImage in a given run."""

    __tablename__ = "weld_predictions"

    image_id: Mapped[int] = mapped_column(ForeignKey("weld_images.id"), nullable=False, index=True)
    image: Mapped["WeldImage"] = relationship(back_populates="predictions")

    run_id: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    pipeline: Mapped[str] = mapped_column(String(64), nullable=False, default="P2_filt")
    verdict: Mapped[WeldVerdict] = mapped_column(
        SAEnum(WeldVerdict, name="weld_verdict"), nullable=False
    )
    p_notok: Mapped[float] = mapped_column(Float, nullable=False)
    verdict_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    sent_to_human: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    s_any: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    boxes: Mapped[List[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    policy_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    prediction_source: Mapped[PredictionSource] = mapped_column(
        SAEnum(PredictionSource, name="weld_prediction_source"), nullable=False, default=PredictionSource.REPLAY
    )


class WeldScreening(Base, IDMixin, TimestampMixin):
    """GRN-line level weld screening session (review-queue wrapper over WeldPredictions)."""

    __tablename__ = "weld_screenings"
    __table_args__ = (
        UniqueConstraint("grn_item_id", "run_id", name="uq_weld_screening_grn_item_run"),
    )

    ws_number: Mapped[str] = mapped_column(String(30), unique=True, index=True, nullable=False)
    grn_id: Mapped[int] = mapped_column(ForeignKey("goods_receipts.id"), nullable=False, index=True)
    grn_item_id: Mapped[int] = mapped_column(ForeignKey("goods_receipt_items.id"), nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[WeldScreeningStatus] = mapped_column(
        SAEnum(WeldScreeningStatus, name="weld_screening_status"),
        nullable=False,
        default=WeldScreeningStatus.PENDING_REVIEW,
    )
    total_images: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pass_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reject_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    review_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    spot_check_image_ids: Mapped[List[int]] = mapped_column(JSON, nullable=False, default=list)
    reviewed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    prediction_source: Mapped[PredictionSource] = mapped_column(
        SAEnum(PredictionSource, name="screening_prediction_source"),
        nullable=False,
        default=PredictionSource.REPLAY,
    )
    reviewed_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    reviewed_by_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    qc_item_id: Mapped[Optional[int]] = mapped_column(ForeignKey("quality_inspection_items.id"), nullable=True)

    grn: Mapped["GoodsReceipt"] = relationship()
    grn_item: Mapped["GoodsReceiptItem"] = relationship()
    qc_item: Mapped[Optional["QualityInspectionItem"]] = relationship()
    reviews: Mapped[List["WeldReview"]] = relationship(
        back_populates="screening", cascade="all, delete-orphan"
    )


class WeldReview(Base, IDMixin, TimestampMixin):
    """Human review verdict for one image in a WeldScreening."""

    __tablename__ = "weld_reviews"
    __table_args__ = (
        UniqueConstraint("screening_id", "image_id", name="uq_weld_review_screening_image"),
    )

    screening_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("weld_screenings.id"), nullable=True, index=True
    )
    image_id: Mapped[int] = mapped_column(ForeignKey("weld_images.id"), nullable=False, index=True)
    human_verdict: Mapped[WeldHumanVerdict] = mapped_column(
        SAEnum(WeldHumanVerdict, name="weld_human_verdict"), nullable=False
    )
    agrees_with_ai: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    comment: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    reviewer: Mapped[str] = mapped_column(String(100), nullable=False)
    reviewer_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    screening: Mapped[Optional["WeldScreening"]] = relationship(back_populates="reviews")
    image: Mapped["WeldImage"] = relationship()
