import calendar
import json
from datetime import date, timedelta
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from app.analytics.insights.models import MlPriceAnomaly
from app.analytics.insights.repository import InsightRepository
from app.analytics.insights.schemas import (
    DemandForecastPoint,
    PoRiskRead,
    PriceAnomalyDispositionRequest,
    PriceAnomalyRead,
    ReplenishmentDraftPRRequest,
    ReplenishmentItemRead,
    ReplenishmentResponse,
    SpendForecastRead,
    SupplierRiskRead,
)
from app.analytics.model_registry.service import ModelRegistryService
from app.config import settings
from app.master_data.product.repository import ProductRepository
from app.procurement.purchase_order.models import PurchaseOrder, PurchaseOrderItem
from app.procurement.requisition.schemas import (
    PurchaseRequisitionCreate,
    PurchaseRequisitionItemCreate,
    PurchaseRequisitionRead,
)
from app.procurement.requisition.service import PurchaseRequisitionService
from app.shared.enums import AnomalyDisposition, POStatus, ReliabilityGrade, SourceChannel
from app.shared.exceptions import ConflictError, NotFoundError, ValidationError
from app.shared.mixins import utcnow
from app.shared.security.identity import resolve_actor_identity
from app.shared.security.policy import Principal
from app.shared.transaction_logger import TransactionAction, log_transaction
from app.wms.inventory.repository import InventoryRepository


def _parse_data_through_date(raw: Optional[str]) -> Optional[date]:
    if not raw:
        return None
    s = raw.strip()
    if len(s) == 7 and s[4] == "-":
        y, m = int(s[:4]), int(s[5:7])
        last_day = calendar.monthrange(y, m)[1]
        return date(y, m, last_day)
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


