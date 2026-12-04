from typing import List, Optional

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from app.db.connection import get_db
from app.shared.enums import POStatus
from app.shared.security.dependencies import get_principal, require
from app.shared.security.policy import Principal
from app.procurement.purchase_order.schemas import (
    PurchaseOrderCreate,
    PurchaseOrderRead,
    PurchaseOrderUpdate,
    PurchaseOrderSend,
    PurchaseOrderCancel,
)
from app.procurement.purchase_order.service import PurchaseOrderService

router = APIRouter(prefix="/purchase-orders", tags=["Purchase Orders"])


@router.post("", response_model=PurchaseOrderRead, status_code=201, dependencies=[Depends(require("po:write"))])
def create_po(
    payload: PurchaseOrderCreate,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return PurchaseOrderService(db).create_po(payload, actor=me)


@router.get("", response_model=List[PurchaseOrderRead], dependencies=[Depends(require("po:read"))])
def list_pos(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    status: Optional[POStatus] = None,
    supplier_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    service = PurchaseOrderService(db)
    if status:
        return service.get_by_status(status)
    if supplier_id:
        return service.get_by_supplier(supplier_id)
    return service.get_page(skip=skip, limit=limit)


@router.get("/{po_id}", response_model=PurchaseOrderRead, dependencies=[Depends(require("po:read"))])
def get_po(po_id: int, db: Session = Depends(get_db)):
    return PurchaseOrderService(db).get(po_id)


@router.put("/{po_id}", response_model=PurchaseOrderRead, dependencies=[Depends(require("po:write"))])
def update_po(po_id: int, payload: PurchaseOrderUpdate, db: Session = Depends(get_db)):
    return PurchaseOrderService(db).update_po(po_id, payload)


@router.post("/{po_id}/send", response_model=PurchaseOrderRead, dependencies=[Depends(require("po:send"))])
def send_po(
    po_id: int,
    payload: Optional[PurchaseOrderSend] = Body(default=None),
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return PurchaseOrderService(db).send(
        po_id,
        approved_by=payload.approved_by if payload else None,
        actor=me,
    )


@router.post("/{po_id}/confirm", response_model=PurchaseOrderRead, dependencies=[Depends(require("po:confirm"))])
def confirm_po(po_id: int, db: Session = Depends(get_db)):
    return PurchaseOrderService(db).confirm(po_id)


@router.post("/{po_id}/cancel", response_model=PurchaseOrderRead, dependencies=[Depends(require("po:cancel"))])
def cancel_po(
    po_id: int,
    payload: PurchaseOrderCancel,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return PurchaseOrderService(db).cancel(
        po_id,
        cancelled_by=payload.cancelled_by,
        cancellation_reason=payload.cancellation_reason,
        actor=me,
    )
