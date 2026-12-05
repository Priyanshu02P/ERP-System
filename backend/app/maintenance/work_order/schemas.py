from datetime import date, datetime
from typing import Dict, Optional

from pydantic import BaseModel, Field

from app.shared.enums import WorkOrderStatus
from app.shared.schemas_common import ORMBase


class WorkOrderCreate(BaseModel):
    machine_id: int
    alert_id: Optional[int] = None
    scheduled_for: Optional[date] = None
    notes: Optional[str] = Field(None, max_length=500)


class WorkOrderCompleteRequest(BaseModel):
    notes: Optional[str] = Field(None, max_length=500)


class WorkOrderRead(ORMBase):
    id: int
    mwo_number: str
    alert_id: Optional[int] = None
    machine_id: int
    status: WorkOrderStatus
    scheduled_for: Optional[date] = None
    parts_pr_id: Optional[int] = None
    created_by: Optional[str] = None
    created_by_user_id: Optional[int] = None
    started_by: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_by: Optional[str] = None
    completed_at: Optional[datetime] = None
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    machine_code: Optional[str] = None
    machine_name: Optional[str] = None
    alert_ma_number: Optional[str] = None
    parts_pr_number: Optional[str] = None


class MaintenanceKPIsRead(BaseModel):
    open_alerts_by_tier: Dict[str, int]
    open_alerts_total: int
    machines_high_or_above: int
    mean_rul_high_plus: Optional[float] = None
    work_orders_open: int
    work_orders_overdue: int
