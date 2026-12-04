from typing import List, Optional

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.procurement.requisition.models import PurchaseRequisition
from app.shared.enums import PRStatus
from app.shared.base_repository import BaseRepository


class PurchaseRequisitionRepository(BaseRepository[PurchaseRequisition]):
    def __init__(self, db: Session):
        super().__init__(PurchaseRequisition, db)

    def count_for_year(self, year: int) -> int:
        return (
            self.db.query(func.count(PurchaseRequisition.id))
            .filter(PurchaseRequisition.pr_number.like(f"PR-{year}-%"))
            .scalar()
            or 0
        )

    def get_by_status(self, status: PRStatus, owner_user_id: Optional[int] = None) -> List[PurchaseRequisition]:
        q = self.db.query(PurchaseRequisition).filter(PurchaseRequisition.status == status)
        if owner_user_id is not None:
            q = q.filter(PurchaseRequisition.raised_by_user_id == owner_user_id)
        return q.all()

    def get_by_department(self, department: str, owner_user_id: Optional[int] = None) -> List[PurchaseRequisition]:
        q = self.db.query(PurchaseRequisition).filter(PurchaseRequisition.department == department)
        if owner_user_id is not None:
            q = q.filter(PurchaseRequisition.raised_by_user_id == owner_user_id)
        return q.all()

    def paginate_owned(self, skip: int = 0, limit: int = 100, owner_user_id: Optional[int] = None) -> List[PurchaseRequisition]:
        q = self.db.query(PurchaseRequisition)
        if owner_user_id is not None:
            q = q.filter(PurchaseRequisition.raised_by_user_id == owner_user_id)
        return q.offset(skip).limit(limit).all()
