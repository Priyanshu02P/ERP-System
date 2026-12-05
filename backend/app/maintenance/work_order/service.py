from datetime import date, timedelta
from typing import List, Optional

from sqlalchemy.orm import Session

from app.maintenance.alert.repository import MaintenanceAlertRepository, _TERMINAL_STATUSES
from app.maintenance.health.repository import HealthSnapshotRepository
from app.maintenance.machine.repository import MachineRepository, MachineSparePartRepository
from app.maintenance.machine.service import MachineService
from app.maintenance.work_order.models import MaintenanceWorkOrder
from app.maintenance.work_order.repository import WorkOrderRepository
from app.maintenance.work_order.schemas import (
    MaintenanceKPIsRead,
    WorkOrderCreate,
    WorkOrderRead,
)
from app.procurement.requisition.schemas import (
    PurchaseRequisitionCreate,
    PurchaseRequisitionItemCreate,
    PurchaseRequisitionRead,
)
from app.procurement.requisition.service import PurchaseRequisitionService
from app.shared.base_service import BaseService
from app.shared.enums import (
    HealthTier,
    MachineStatus,
    MaintAlertStatus,
    PRPriority,
    SourceChannel,
    WorkOrderStatus,
)
from app.shared.exceptions import ConflictError, ValidationError
from app.shared.mixins import utcnow
from app.shared.security.identity import resolve_actor_identity
from app.shared.security.policy import Principal
from app.shared.transaction_logger import TransactionAction, log_transaction
from app.wms.inventory.service import InventoryService


