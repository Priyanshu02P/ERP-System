from typing import List, Optional

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from app.db.connection import get_db
from app.maintenance.work_order.schemas import (
    MaintenanceKPIsRead,
    WorkOrderCompleteRequest,
    WorkOrderCreate,
    WorkOrderRead,
)
from app.maintenance.work_order.service import WorkOrderService
from app.procurement.requisition.schemas import PurchaseRequisitionRead
from app.shared.enums import WorkOrderStatus
from app.shared.security.dependencies import get_principal, require
from app.shared.security.policy import Principal

router = APIRouter(tags=["Maintenance Work Orders"])


@router.get(
    "/maintenance-work-orders",
    response_model=List[WorkOrderRead],
    dependencies=[Depends(require("maint:read"))],
)
def list_work_orders(
    status: Optional[WorkOrderStatus] = None,
    machine_id: Optional[int] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return WorkOrderService(db).list_work_orders(
        status=status, machine_id=machine_id, skip=skip, limit=limit
    )


@router.post(
    "/maintenance-work-orders",
    response_model=WorkOrderRead,
    status_code=201,
    dependencies=[Depends(require("maint:wo_write"))],
)
def create_work_order(
    payload: WorkOrderCreate,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return WorkOrderService(db).create_work_order(payload, actor=me)


@router.get(
    "/maintenance-work-orders/{wo_id}",
    response_model=WorkOrderRead,
    dependencies=[Depends(require("maint:read"))],
)
def get_work_order(wo_id: int, db: Session = Depends(get_db)):
    return WorkOrderService(db).get_work_order(wo_id)


@router.post(
    "/maintenance-work-orders/{wo_id}/start",
    response_model=WorkOrderRead,
    dependencies=[Depends(require("maint:wo_write"))],
)
def start_work_order(
    wo_id: int,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return WorkOrderService(db).start_work_order(wo_id, actor=me)


@router.post(
    "/maintenance-work-orders/{wo_id}/complete",
    response_model=WorkOrderRead,
    dependencies=[Depends(require("maint:wo_write"))],
)
def complete_work_order(
    wo_id: int,
    payload: Optional[WorkOrderCompleteRequest] = Body(default=None),
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return WorkOrderService(db).complete_work_order(
        wo_id, notes=payload.notes if payload else None, actor=me
    )


@router.post(
    "/maintenance-work-orders/{wo_id}/spare-parts-requisition",
    response_model=PurchaseRequisitionRead,
    status_code=201,
    dependencies=[Depends(require("maint:wo_write", "pr:create"))],
)
def create_spare_parts_requisition(
    wo_id: int,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return WorkOrderService(db).create_spare_parts_requisition(wo_id, actor=me)


@router.get(
    "/maintenance/kpis",
    response_model=MaintenanceKPIsRead,
    dependencies=[Depends(require("dashboard:read"))],
)
def get_maintenance_kpis(db: Session = Depends(get_db)):
    return WorkOrderService(db).get_kpis()
