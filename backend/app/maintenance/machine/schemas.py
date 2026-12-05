from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel, Field

from app.shared.enums import ConfidenceTier, HealthTier, MachineStatus, PredictionSource
from app.shared.schemas_common import ORMBase


class MachineSparePartItem(BaseModel):
    product_id: int
    qty_per_service: float = Field(..., gt=0)


class MachineSparePartRead(ORMBase):
    id: int
    machine_id: int
    product_id: int
    qty_per_service: float
    product_code: Optional[str] = None
    product_name: Optional[str] = None
    available_stock: Optional[float] = None


class MachineCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=40)
    name: str = Field(..., min_length=1, max_length=120)
    plant: str = Field("Main Plant", max_length=120)
    cycle_unit: str = Field("cycles", max_length=30)
    provider: PredictionSource = PredictionSource.REPLAY
    engine_unit: Optional[int] = None
    trajectory_ref: Optional[str] = None
    post_service_trajectory_ref: Optional[str] = None
    sensor_labels: dict[str, Any] = Field(default_factory=dict)
    replay_cursor: int = Field(0, ge=0)


class MachineUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=120)
    plant: Optional[str] = Field(None, max_length=120)
    cycle_unit: Optional[str] = Field(None, max_length=30)
    provider: Optional[PredictionSource] = None
    sensor_labels: Optional[dict[str, Any]] = None
    status: Optional[MachineStatus] = None


class ReplayAdvanceRequest(BaseModel):
    cycles: int = Field(10, ge=1, le=500)


class MachineRead(ORMBase):
    id: int
    code: str
    name: str
    plant: str
    cycle_unit: str
    provider: PredictionSource
    engine_unit: Optional[int] = None
    trajectory_ref: Optional[str] = None
    post_service_trajectory_ref: Optional[str] = None
    sensor_labels: dict[str, Any] = {}
    replay_cursor: int
    status: MachineStatus
    created_at: datetime
    updated_at: datetime
    latest_rul_pred: Optional[float] = None
    latest_rul_spread: Optional[float] = None
    latest_p_fail_30: Optional[float] = None
    latest_tier: Optional[HealthTier] = None
    latest_confidence: Optional[ConfidenceTier] = None
    latest_is_simulated: Optional[bool] = None
    open_alert_id: Optional[int] = None
    open_alert_status: Optional[str] = None
