from typing import List, Optional

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from app.db.connection import get_db
from app.shared.enums import PRStatus
from app.shared.security.dependencies import get_principal, require
from app.shared.security.policy import Principal
from app.procurement.requisition.schemas import (
    PurchaseRequisitionCreate,
    PurchaseRequisitionRead,
    PurchaseRequisitionUpdate,
    PurchaseRequisitionItemCreate,
    PurchaseRequisitionApprove,
    PurchaseRequisitionReject,
)
from app.procurement.requisition.service import PurchaseRequisitionService

router = APIRouter(prefix="/purchase-requisitions", tags=["Purchase Requisitions"])


@router.post("", response_model=PurchaseRequisitionRead, status_code=201, dependencies=[Depends(require("pr:create"))])
def create_pr(
    payload: PurchaseRequisitionCreate,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return PurchaseRequisitionService(db).create_pr(payload, actor=me)


@router.get("", response_model=List[PurchaseRequisitionRead], dependencies=[Depends(require("pr:read"))])
def list_prs(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    status: Optional[PRStatus] = None,
    department: Optional[str] = None,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return PurchaseRequisitionService(db).list_prs(
        skip=skip, limit=limit, status=status, department=department, actor=me
    )


@router.get("/{pr_id}", response_model=PurchaseRequisitionRead, dependencies=[Depends(require("pr:read"))])
def get_pr(
    pr_id: int,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return PurchaseRequisitionService(db).get_pr(pr_id, actor=me)


@router.put("/{pr_id}", response_model=PurchaseRequisitionRead, dependencies=[Depends(require("pr:edit"))])
def update_pr(
    pr_id: int,
    payload: PurchaseRequisitionUpdate,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return PurchaseRequisitionService(db).update_pr(pr_id, payload, actor=me)


@router.delete("/{pr_id}", status_code=204, dependencies=[Depends(require("pr:delete"))])
def delete_pr(
    pr_id: int,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    PurchaseRequisitionService(db).delete_pr(pr_id, actor=me)


@router.post("/{pr_id}/items", response_model=PurchaseRequisitionRead, status_code=201, dependencies=[Depends(require("pr:edit"))])
def add_item(
    pr_id: int,
    payload: PurchaseRequisitionItemCreate,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return PurchaseRequisitionService(db).add_item(pr_id, payload, actor=me)


@router.delete("/{pr_id}/items/{item_id}", response_model=PurchaseRequisitionRead, dependencies=[Depends(require("pr:edit"))])
def remove_item(
    pr_id: int,
    item_id: int,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return PurchaseRequisitionService(db).remove_item(pr_id, item_id, actor=me)


@router.post("/{pr_id}/submit", response_model=PurchaseRequisitionRead, dependencies=[Depends(require("pr:submit"))])
def submit_pr(
    pr_id: int,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return PurchaseRequisitionService(db).submit(pr_id, actor=me)


@router.post("/{pr_id}/approve", response_model=PurchaseRequisitionRead, dependencies=[Depends(require("pr:approve"))])
def approve_pr(
    pr_id: int,
    payload: Optional[PurchaseRequisitionApprove] = Body(default=None),
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return PurchaseRequisitionService(db).approve(
        pr_id,
        approved_by=payload.approved_by if payload else None,
        actor=me,
    )


@router.post("/{pr_id}/reject", response_model=PurchaseRequisitionRead, dependencies=[Depends(require("pr:reject"))])
def reject_pr(
    pr_id: int,
    payload: PurchaseRequisitionReject,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return PurchaseRequisitionService(db).reject(
        pr_id,
        rejected_by=payload.rejected_by,
        rejection_reason=payload.rejection_reason,
        actor=me,
    )
