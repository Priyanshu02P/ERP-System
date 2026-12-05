from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.shared.enums import AnomalyDisposition, PredictionSource, ReliabilityGrade, RiskBand
from app.shared.schemas_common import ORMBase


class DemandForecastPoint(ORMBase):
    id: int
    product_id: int
    run_id: str
    month: str
    forecast_units: float
    plan_units: float
    reliability_grade: ReliabilityGrade
    grade_reason: Optional[str] = None
    currency: str
    is_simulated: bool
    prediction_source: PredictionSource


class ReplenishmentItemRead(BaseModel):
    id: int
    product_id: int
    product_code: str
    product_name: str
    unit_code: Optional[str] = None
    run_id: str
    order_up_to: float
    safety_stock: float
    recommended_order_qty: float
    available_stock: float
    open_po_qty: float
    net_order_qty: float
    as_of: str
    reliability_grade: ReliabilityGrade
    grade_reason: Optional[str] = None
    currency: str
    order_value_pln: Optional[float] = None
    is_simulated: bool
    prediction_source: PredictionSource


class ReplenishmentResponse(BaseModel):
    run_id: Optional[str] = None
    data_through: Optional[str] = None
    stale: bool
    stale_days: Optional[int] = None
    assumes_no_open_pos_in_model: bool = True
    is_simulated: bool = True
    items: List[ReplenishmentItemRead] = []


class ReplenishmentDraftPRRequest(BaseModel):
    product_ids: List[int] = Field(..., min_length=1)
    acknowledge_stale: bool = False
    department: str = Field("Warehouse", max_length=100)
    notes: Optional[str] = Field(None, max_length=500)


class PoRiskRead(ORMBase):
    id: int
    po_id: int
    po_number: Optional[str] = None
    run_id: str
    expected_lead_days: float
    p50_lead_days: float
    p90_lead_days: float
    p_late: float
    expected_defect_rate: float
    expected_defect_units: float
    p_breach: float
    compliance_label_note: str = "Label source not defined in ERP yet"
    is_simulated: bool
    prediction_source: PredictionSource


class SupplierRiskRead(ORMBase):
    id: int
    supplier_id: int
    supplier_code: Optional[str] = None
    supplier_name: Optional[str] = None
    run_id: str
    risk_percentile: float
    band: RiskBand
    contributions: Dict[str, float] = {}
    trend: List[Dict[str, Any]] = []
    directional_note: str = "Directional only (designed for small supplier sample)"
    is_simulated: bool
    prediction_source: PredictionSource


class SpendForecastRead(ORMBase):
    id: int
    run_id: str
    month: str
    category: str
    forecast_spend: float
    ci_low: float
    ci_high: float
    currency: str
    is_simulated: bool
    prediction_source: PredictionSource


class PriceAnomalyRead(ORMBase):
    id: int
    po_id: int
    po_number: Optional[str] = None
    supplier_name: Optional[str] = None
    po_item_id: Optional[int] = None
    product_name: Optional[str] = None
    run_id: str
    anomaly_score: float
    reason: str
    unit_price: float
    reference_price: float
    quantity: float
    disposition: AnomalyDisposition
    disposition_note: Optional[str] = None
    disposition_by: Optional[str] = None
    disposition_at: Optional[datetime] = None
    is_simulated: bool
    prediction_source: PredictionSource


class PriceAnomalyDispositionRequest(BaseModel):
    disposition: AnomalyDisposition
    note: Optional[str] = Field(None, max_length=500)
