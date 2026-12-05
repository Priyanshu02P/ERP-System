from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field

from app.shared.enums import ConfidenceTier, HealthTier, MaintAlertStatus
from app.shared.schemas_common import ORMBase


class AlertDismissRequest(BaseModel):
    reason: str = Field(..., min_length=1, max_length=500)


class MaintenanceAlertRead(ORMBase):
    id: int
    ma_number: str
    machine_id: int
    snapshot_id: int
    tier: HealthTier
    confidence: ConfidenceTier
    needs_verification: bool
    status: MaintAlertStatus
    ack_by: Optional[str] = None
    ack_by_user_id: Optional[int] = None
    ack_at: Optional[datetime] = None
    dismiss_reason: Optional[str] = None
    dismiss_proposed_by: Optional[str] = None
    dismiss_proposed_by_user_id: Optional[int] = None
    dismiss_proposed_at: Optional[datetime] = None
    dismiss_approved_by: Optional[str] = None
    dismiss_approved_by_user_id: Optional[int] = None
    dismiss_approved_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    machine_code: Optional[str] = None
    machine_name: Optional[str] = None
    rul_pred: Optional[float] = None
    rul_spread: Optional[float] = None
    p_fail_30: Optional[float] = None
    top_sensors: List[str] = []
    is_simulated: Optional[bool] = None
