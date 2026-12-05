from datetime import date, datetime
from typing import Any, List, Optional

from sqlalchemy import Boolean, Date, DateTime, Enum as SAEnum, ForeignKey, Integer, JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.connection import Base
from app.shared.enums import MlDocStatus, MlModule, MlRunStatus, PredictionSource
from app.shared.mixins import IDMixin, TimestampMixin


class MlModel(Base, IDMixin, TimestampMixin):
    """Catalog entry for an analytics model documented on the Model Docs page."""

    __tablename__ = "ml_models"

    code: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    module: Mapped[MlModule] = mapped_column(
        SAEnum(MlModule, name="ml_module"), nullable=False
    )
    doc_status: Mapped[MlDocStatus] = mapped_column(
        SAEnum(MlDocStatus, name="ml_doc_status"), nullable=False
    )

    runs: Mapped[List["MlModelRun"]] = relationship(
        back_populates="model", cascade="all, delete-orphan", order_by="MlModelRun.id.desc()"
    )

    def __repr__(self) -> str:
        return f"<MlModel id={self.id} code={self.code} doc_status={self.doc_status}>"


class MlModelRun(Base, IDMixin, TimestampMixin):
    """Tracks one loaded or live model run; one ACTIVE run per model."""

    __tablename__ = "ml_model_runs"
    __table_args__ = (
        UniqueConstraint("model_id", "run_id", "pack_checksum", name="uq_ml_model_run_idempotent"),
    )

    run_id: Mapped[str] = mapped_column(String(80), index=True, nullable=False)
    model_id: Mapped[int] = mapped_column(ForeignKey("ml_models.id"), nullable=False)
    model: Mapped["MlModel"] = relationship(back_populates="runs")

    run_date: Mapped[date] = mapped_column(Date, nullable=False)
    data_through: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    prediction_source: Mapped[PredictionSource] = mapped_column(
        SAEnum(PredictionSource, name="prediction_source"), nullable=False, default=PredictionSource.REPLAY
    )
    source_uri: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    pack_checksum: Mapped[str] = mapped_column(String(64), nullable=False)
    loaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    loaded_by_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[MlRunStatus] = mapped_column(
        SAEnum(MlRunStatus, name="ml_run_status"), nullable=False, default=MlRunStatus.ACTIVE
    )
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)

    def __repr__(self) -> str:
        return f"<MlModelRun id={self.id} run_id={self.run_id} status={self.status}>"
