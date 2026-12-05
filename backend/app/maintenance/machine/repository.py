from typing import List, Optional

from sqlalchemy.orm import Session

from app.maintenance.machine.models import Machine, MachineSparePart
from app.shared.base_repository import BaseRepository


class MachineRepository(BaseRepository[Machine]):
    def __init__(self, db: Session):
        super().__init__(Machine, db)

    def get_by_code(self, code: str) -> Optional[Machine]:
        return self.db.query(Machine).filter(Machine.code == code).first()

    def list_all(self) -> List[Machine]:
        return self.db.query(Machine).order_by(Machine.code.asc()).all()


class MachineSparePartRepository(BaseRepository[MachineSparePart]):
    def __init__(self, db: Session):
        super().__init__(MachineSparePart, db)

    def list_for_machine(self, machine_id: int) -> List[MachineSparePart]:
        return (
            self.db.query(MachineSparePart)
            .filter(MachineSparePart.machine_id == machine_id)
            .order_by(MachineSparePart.id.asc())
            .all()
        )
