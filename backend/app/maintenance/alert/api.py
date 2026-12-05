from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.connection import get_db
from app.maintenance.alert.schemas import AlertDismissRequest, MaintenanceAlertRead
from app.maintenance.alert.service import AlertService
from app.shared.enums import HealthTier, MaintAlertStatus
from app.shared.security.dependencies import get_principal, require
from app.shared.security.policy import Principal

router = APIRouter(prefix="/maintenance-alerts", tags=["Maintenance Alerts"])


@router.get(
    "",
    response_model=List[MaintenanceAlertRead],
    dependencies=[Depends(require("maint:read"))],
)
def list_alerts(
    status: Optional[MaintAlertStatus] = None,
    tier: Optional[HealthTier] = None,
    machine_id: Optional[int] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return AlertService(db).list_alerts(
        status=status, tier=tier, machine_id=machine_id, skip=skip, limit=limit
    )


@router.get(
    "/{alert_id}",
    response_model=MaintenanceAlertRead,
    dependencies=[Depends(require("maint:read"))],
)
def get_alert(alert_id: int, db: Session = Depends(get_db)):
    return AlertService(db).get_alert(alert_id)


@router.post(
    "/{alert_id}/ack",
    response_model=MaintenanceAlertRead,
    dependencies=[Depends(require("maint:ack"))],
)
def ack_alert(
    alert_id: int,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return AlertService(db).acknowledge(alert_id, actor=me)


@router.post(
    "/{alert_id}/dismiss",
    response_model=MaintenanceAlertRead,
    dependencies=[Depends(require("maint:ack"))],
)
def dismiss_alert(
    alert_id: int,
    payload: AlertDismissRequest,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return AlertService(db).dismiss(alert_id, payload.reason, actor=me)


@router.post(
    "/{alert_id}/approve-dismissal",
    response_model=MaintenanceAlertRead,
    dependencies=[Depends(require("maint:dismiss"))],
)
def approve_alert_dismissal(
    alert_id: int,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return AlertService(db).approve_dismissal(alert_id, actor=me)
