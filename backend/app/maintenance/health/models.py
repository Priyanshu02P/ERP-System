from typing import List, Optional

from sqlalchemy import Boolean, Enum as SAEnum, Float, ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.connection import Base
from app.shared.enums import ConfidenceTier, HealthTier, PredictionSource
from app.shared.mixins import IDMixin, TimestampMixin


class MachineHealthSnapshot(Base, IDMixin, TimestampMixin):
    """Per-cycle RUL & failure-probability snapshot for a Machine."""

    __tablename__ = "machine_health_snapshots"

    machine_id: Mapped[int] = mapped_column(ForeignKey("machines.id"), nullable=False, index=True)
    cycle: Mapped[int] = mapped_column(Integer, nullable=False)
    rul_pred: Mapped[float] = mapped_column(Float, nullable=False)
    rul_spread: Mapped[float] = mapped_column(Float, nullable=False)
    p_fail_30: Mapped[float] = mapped_column(Float, nullable=False)
    tier: Mapped[HealthTier] = mapped_column(
        SAEnum(HealthTier, name="health_tier"), nullable=False
    )
    confidence: Mapped[ConfidenceTier] = mapped_column(
        SAEnum(ConfidenceTier, name="confidence_tier"), nullable=False
    )
    top_sensors: Mapped[List[str]] = mapped_column(JSON, nullable=False, default=list)
    rul_true: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    run_id: Mapped[str] = mapped_column(String(80), nullable=False, default="demo-pm-001")
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    prediction_source: Mapped[PredictionSource] = mapped_column(
        SAEnum(PredictionSource, name="health_prediction_source"),
        nullable=False,
        default=PredictionSource.REPLAY,
    )
