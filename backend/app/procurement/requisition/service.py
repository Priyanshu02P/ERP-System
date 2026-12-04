from datetime import date
from typing import List, Optional

from sqlalchemy.orm import Session

from app.procurement.requisition.models import PurchaseRequisition, PurchaseRequisitionItem
from app.shared.enums import PRStatus
from app.shared.mixins import utcnow
from app.procurement.requisition.repository import PurchaseRequisitionRepository
from app.master_data.product.repository import ProductRepository
from app.procurement.requisition.schemas import (
    PurchaseRequisitionCreate,
    PurchaseRequisitionUpdate,
    PurchaseRequisitionItemCreate,
)
from app.shared.base_service import BaseService
from app.shared.exceptions import ConflictError, ValidationError, NotFoundError
from app.shared.security.identity import enforce_sod, resolve_actor_identity
from app.shared.security.policy import Principal
from app.wms.inventory.service import InventoryService
from app.shared.transaction_logger import log_transaction, TransactionAction


class PurchaseRequisitionService(BaseService[PurchaseRequisition]):
    """
    First step of the procurement chain: an internal ask to buy something,
    raised by a department before any supplier is involved.

    State machine: DRAFT -> PENDING_APPROVAL -> APPROVED/REJECTED.
    CONVERTED/CLOSED are set by later phases (RFQ/PO), not this service.
    """

    def __init__(self, db: Session):
        self.repository: PurchaseRequisitionRepository = PurchaseRequisitionRepository(db)
        self.product_repository = ProductRepository(db)
        self.inventory_service = InventoryService(db)
        super().__init__(self.repository, entity_name="PurchaseRequisition")

    def validate_product(self, product_id: int) -> None:
        if not self.product_repository.exists(product_id):
            raise ValidationError(f"Product with id={product_id} does not exist")

    def _generate_pr_number(self) -> str:
        year = date.today().year
        count = self.repository.count_for_year(year)
        return f"PR-{year}-{count + 1:05d}"

    def _build_item(self, item: PurchaseRequisitionItemCreate) -> PurchaseRequisitionItem:
        self.validate_product(item.product_id)
        snapshot = self.inventory_service.get_available_stock(item.product_id)
        return PurchaseRequisitionItem(
            product_id=item.product_id,
            quantity=item.quantity,
            notes=item.notes,
            current_stock_snapshot=snapshot,
        )

    @staticmethod
    def _owner_filter(actor: Optional[Principal], perm: str) -> Optional[int]:
        if actor is not None and actor.is_own_only(perm):
            return actor.user_id if actor.user_id is not None else -1
        return None

    def _get_scoped(self, pr_id: int, perm: str, actor: Optional[Principal] = None) -> PurchaseRequisition:
        pr = self.get(pr_id)
        owner_id = self._owner_filter(actor, perm)
        if owner_id is not None and pr.raised_by_user_id != owner_id:
            # Return 404 (not 403) to avoid leaking existence of other users' PRs.
            raise NotFoundError(f"PurchaseRequisition with id={pr_id} not found")
        return pr

    def get_pr(self, pr_id: int, actor: Optional[Principal] = None) -> PurchaseRequisition:
        return self._get_scoped(pr_id, "pr:read", actor=actor)

    def create_pr(self, data: PurchaseRequisitionCreate, actor: Optional[Principal] = None) -> PurchaseRequisition:
        raised_by_name, raised_by_user_id = resolve_actor_identity(
            data.raised_by,
            field_name="raised_by",
            entity="PurchaseRequisition",
            actor=actor,
        )
        pr = PurchaseRequisition(
            pr_number=self._generate_pr_number(),
            status=PRStatus.DRAFT,
            priority=data.priority,
            department=data.department,
            raised_by=raised_by_name,
            raised_by_user_id=raised_by_user_id,
            required_by_date=data.required_by_date,
            reason=data.reason,
            linked_sales_order=data.linked_sales_order,
            source=data.source,
        )
        pr.items = [self._build_item(item) for item in data.items]
        created = self.repository.create(pr)
        log_transaction(
            TransactionAction.PR_CREATE,
            "PurchaseRequisition",
            created.id,
            {
                "pr_number": created.pr_number,
                "department": created.department,
                "item_count": len(created.items),
                "source": created.source.value,
            },
        )
        return created

    def update_pr(
        self, pr_id: int, data: PurchaseRequisitionUpdate, actor: Optional[Principal] = None
    ) -> PurchaseRequisition:
        pr = self._get_scoped(pr_id, "pr:edit", actor=actor)
        if pr.status != PRStatus.DRAFT:
            raise ConflictError("Only a DRAFT purchase requisition can be edited")
        payload = data.model_dump(exclude_unset=True)
        for field, value in payload.items():
            setattr(pr, field, value)
        return self.repository.update(pr)

    def delete_pr(self, pr_id: int, actor: Optional[Principal] = None) -> None:
        pr = self._get_scoped(pr_id, "pr:delete", actor=actor)
        if pr.status != PRStatus.DRAFT:
            raise ConflictError(
                f"Cannot delete a PR in status {pr.status.value}; only DRAFT PRs can be deleted "
                "(reject it instead if it's already submitted)"
            )
        log_transaction(TransactionAction.PR_DELETE, "PurchaseRequisition", pr.id, {"pr_number": pr.pr_number})
        self.repository.delete(pr)

    def add_item(
        self, pr_id: int, item: PurchaseRequisitionItemCreate, actor: Optional[Principal] = None
    ) -> PurchaseRequisition:
        pr = self._get_scoped(pr_id, "pr:edit", actor=actor)
        if pr.status != PRStatus.DRAFT:
            raise ConflictError("Items can only be added while the PR is in DRAFT status")
        pr.items.append(self._build_item(item))
        updated = self.repository.update(pr)
        log_transaction(
            TransactionAction.PR_ITEM_ADD,
            "PurchaseRequisition",
            pr.id,
            {"pr_number": pr.pr_number, "product_id": item.product_id, "quantity": item.quantity},
        )
        return updated

    def remove_item(self, pr_id: int, item_id: int, actor: Optional[Principal] = None) -> PurchaseRequisition:
        pr = self._get_scoped(pr_id, "pr:edit", actor=actor)
        if pr.status != PRStatus.DRAFT:
            raise ConflictError("Items can only be removed while the PR is in DRAFT status")
        item = next((i for i in pr.items if i.id == item_id), None)
        if item is None:
            raise NotFoundError(f"Item id={item_id} not found on PurchaseRequisition id={pr_id}")
        if len(pr.items) <= 1:
            raise ValidationError("A purchase requisition must have at least one item")
        pr.items.remove(item)
        updated = self.repository.update(pr)
        log_transaction(
            TransactionAction.PR_ITEM_REMOVE,
            "PurchaseRequisition",
            pr.id,
            {"pr_number": pr.pr_number, "item_id": item_id},
        )
        return updated

    def submit(self, pr_id: int, actor: Optional[Principal] = None) -> PurchaseRequisition:
        pr = self._get_scoped(pr_id, "pr:submit", actor=actor)
        if pr.status != PRStatus.DRAFT:
            raise ConflictError(f"Cannot submit a PR in status {pr.status.value}; it must be DRAFT")
        if not pr.items:
            raise ValidationError("Cannot submit a purchase requisition with no items")
        pr.status = PRStatus.PENDING_APPROVAL
        updated = self.repository.update(pr)
        log_transaction(TransactionAction.PR_SUBMIT, "PurchaseRequisition", pr.id, {"pr_number": pr.pr_number})
        return updated

    def approve(
        self, pr_id: int, approved_by: Optional[str] = None, actor: Optional[Principal] = None
    ) -> PurchaseRequisition:
        pr = self.get(pr_id)
        if pr.status != PRStatus.PENDING_APPROVAL:
            raise ConflictError(
                f"Cannot approve a PR in status {pr.status.value}; it must be PENDING_APPROVAL"
            )
        enforce_sod(
            rule="SoD-1",
            conflicting_user_id=pr.raised_by_user_id,
            entity="PurchaseRequisition",
            entity_id=pr.id,
            message="Segregation of duties violation: you cannot approve a requisition you raised.",
            actor=actor,
        )
        approver_name, approver_user_id = resolve_actor_identity(
            approved_by,
            field_name="approved_by",
            entity="PurchaseRequisition",
            entity_id=pr.id,
            actor=actor,
        )
        pr.status = PRStatus.APPROVED
        pr.approved_by = approver_name
        pr.approved_by_user_id = approver_user_id
        pr.approved_at = utcnow()
        updated = self.repository.update(pr)
        log_transaction(
            TransactionAction.PR_APPROVE,
            "PurchaseRequisition",
            pr.id,
            {"pr_number": pr.pr_number, "approved_by": approver_name},
        )
        return updated

    def reject(
        self,
        pr_id: int,
        rejected_by: Optional[str] = None,
        rejection_reason: str = "",
        actor: Optional[Principal] = None,
    ) -> PurchaseRequisition:
        pr = self.get(pr_id)
        if pr.status != PRStatus.PENDING_APPROVAL:
            raise ConflictError(
                f"Cannot reject a PR in status {pr.status.value}; it must be PENDING_APPROVAL"
            )
        enforce_sod(
            rule="SoD-1",
            conflicting_user_id=pr.raised_by_user_id,
            entity="PurchaseRequisition",
            entity_id=pr.id,
            message="Segregation of duties violation: you cannot reject a requisition you raised.",
            actor=actor,
        )
        rejector_name, rejector_user_id = resolve_actor_identity(
            rejected_by,
            field_name="rejected_by",
            entity="PurchaseRequisition",
            entity_id=pr.id,
            actor=actor,
        )
        pr.status = PRStatus.REJECTED
        pr.rejected_by = rejector_name
        pr.rejected_by_user_id = rejector_user_id
        pr.rejected_at = utcnow()
        pr.rejection_reason = rejection_reason
        updated = self.repository.update(pr)
        log_transaction(
            TransactionAction.PR_REJECT,
            "PurchaseRequisition",
            pr.id,
            {"pr_number": pr.pr_number, "rejected_by": rejector_name, "reason": rejection_reason},
        )
        return updated

    def list_prs(
        self,
        *,
        skip: int = 0,
        limit: int = 100,
        status: Optional[PRStatus] = None,
        department: Optional[str] = None,
        actor: Optional[Principal] = None,
    ) -> List[PurchaseRequisition]:
        owner_id = self._owner_filter(actor, "pr:read")
        if status:
            return self.repository.get_by_status(status, owner_user_id=owner_id)
        if department:
            return self.repository.get_by_department(department, owner_user_id=owner_id)
        return self.repository.paginate_owned(skip=skip, limit=limit, owner_user_id=owner_id)

    def get_by_status(self, status: PRStatus) -> List[PurchaseRequisition]:
        return self.repository.get_by_status(status)

    def get_by_department(self, department: str) -> List[PurchaseRequisition]:
        return self.repository.get_by_department(department)