class InsightService:
    """Read-only WMS/Procurement analytics insight queries plus human-gated draft PR & anomaly labels."""

    def __init__(self, db: Session):
        self.db = db
        self.repo = InsightRepository(db)
        self.registry_service = ModelRegistryService(db)
        self.inventory_repo = InventoryRepository(db)
        self.product_repo = ProductRepository(db)

    def _open_po_qty_map(self) -> Dict[int, float]:
        rows = (
            self.db.query(PurchaseOrderItem)
            .join(PurchaseOrder, PurchaseOrderItem.po_id == PurchaseOrder.id)
            .filter(PurchaseOrder.status.in_([POStatus.CONFIRMED, POStatus.PARTIALLY_RECEIVED]))
            .all()
        )
        totals: Dict[int, float] = {}
        for item in rows:
            outstanding = max(0.0, float(item.quantity) - float(item.received_quantity or 0.0))
            if outstanding > 0:
                totals[item.product_id] = totals.get(item.product_id, 0.0) + outstanding
        return totals

    def _replenishment_staleness(self) -> tuple[Optional[str], Optional[str], bool, Optional[int]]:
        run = self.registry_service.get_active_run("wms-replenish")
        run_id = run.run_id if run else None
        data_through = run.data_through if run else None
        dt = _parse_data_through_date(data_through)
        if dt is None:
            return run_id, data_through, False, None
        days = (date.today() - dt).days
        return run_id, data_through, days > int(settings.insight_stale_days), days

    def get_replenishment(
        self,
        *,
        grade: Optional[ReliabilityGrade] = None,
    ) -> ReplenishmentResponse:
        run_id, data_through, stale, stale_days = self._replenishment_staleness()
        rows = self.repo.list_replenishment(run_id=run_id)
        if not rows and run_id is not None:
            rows = self.repo.list_replenishment()

        avail_map = self.inventory_repo.get_available_stock_map()
        open_po_map = self._open_po_qty_map()

        items: List[ReplenishmentItemRead] = []
        for r in rows:
            if grade is not None and r.reliability_grade != grade:
                continue
            avail = round(avail_map.get(r.product_id, 0.0), 3)
            open_po = round(open_po_map.get(r.product_id, 0.0), 3)
            net_qty = max(0.0, round(float(r.order_up_to) - (avail + open_po), 3))
            prod = r.product
            items.append(
                ReplenishmentItemRead(
                    id=r.id,
                    product_id=r.product_id,
                    product_code=prod.code if prod else str(r.product_id),
                    product_name=prod.name if prod else f"Product #{r.product_id}",
                    unit_code=prod.unit.code if (prod and prod.unit) else None,
                    run_id=r.run_id,
                    order_up_to=r.order_up_to,
                    safety_stock=r.safety_stock,
                    recommended_order_qty=r.recommended_order_qty,
                    available_stock=avail,
                    open_po_qty=open_po,
                    net_order_qty=net_qty,
                    as_of=r.as_of,
                    reliability_grade=r.reliability_grade,
                    grade_reason=r.grade_reason,
                    currency=r.currency,
                    order_value_pln=r.order_value_pln,
                    is_simulated=r.is_simulated,
                    prediction_source=r.prediction_source,
                )
            )

        return ReplenishmentResponse(
            run_id=run_id,
            data_through=data_through,
            stale=stale,
            stale_days=stale_days,
            assumes_no_open_pos_in_model=True,
            is_simulated=all(i.is_simulated for i in items) if items else True,
            items=items,
        )

    def get_demand_forecast(self, product_id: int) -> List[DemandForecastPoint]:
        if not self.product_repo.exists(product_id):
            raise NotFoundError(f"Product with id={product_id} not found")
        run = self.registry_service.get_active_run("wms-demand")
        rows = self.repo.list_demand_for_product(product_id, run_id=run.run_id if run else None)
        if not rows and run is not None:
            rows = self.repo.list_demand_for_product(product_id)
        return [DemandForecastPoint.model_validate(r) for r in rows]

    def create_replenishment_draft_pr(
        self,
        payload: ReplenishmentDraftPRRequest,
        actor: Optional[Principal] = None,
    ) -> PurchaseRequisitionRead:
        rep = self.get_replenishment()
        if rep.stale and not payload.acknowledge_stale:
            raise ConflictError(
                f"Replenishment model output is stale (data_through={rep.data_through}, "
                f"{rep.stale_days} days old). Explicit acknowledgement (acknowledge_stale=true) is required."
            )

        by_prod = {item.product_id: item for item in rep.items}
        pr_items: List[PurchaseRequisitionItemCreate] = []
        for pid in payload.product_ids:
            item = by_prod.get(pid)
            if item is None:
                raise ValidationError(f"No replenishment recommendation found for product_id={pid}")
            if item.reliability_grade == ReliabilityGrade.C:
                raise ValidationError(
                    f"SKU {item.product_code} is grade C ({item.grade_reason or 'human review required'}) "
                    "and cannot be bulk-selected into a draft PR."
                )
            if item.net_order_qty <= 0:
                continue
            pr_items.append(
                PurchaseRequisitionItemCreate(
                    product_id=pid,
                    quantity=item.net_order_qty,
                    notes=(
                        f"Replenishment order-up-to {item.order_up_to} "
                        f"(avail {item.available_stock}, open PO {item.open_po_qty}, grade {item.reliability_grade.value})"
                    ),
                )
            )

        if not pr_items:
            raise ValidationError("Selected SKUs all have net_order_qty <= 0 after open-PO netting.")

        pr_service = PurchaseRequisitionService(self.db)
        reason = payload.notes or (
            f"Model replenishment draft PR (run {rep.run_id or 'replay'}"
            f"{', stale acknowledged' if rep.stale else ''})"
        )
        pr = pr_service.create_pr(
            PurchaseRequisitionCreate(
                department=payload.department,
                raised_by=None if actor is not None else "warehouse_planner",
                required_by_date=date.today() + timedelta(days=7),
                reason=reason[:255],
                source=SourceChannel.AUTO_REORDER,
                items=pr_items,
            ),
            actor=actor,
        )
        log_transaction(
            TransactionAction.INSIGHT_PR_CREATE,
            "PurchaseRequisition",
            pr.id,
            {
                "pr_number": pr.pr_number,
                "run_id": rep.run_id,
                "stale": rep.stale,
                "acknowledge_stale": payload.acknowledge_stale,
                "product_ids": [i.product_id for i in pr_items],
            },
        )
        return PurchaseRequisitionRead.model_validate(pr)

    # ------------------------------------------------------------------ #
    # Phase 3b: Procurement Insights (simulated)
    # ------------------------------------------------------------------ #

    def get_po_risk(self, po_id: int) -> PoRiskRead:
        po = self.db.get(PurchaseOrder, po_id)
        if po is None:
            raise NotFoundError(f"PurchaseOrder with id={po_id} not found")
        run = self.registry_service.get_active_run("proc-leadtime")
        row = self.repo.get_po_risk(po_id, run_id=run.run_id if run else None)
        if row is None and run is not None:
            row = self.repo.get_po_risk(po_id)
        if row is None:
            raise NotFoundError(f"No simulated risk insight found for PurchaseOrder id={po_id}")
        return PoRiskRead(
            id=row.id,
            po_id=row.po_id,
            po_number=po.po_number,
            run_id=row.run_id,
            expected_lead_days=row.expected_lead_days,
            p50_lead_days=row.p50_lead_days,
            p90_lead_days=row.p90_lead_days,
            p_late=row.p_late,
            expected_defect_rate=row.expected_defect_rate,
            expected_defect_units=row.expected_defect_units,
            p_breach=row.p_breach,
            is_simulated=row.is_simulated,
            prediction_source=row.prediction_source,
        )

    def list_po_risks(self) -> List[PoRiskRead]:
        run = self.registry_service.get_active_run("proc-leadtime")
        rows = self.repo.list_po_risks(run_id=run.run_id if run else None)
        if not rows and run is not None:
            rows = self.repo.list_po_risks()
        return [
            PoRiskRead(
                id=r.id,
                po_id=r.po_id,
                po_number=r.po.po_number if r.po else None,
                run_id=r.run_id,
                expected_lead_days=r.expected_lead_days,
                p50_lead_days=r.p50_lead_days,
                p90_lead_days=r.p90_lead_days,
                p_late=r.p_late,
                expected_defect_rate=r.expected_defect_rate,
                expected_defect_units=r.expected_defect_units,
                p_breach=r.p_breach,
                is_simulated=r.is_simulated,
                prediction_source=r.prediction_source,
            )
            for r in rows
        ]

    def get_supplier_risks(self) -> List[SupplierRiskRead]:
        run = self.registry_service.get_active_run("proc-supplier-risk")
        rows = self.repo.list_supplier_risks(run_id=run.run_id if run else None)
        if not rows and run is not None:
            rows = self.repo.list_supplier_risks()
        return [
            SupplierRiskRead(
                id=r.id,
                supplier_id=r.supplier_id,
                supplier_code=r.supplier.code if r.supplier else None,
                supplier_name=r.supplier.name if r.supplier else None,
                run_id=r.run_id,
                risk_percentile=r.risk_percentile,
                band=r.band,
                contributions=r.contributions or {},
                trend=r.trend or [],
                is_simulated=r.is_simulated,
                prediction_source=r.prediction_source,
            )
            for r in rows
        ]

    def get_spend_forecast(self) -> List[SpendForecastRead]:
        run = self.registry_service.get_active_run("proc-spend")
        rows = self.repo.list_spend_forecast(run_id=run.run_id if run else None)
        if not rows and run is not None:
            rows = self.repo.list_spend_forecast()
        return [SpendForecastRead.model_validate(r) for r in rows]

    @staticmethod
    def _anomaly_to_read(r: MlPriceAnomaly) -> PriceAnomalyRead:
        po = r.po
        prod = r.po_item.product if (r.po_item and r.po_item.product) else None
        return PriceAnomalyRead(
            id=r.id,
            po_id=r.po_id,
            po_number=po.po_number if po else None,
            supplier_name=po.supplier.name if (po and po.supplier) else None,
            po_item_id=r.po_item_id,
            product_name=prod.name if prod else None,
            run_id=r.run_id,
            anomaly_score=r.anomaly_score,
            reason=r.reason,
            unit_price=r.unit_price,
            reference_price=r.reference_price,
            quantity=r.quantity,
            disposition=r.disposition,
            disposition_note=r.disposition_note,
            disposition_by=r.disposition_by,
            disposition_at=r.disposition_at,
            is_simulated=r.is_simulated,
            prediction_source=r.prediction_source,
        )

    def list_price_anomalies(
        self, disposition: Optional[AnomalyDisposition] = None
    ) -> List[PriceAnomalyRead]:
        run = self.registry_service.get_active_run("proc-price")
        rows = self.repo.list_price_anomalies(
            disposition=disposition, run_id=run.run_id if run else None
        )
        if not rows and run is not None:
            rows = self.repo.list_price_anomalies(disposition=disposition)
        return [self._anomaly_to_read(r) for r in rows]

    def dispose_price_anomaly(
        self,
        anomaly_id: int,
        payload: PriceAnomalyDispositionRequest,
        actor: Optional[Principal] = None,
    ) -> PriceAnomalyRead:
        if payload.disposition == AnomalyDisposition.PENDING:
            raise ValidationError("Disposition must be CONFIRMED or FALSE_POSITIVE.")
        row = self.repo.get_price_anomaly(anomaly_id)
        if row is None:
            raise NotFoundError(f"MlPriceAnomaly with id={anomaly_id} not found")

        actor_name, actor_user_id = resolve_actor_identity(
            None if actor is not None else "analyst",
            field_name="disposition_by",
            entity="MlPriceAnomaly",
            entity_id=row.id,
            actor=actor,
        )
        row.disposition = payload.disposition
        row.disposition_note = (payload.note or "").strip() or None
        row.disposition_by = actor_name
        row.disposition_by_user_id = actor_user_id
        row.disposition_at = utcnow()
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)

        log_transaction(
            TransactionAction.ANOMALY_DISPOSITION,
            "MlPriceAnomaly",
            row.id,
            {
                "po_id": row.po_id,
                "disposition": row.disposition.value,
                "note": row.disposition_note,
            },
        )
        return self._anomaly_to_read(row)

    def export_price_anomalies_jsonl(self) -> str:
        rows = self.repo.list_price_anomalies()
        lines: List[str] = []
        for r in rows:
            if r.disposition == AnomalyDisposition.PENDING:
                continue
            lines.append(
                json.dumps(
                    {
                        "anomaly_id": r.id,
                        "po_id": r.po_id,
                        "po_number": r.po.po_number if r.po else None,
                        "po_item_id": r.po_item_id,
                        "run_id": r.run_id,
                        "anomaly_score": r.anomaly_score,
                        "reason": r.reason,
                        "unit_price": r.unit_price,
                        "reference_price": r.reference_price,
                        "quantity": r.quantity,
                        "disposition": r.disposition.value,
                        "disposition_note": r.disposition_note,
                        "disposition_by": r.disposition_by,
                        "disposition_at": r.disposition_at.isoformat() if r.disposition_at else None,
                    }
                )
            )
        return "\n".join(lines) + ("\n" if lines else "")
