from typing import List, Optional

from sqlalchemy.orm import Session

from app.analytics.insights.models import (
    MlDemandForecast,
    MlPoRisk,
    MlPriceAnomaly,
    MlReplenishment,
    MlSpendForecast,
    MlSupplierRisk,
)
from app.shared.enums import AnomalyDisposition


class InsightRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_replenishment(self, run_id: Optional[str] = None) -> List[MlReplenishment]:
        q = self.db.query(MlReplenishment)
        if run_id:
            q = q.filter(MlReplenishment.run_id == run_id)
        return q.order_by(MlReplenishment.id.asc()).all()

    def list_demand_for_product(self, product_id: int, run_id: Optional[str] = None) -> List[MlDemandForecast]:
        q = self.db.query(MlDemandForecast).filter(MlDemandForecast.product_id == product_id)
        if run_id:
            q = q.filter(MlDemandForecast.run_id == run_id)
        return q.order_by(MlDemandForecast.month.asc()).all()

    def get_po_risk(self, po_id: int, run_id: Optional[str] = None) -> Optional[MlPoRisk]:
        q = self.db.query(MlPoRisk).filter(MlPoRisk.po_id == po_id)
        if run_id:
            q = q.filter(MlPoRisk.run_id == run_id)
        return q.order_by(MlPoRisk.id.desc()).first()

    def list_po_risks(self, run_id: Optional[str] = None) -> List[MlPoRisk]:
        q = self.db.query(MlPoRisk)
        if run_id:
            q = q.filter(MlPoRisk.run_id == run_id)
        return q.order_by(MlPoRisk.po_id.asc()).all()

    def list_supplier_risks(self, run_id: Optional[str] = None) -> List[MlSupplierRisk]:
        q = self.db.query(MlSupplierRisk)
        if run_id:
            q = q.filter(MlSupplierRisk.run_id == run_id)
        return q.order_by(MlSupplierRisk.risk_percentile.desc()).all()

    def list_spend_forecast(self, run_id: Optional[str] = None) -> List[MlSpendForecast]:
        q = self.db.query(MlSpendForecast)
        if run_id:
            q = q.filter(MlSpendForecast.run_id == run_id)
        return q.order_by(MlSpendForecast.month.asc()).all()

    def list_price_anomalies(
        self,
        *,
        disposition: Optional[AnomalyDisposition] = None,
        run_id: Optional[str] = None,
    ) -> List[MlPriceAnomaly]:
        q = self.db.query(MlPriceAnomaly)
        if run_id:
            q = q.filter(MlPriceAnomaly.run_id == run_id)
        if disposition is not None:
            q = q.filter(MlPriceAnomaly.disposition == disposition)
        return q.order_by(MlPriceAnomaly.anomaly_score.desc()).all()

    def get_price_anomaly(self, anomaly_id: int) -> Optional[MlPriceAnomaly]:
        return self.db.get(MlPriceAnomaly, anomaly_id)
