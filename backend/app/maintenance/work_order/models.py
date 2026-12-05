from datetime import date, datetime
from typing import Optional, TYPE_CHECKING

from sqlalchemy import Date, DateTime, Enum as SAEnum, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.connection import Base
from app.shared.enums import WorkOrderStatus
from app.shared.mixins import IDMixin, TimestampMixin

if TYPE_CHECKING:
    from app.maintenance.alert.models import MaintenanceAlert
    from app.maintenance.machine.models import Machine
    from app.procurement.requisition.models import PurchaseRequisition


class MaintenanceWorkOrder(Base, IDMixin, TimestampMixin):
    """Maintenance work order linked to a Machine and optionally a MaintenanceAlert."""

    __tablename__ = "maintenance_work_orders"

    mwo_number: Mapped[str] = mapped_column(String(30), unique=True, index=True, nullable=False)
    alert_id: Mapped[Optional[int]] = mapped_column(ForeignKey("maintenance_alerts.id"), nullable=True)
    machine_id: Mapped[int] = mapped_column(ForeignKey("machines.id"), nullable=False, index=True)
    status: Mapped[WorkOrderStatus] = mapped_column(
        SAEnum(WorkOrderStatus, name="work_order_status"),
        nullable=False,
        default=WorkOrderStatus.PLANNED,
    )
    scheduled_for: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    parts_pr_id: Mapped[Optional[int]] = mapped_column(ForeignKey("purchase_requisitions.id"), nullable=True)

    created_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    created_by_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    started_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    started_by_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    completed_by_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)

    alert: Mapped[Optional["MaintenanceAlert"]] = relationship()
    machine: Mapped["Machine"] = relationship()
    parts_pr: Mapped[Optional["PurchaseRequisition"]] = relationship()
