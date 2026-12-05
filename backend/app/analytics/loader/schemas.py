from datetime import date
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from app.shared.enums import AnomalyDisposition, ReliabilityGrade, RiskBand, WeldVerdict


class PackRunEntry(BaseModel):
    model: str = Field(..., min_length=1)
    run_id: str = Field(..., min_length=1)
    run_date: date
    data_through: Optional[str] = None
    is_simulated: bool = True


class PackManifestSchema(BaseModel):
    pack_version: str = Field(..., min_length=1)
    created: date
    runs: List[PackRunEntry] = Field(..., min_length=1)


class WeldBoxRowSchema(BaseModel):
    cls: str
    conf: float = Field(..., ge=0.0, le=1.0)
    xyxy_n: List[float] = Field(..., min_length=4, max_length=4)


class WeldPredictionRowSchema(BaseModel):
    image: str = Field(..., min_length=1)
    grn_number: Optional[str] = None
    grn_item_ref: Optional[str] = None
    verdict: WeldVerdict
    p_notok: float = Field(..., ge=0.0, le=1.0)
    verdict_confidence: float = Field(..., ge=0.0, le=1.0)
    sent_to_human: Optional[bool] = None
    s_any: float = Field(1.0, ge=0.0, le=1.0)
    boxes: List[WeldBoxRowSchema] = Field(default_factory=list)
    pipeline: str = "P2_filt"
    gt_label: Optional[str] = None
    is_simulated: bool = True


class MachineManifestRowSchema(BaseModel):
    code: str = Field(..., min_length=1, max_length=40)
    name: str = Field(..., min_length=1, max_length=120)
    plant: str = "Main Plant"
    engine_unit: Optional[int] = None
    cycle_unit: str = "cycles"
    initial_cycle: int = Field(1, ge=1)
    trajectory_file: str = Field(..., min_length=1)
    post_service_trajectory_file: Optional[str] = None
    sensor_labels: Dict[str, str] = Field(default_factory=dict)
    spare_parts: List[Dict[str, Any]] = Field(default_factory=list)


class TrajectoryRowSchema(BaseModel):
    cycle: int = Field(..., ge=1)
    rul_pred: float = Field(..., ge=0.0)
    rul_spread: float = Field(..., ge=0.0)
    p_fail_30: float = Field(..., ge=0.0, le=1.0)
    top_sensors: List[str] = Field(default_factory=list)
    rul_true: Optional[float] = None


class ForecastRowSchema(BaseModel):
    sku_code: str = Field(..., min_length=1)
    month: str = Field(..., min_length=1)
    forecast_units: float = Field(..., ge=0.0)
    plan_units: float = Field(..., ge=0.0)
    reliability_grade: ReliabilityGrade
    grade_reason: Optional[str] = None
    currency: str = "PLN"


class ReplenishmentRowSchema(BaseModel):
    sku_code: str = Field(..., min_length=1)
    order_up_to: float = Field(..., ge=0.0)
    safety_stock: float = Field(..., ge=0.0)
    recommended_order_qty: float = Field(..., ge=0.0)
    as_of: str = Field(..., min_length=1)
    reliability_grade: ReliabilityGrade = ReliabilityGrade.A
    grade_reason: Optional[str] = None
    currency: str = "PLN"
    order_value_pln: Optional[float] = None


class PoRiskRowSchema(BaseModel):
    po_number: str = Field(..., min_length=1)
    expected_lead_days: float = Field(..., ge=0.0)
    p50_lead_days: float = Field(..., ge=0.0)
    p90_lead_days: float = Field(..., ge=0.0)
    p_late: float = Field(..., ge=0.0, le=1.0)
    expected_defect_rate: float = Field(..., ge=0.0, le=1.0)
    expected_defect_units: float = Field(..., ge=0.0)
    p_breach: float = Field(..., ge=0.0, le=1.0)


class SupplierRiskRowSchema(BaseModel):
    supplier_code: str = Field(..., min_length=1)
    risk_percentile: float = Field(..., ge=0.0, le=100.0)
    band: RiskBand
    contributions: Dict[str, float] = Field(default_factory=dict)
    trend: List[Dict[str, Any]] = Field(default_factory=list)


class SpendForecastRowSchema(BaseModel):
    month: str = Field(..., min_length=1)
    category: str = "ALL"
    forecast_spend: float = Field(..., ge=0.0)
    ci_low: float = Field(..., ge=0.0)
    ci_high: float = Field(..., ge=0.0)
    currency: str = "PLN"


class PriceAnomalyRowSchema(BaseModel):
    po_number: str = Field(..., min_length=1)
    product_code: Optional[str] = None
    anomaly_score: float = Field(..., ge=0.0, le=1.0)
    reason: str = Field(..., min_length=1)
    unit_price: float = Field(..., ge=0.0)
    reference_price: float = Field(..., ge=0.0)
    quantity: float = Field(..., ge=0.0)
    disposition: AnomalyDisposition = AnomalyDisposition.PENDING
