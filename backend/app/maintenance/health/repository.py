from typing import List, Optional

from sqlalchemy.orm import Session

from app.maintenance.health.models import MachineHealthSnapshot
from app.shared.base_repository import BaseRepository


class HealthSnapshotRepository(BaseRepository[MachineHealthSnapshot]):
    def __init__(self, db: Session):
        super().__init__(MachineHealthSnapshot, db)

    def get_latest_for_machine(self, machine_id: int) -> Optional[MachineHealthSnapshot]:
        return (
            self.db.query(MachineHealthSnapshot)
            .filter(MachineHealthSnapshot.machine_id == machine_id)
            .order_by(MachineHealthSnapshot.id.desc())
            .first()
        )

    def list_for_machine(self, machine_id: int, from_cycle: Optional[int] = None) -> List[MachineHealthSnapshot]:
        q = self.db.query(MachineHealthSnapshot).filter(MachineHealthSnapshot.machine_id == machine_id)
        if from_cycle is not None:
            q = q.filter(MachineHealthSnapshot.cycle >= from_cycle)
        return q.order_by(MachineHealthSnapshot.id.asc()).all()
