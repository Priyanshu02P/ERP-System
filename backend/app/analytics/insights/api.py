from typing import List, Optional

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.analytics.insights.schemas import (
    DemandForecastPoint,
    PoRiskRead,
    PriceAnomalyDispositionRequest,
    PriceAnomalyRead,
    ReplenishmentDraftPRRequest,
    ReplenishmentResponse,
    SpendForecastRead,
    SupplierRiskRead,
)
from app.analytics.insights.service import InsightService
from app.db.connection import get_db
from app.procurement.requisition.schemas import PurchaseRequisitionRead
from app.shared.enums import AnomalyDisposition, ReliabilityGrade
from app.shared.security.dependencies import get_principal, require
from app.shared.security.policy import Principal

router = APIRouter(prefix="/insights", tags=["Analytics Insights"])


@router.get(
    "/replenishment",
    response_model=ReplenishmentResponse,
    dependencies=[Depends(require("insight:read"))],
)
def get_replenishment_insights(
    grade: Optional[ReliabilityGrade] = None,
    db: Session = Depends(get_db),
):
    return InsightService(db).get_replenishment(grade=grade)


@router.get(
    "/demand-forecast/{product_id}",
    response_model=List[DemandForecastPoint],
    dependencies=[Depends(require("insight:read"))],
)
def get_product_demand_forecast(product_id: int, db: Session = Depends(get_db)):
    return InsightService(db).get_demand_forecast(product_id)


@router.post(
    "/replenishment/draft-pr",
    response_model=PurchaseRequisitionRead,
    status_code=201,
    dependencies=[Depends(require("insight:read", "pr:create"))],
)
def create_replenishment_draft_pr(
    payload: ReplenishmentDraftPRRequest,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return InsightService(db).create_replenishment_draft_pr(payload, actor=me)


@router.get(
    "/po/{po_id}/risk",
    response_model=PoRiskRead,
    dependencies=[Depends(require("insight:read", "po:read"))],
)
def get_po_risk(po_id: int, db: Session = Depends(get_db)):
    return InsightService(db).get_po_risk(po_id)


@router.get(
    "/po-risks",
    response_model=List[PoRiskRead],
    dependencies=[Depends(require("insight:read", "po:read"))],
)
def list_po_risks(db: Session = Depends(get_db)):
    return InsightService(db).list_po_risks()


@router.get(
    "/suppliers/risk",
    response_model=List[SupplierRiskRead],
    dependencies=[Depends(require("insight:read", "po:read"))],
)
def get_suppliers_risk(db: Session = Depends(get_db)):
    return InsightService(db).get_supplier_risks()


@router.get(
    "/spend-forecast",
    response_model=List[SpendForecastRead],
    dependencies=[Depends(require("insight:read", "po:read"))],
)
def get_spend_forecast(db: Session = Depends(get_db)):
    return InsightService(db).get_spend_forecast()


@router.get(
    "/price-anomalies",
    response_model=List[PriceAnomalyRead],
    dependencies=[Depends(require("insight:read", "po:read"))],
)
def list_price_anomalies(
    disposition: Optional[AnomalyDisposition] = None,
    db: Session = Depends(get_db),
):
    return InsightService(db).list_price_anomalies(disposition=disposition)


@router.get(
    "/price-anomalies/export.jsonl",
    dependencies=[Depends(require("insight:read", "po:read"))],
)
def export_price_anomalies(db: Session = Depends(get_db)):
    content = InsightService(db).export_price_anomalies_jsonl()
    return Response(content=content, media_type="application/x-ndjson")


@router.post(
    "/price-anomalies/{anomaly_id}/disposition",
    response_model=PriceAnomalyRead,
    dependencies=[Depends(require("insight:read", "po:read"))],
)
def dispose_price_anomaly(
    anomaly_id: int,
    payload: PriceAnomalyDispositionRequest,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return InsightService(db).dispose_price_anomaly(anomaly_id, payload, actor=me)
