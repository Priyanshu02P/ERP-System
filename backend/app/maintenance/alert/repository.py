from typing import List, Optional

from sqlalchemy import extract
from sqlalchemy.orm import Session

from app.maintenance.alert.models import MaintenanceAlert
from app.shared.base_repository import BaseRepository
from app.shared.enums import HealthTier, MaintAlertStatus

_TERMINAL_STATUSES = (MaintAlertStatus.RESOLVED, MaintAlertStatus.DISMISSED)


class MaintenanceAlertRepository(BaseRepository[MaintenanceAlert]):
    def __init__(self, db: Session):
        super().__init__(MaintenanceAlert, db)

    def count_for_year(self, year: int) -> int:
        return (
            self.db.query(MaintenanceAlert)
            .filter(MaintenanceAlert.ma_number.like(f"MA-{year}-%"))
            .count()
        )

    def get_active_for_machine(self, machine_id: int) -> Optional[MaintenanceAlert]:
        return (
            self.db.query(MaintenanceAlert)
            .filter(
                MaintenanceAlert.machine_id == machine_id,
                ~MaintenanceAlert.status.in_(_TERMINAL_STATUSES),
            )
            .order_by(MaintenanceAlert.id.desc())
            .first()
        )

    def list_filtered(
        self,
        *,
        status: Optional[MaintAlertStatus] = None,
        tier: Optional[HealthTier] = None,
        machine_id: Optional[int] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[MaintenanceAlert]:
        q = self.db.query(MaintenanceAlert)
        if status is not None:
            q = q.filter(MaintenanceAlert.status == status)
        if tier is not None:
            q = q.filter(MaintenanceAlert.tier == tier)
        if machine_id is not None:
            q = q.filter(MaintenanceAlert.machine_id == machine_id)
        return q.order_by(MaintenanceAlert.id.desc()).offset(skip).limit(limit).all()