class WorkOrderService(BaseService[MaintenanceWorkOrder]):
    """Manages maintenance work orders, spare-part draft PRs, and post-service health recovery."""

    def __init__(self, db: Session):
        self.db = db
        self.repository = WorkOrderRepository(db)
        self.machine_repo = MachineRepository(db)
        self.spare_part_repo = MachineSparePartRepository(db)
        self.alert_repo = MaintenanceAlertRepository(db)
        self.health_repo = HealthSnapshotRepository(db)
        super().__init__(self.repository, entity_name="MaintenanceWorkOrder")

    def _generate_mwo_number(self) -> str:
        year = date.today().year
        count = self.repository.count_for_year(year)
        return f"MWO-{year}-{count + 1:05d}"

    @staticmethod
    def to_read(wo: MaintenanceWorkOrder) -> WorkOrderRead:
        return WorkOrderRead(
            id=wo.id,
            mwo_number=wo.mwo_number,
            alert_id=wo.alert_id,
            machine_id=wo.machine_id,
            status=wo.status,
            scheduled_for=wo.scheduled_for,
            parts_pr_id=wo.parts_pr_id,
            created_by=wo.created_by,
            created_by_user_id=wo.created_by_user_id,
            started_by=wo.started_by,
            started_at=wo.started_at,
            completed_by=wo.completed_by,
            completed_at=wo.completed_at,
            notes=wo.notes,
            created_at=wo.created_at,
            updated_at=wo.updated_at,
            machine_code=wo.machine.code if wo.machine else None,
            machine_name=wo.machine.name if wo.machine else None,
            alert_ma_number=wo.alert.ma_number if wo.alert else None,
            parts_pr_number=wo.parts_pr.pr_number if wo.parts_pr else None,
        )

    def list_work_orders(
        self,
        *,
        status: Optional[WorkOrderStatus] = None,
        machine_id: Optional[int] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[WorkOrderRead]:
        rows = self.repository.list_filtered(
            status=status, machine_id=machine_id, skip=skip, limit=limit
        )
        return [self.to_read(r) for r in rows]

    def get_work_order(self, wo_id: int) -> WorkOrderRead:
        return self.to_read(self.get(wo_id))

    def create_work_order(
        self, data: WorkOrderCreate, actor: Optional[Principal] = None
    ) -> WorkOrderRead:
        machine = self.machine_repo.get(data.machine_id)
        if machine is None:
            raise ValidationError(f"Machine with id={data.machine_id} does not exist")

        alert = None
        if data.alert_id is not None:
            alert = self.alert_repo.get(data.alert_id)
            if alert is None:
                raise ValidationError(f"MaintenanceAlert with id={data.alert_id} does not exist")
            if alert.machine_id != machine.id:
                raise ValidationError("Alert does not belong to the specified machine")
            if alert.status in _TERMINAL_STATUSES:
                raise ConflictError(f"Cannot create work order from terminal alert ({alert.status.value}).")

        creator_name, creator_user_id = resolve_actor_identity(
            None if actor is not None else "engineer",
            field_name="created_by",
            entity="MaintenanceWorkOrder",
            actor=actor,
        )

        wo = MaintenanceWorkOrder(
            mwo_number=self._generate_mwo_number(),
            alert_id=data.alert_id,
            machine_id=machine.id,
            status=WorkOrderStatus.PLANNED,
            scheduled_for=data.scheduled_for,
            created_by=creator_name,
            created_by_user_id=creator_user_id,
            notes=data.notes,
        )
        created = self.repository.create(wo)

        if alert is not None:
            alert.status = MaintAlertStatus.WO_CREATED
            self.alert_repo.update(alert)

        log_transaction(
            TransactionAction.MWO_CREATE,
            "MaintenanceWorkOrder",
            created.id,
            {
                "mwo_number": created.mwo_number,
                "machine_code": machine.code,
                "alert_id": created.alert_id,
            },
        )
        return self.to_read(created)

    def start_work_order(self, wo_id: int, actor: Optional[Principal] = None) -> WorkOrderRead:
        wo = self.get(wo_id)
        if wo.status != WorkOrderStatus.PLANNED:
            raise ConflictError(f"Cannot start work order in status {wo.status.value}; it must be PLANNED.")

        starter_name, starter_user_id = resolve_actor_identity(
            None if actor is not None else "engineer",
            field_name="started_by",
            entity="MaintenanceWorkOrder",
            entity_id=wo.id,
            actor=actor,
        )
        wo.status = WorkOrderStatus.IN_PROGRESS
        wo.started_by = starter_name
        wo.started_by_user_id = starter_user_id
        wo.started_at = utcnow()
        updated = self.repository.update(wo)

        machine = self.machine_repo.get(wo.machine_id)
        if machine is not None:
            machine.status = MachineStatus.MAINTENANCE
            self.machine_repo.update(machine)

        log_transaction(
            TransactionAction.MWO_START,
            "MaintenanceWorkOrder",
            wo.id,
            {"mwo_number": wo.mwo_number, "started_by": starter_name},
        )
        return self.to_read(updated)

    def complete_work_order(
        self,
        wo_id: int,
        notes: Optional[str] = None,
        actor: Optional[Principal] = None,
    ) -> WorkOrderRead:
        wo = self.get(wo_id)
        if wo.status not in (WorkOrderStatus.PLANNED, WorkOrderStatus.IN_PROGRESS):
            raise ConflictError(
                f"Cannot complete work order in status {wo.status.value}; it is already COMPLETED."
            )

        completer_name, completer_user_id = resolve_actor_identity(
            None if actor is not None else "engineer",
            field_name="completed_by",
            entity="MaintenanceWorkOrder",
            entity_id=wo.id,
            actor=actor,
        )
        wo.status = WorkOrderStatus.COMPLETED
        wo.completed_by = completer_name
        wo.completed_by_user_id = completer_user_id
        wo.completed_at = utcnow()
        if notes:
            wo.notes = notes
        updated = self.repository.update(wo)

        # Resolve linked alert (and any open active alert for this machine)
        now = utcnow()
        if wo.alert_id is not None:
            alert = self.alert_repo.get(wo.alert_id)
            if alert is not None and alert.status not in _TERMINAL_STATUSES:
                alert.status = MaintAlertStatus.RESOLVED
                alert.resolved_at = now
                self.alert_repo.update(alert)
        active_alert = self.alert_repo.get_active_for_machine(wo.machine_id)
        if active_alert is not None:
            active_alert.status = MaintAlertStatus.RESOLVED
            active_alert.resolved_at = now
            self.alert_repo.update(active_alert)

        machine = self.machine_repo.get(wo.machine_id)
        if machine is not None:
            machine.status = MachineStatus.ACTIVE
            self.machine_repo.update(machine)
            MachineService(self.db).reset_post_service_health(machine.id)

        log_transaction(
            TransactionAction.MWO_COMPLETE,
            "MaintenanceWorkOrder",
            wo.id,
            {"mwo_number": wo.mwo_number, "completed_by": completer_name},
        )
        return self.to_read(updated)

    def create_spare_parts_requisition(
        self, wo_id: int, actor: Optional[Principal] = None
    ) -> PurchaseRequisitionRead:
        wo = self.get(wo_id)
        if wo.parts_pr_id is not None:
            raise ConflictError(
                f"Work order {wo.mwo_number} already has spare-parts PR id={wo.parts_pr_id}."
            )
        parts = self.spare_part_repo.list_for_machine(wo.machine_id)
        if not parts:
            raise ValidationError(
                f"Machine {wo.machine.code if wo.machine else wo.machine_id} has no spare parts configured."
            )

        inv_service = InventoryService(self.db)
        pr_items: List[PurchaseRequisitionItemCreate] = []
        for part in parts:
            available = inv_service.get_available_stock(part.product_id)
            net_qty = max(0.0, round(float(part.qty_per_service) - available, 3))
            if net_qty > 0:
                pr_items.append(
                    PurchaseRequisitionItemCreate(
                        product_id=part.product_id,
                        quantity=net_qty,
                        notes=f"Spare part for {wo.mwo_number} (needed {float(part.qty_per_service)}, avail {available})",
                    )
                )

        if not pr_items:
            raise ConflictError(
                "All required spare parts already have sufficient available stock; no PR needed."
            )

        machine_code = wo.machine.code if wo.machine else f"Machine #{wo.machine_id}"
        pr_service = PurchaseRequisitionService(self.db)
        pr = pr_service.create_pr(
            PurchaseRequisitionCreate(
                priority=PRPriority.URGENT if (wo.alert and wo.alert.tier == HealthTier.CRITICAL) else PRPriority.NORMAL,
                department="Maintenance",
                raised_by=None if actor is not None else "maintenance_engineer",
                required_by_date=wo.scheduled_for or (date.today() + timedelta(days=7)),
                reason=f"Spare parts for {wo.mwo_number} ({machine_code})",
                source=SourceChannel.API,
                items=pr_items,
            ),
            actor=actor,
        )
        wo.parts_pr_id = pr.id
        self.repository.update(wo)
        log_transaction(
            TransactionAction.INSIGHT_PR_CREATE,
            "MaintenanceWorkOrder",
            wo.id,
            {"mwo_number": wo.mwo_number, "pr_id": pr.id, "pr_number": pr.pr_number, "item_count": len(pr_items)},
        )
        return PurchaseRequisitionRead.model_validate(pr)

    def get_kpis(self) -> MaintenanceKPIsRead:
        all_alerts = self.alert_repo.get_all()
        open_alerts = [a for a in all_alerts if a.status not in _TERMINAL_STATUSES]
        by_tier: dict[str, int] = {t.value: 0 for t in HealthTier}
        for a in open_alerts:
            by_tier[a.tier.value] = by_tier.get(a.tier.value, 0) + 1

        machines = self.machine_repo.list_all()
        high_plus_ruls: List[float] = []
        for m in machines:
            snap = self.health_repo.get_latest_for_machine(m.id)
            if snap is not None and snap.tier in (HealthTier.HIGH, HealthTier.CRITICAL):
                high_plus_ruls.append(snap.rul_pred)

        mean_rul = round(sum(high_plus_ruls) / len(high_plus_ruls), 2) if high_plus_ruls else None

        wos = self.repository.get_all()
        open_wos = [w for w in wos if w.status in (WorkOrderStatus.PLANNED, WorkOrderStatus.IN_PROGRESS)]
        today = date.today()
        overdue = [w for w in open_wos if w.scheduled_for is not None and w.scheduled_for < today]

        return MaintenanceKPIsRead(
            open_alerts_by_tier=by_tier,
            open_alerts_total=len(open_alerts),
            machines_high_or_above=len(high_plus_ruls),
            mean_rul_high_plus=mean_rul,
            work_orders_open=len(open_wos),
            work_orders_overdue=len(overdue),
        )
