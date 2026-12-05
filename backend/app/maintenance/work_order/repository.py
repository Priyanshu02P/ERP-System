from typing import List, Optional

from sqlalchemy import extract
from sqlalchemy.orm import Session

from app.maintenance.work_order.models import MaintenanceWorkOrder
from app.shared.base_repository import BaseRepository
from app.shared.enums import WorkOrderStatus


class WorkOrderRepository(BaseRepository[MaintenanceWorkOrder]):
    def __init__(self, db: Session):
        super().__init__(MaintenanceWorkOrder, db)

    def count_for_year(self, year: int) -> int:
        return (
            self.db.query(MaintenanceWorkOrder)
            .filter(MaintenanceWorkOrder.mwo_number.like(f"MWO-{year}-%"))
            .count()
        )

    def list_filtered(
        self,
        *,
        status: Optional[WorkOrderStatus] = None,
        machine_id: Optional[int] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[MaintenanceWorkOrder]:
        q = self.db.query(MaintenanceWorkOrder)
        if status is not None:
            q = q.filter(MaintenanceWorkOrder.status == status)
        if machine_id is not None:
            q = q.filter(MaintenanceWorkOrder.machine_id == machine_id)
        return q.order_by(MaintenanceWorkOrder.id.desc()).offset(skip).limit(limit).all()
