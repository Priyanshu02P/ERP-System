from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.connection import get_db
from app.maintenance.health.schemas import HealthSnapshotRead
from app.maintenance.health.service import HealthService
from app.shared.security.dependencies import get_principal, require
from app.shared.security.policy import Principal

router = APIRouter(prefix="/machines", tags=["Maintenance Health"])


@router.get(
    "/{machine_id}/health",
    response_model=HealthSnapshotRead,
    dependencies=[Depends(require("maint:read"))],
)
def get_machine_health(
    machine_id: int,
    reveal_ground_truth: bool = Query(False),
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return HealthService(db).get_latest(
        machine_id, reveal_ground_truth=reveal_ground_truth, actor=me
    )


@router.get(
    "/{machine_id}/health/history",
    response_model=List[HealthSnapshotRead],
    dependencies=[Depends(require("maint:read"))],
)
def get_machine_health_history(
    machine_id: int,
    from_cycle: Optional[int] = Query(None, ge=0),
    reveal_ground_truth: bool = Query(False),
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return HealthService(db).get_history(
        machine_id,
        from_cycle=from_cycle,
        reveal_ground_truth=reveal_ground_truth,
        actor=me,
    )
