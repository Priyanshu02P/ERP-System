from typing import Any, List, Optional, TYPE_CHECKING

from sqlalchemy import Enum as SAEnum, ForeignKey, Integer, JSON, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.connection import Base
from app.shared.enums import MachineStatus, PredictionSource
from app.shared.mixins import IDMixin, TimestampMixin

if TYPE_CHECKING:
    from app.master_data.product.models import Product


class Machine(Base, IDMixin, TimestampMixin):
    """Plant equipment tracked for predictive maintenance (RUL)."""

    __tablename__ = "machines"

    code: Mapped[str] = mapped_column(String(40), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    plant: Mapped[str] = mapped_column(String(120), nullable=False, default="Main Plant")
    cycle_unit: Mapped[str] = mapped_column(String(30), nullable=False, default="cycles")
    provider: Mapped[PredictionSource] = mapped_column(
        SAEnum(PredictionSource, name="machine_provider"),
        nullable=False,
        default=PredictionSource.REPLAY,
    )
    engine_unit: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    trajectory_ref: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    post_service_trajectory_ref: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    sensor_labels: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    replay_cursor: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[MachineStatus] = mapped_column(
        SAEnum(MachineStatus, name="machine_status"),
        nullable=False,
        default=MachineStatus.ACTIVE,
    )

    spare_parts: Mapped[List["MachineSparePart"]] = relationship(
        back_populates="machine", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Machine id={self.id} code={self.code} status={self.status}>"


class MachineSparePart(Base, IDMixin, TimestampMixin):
    """Bill-of-materials spare parts required to service a Machine."""

    __tablename__ = "machine_spare_parts"
    __table_args__ = (
        UniqueConstraint("machine_id", "product_id", name="uq_machine_spare_part"),
    )

    machine_id: Mapped[int] = mapped_column(ForeignKey("machines.id"), nullable=False, index=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False)
    qty_per_service: Mapped[float] = mapped_column(Numeric(14, 3), nullable=False)

    machine: Mapped["Machine"] = relationship(back_populates="spare_parts")
    product: Mapped["Product"] = relationship()
