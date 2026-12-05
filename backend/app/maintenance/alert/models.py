from datetime import datetime
from typing import Optional, TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Enum as SAEnum, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.connection import Base
from app.shared.enums import ConfidenceTier, HealthTier, MaintAlertStatus
from app.shared.mixins import IDMixin, TimestampMixin

if TYPE_CHECKING:
    from app.maintenance.health.models import MachineHealthSnapshot
    from app.maintenance.machine.models import Machine


class MaintenanceAlert(Base, IDMixin, TimestampMixin):
    """Predictive maintenance alert opened/escalated from a MachineHealthSnapshot."""

    __tablename__ = "maintenance_alerts"

    ma_number: Mapped[str] = mapped_column(String(30), unique=True, index=True, nullable=False)
    machine_id: Mapped[int] = mapped_column(ForeignKey("machines.id"), nullable=False, index=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("machine_health_snapshots.id"), nullable=False)
    tier: Mapped[HealthTier] = mapped_column(
        SAEnum(HealthTier, name="alert_health_tier"), nullable=False
    )
    confidence: Mapped[ConfidenceTier] = mapped_column(
        SAEnum(ConfidenceTier, name="alert_confidence_tier"), nullable=False
    )
    needs_verification: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[MaintAlertStatus] = mapped_column(
        SAEnum(MaintAlertStatus, name="maint_alert_status"),
        nullable=False,
        default=MaintAlertStatus.OPEN,
    )

    ack_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    ack_by_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    ack_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    dismiss_reason: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    dismiss_proposed_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    dismiss_proposed_by_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    dismiss_proposed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    dismiss_approved_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    dismiss_approved_by_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    dismiss_approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    machine: Mapped["Machine"] = relationship()
    snapshot: Mapped["MachineHealthSnapshot"] = relationship()
