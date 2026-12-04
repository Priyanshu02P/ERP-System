from typing import List, Optional

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from app.db.connection import get_db
from app.shared.enums import InvoiceStatus
from app.shared.security.dependencies import get_principal, require
from app.shared.security.policy import Principal
from app.procurement.vendor_invoice.schemas import (
    VendorInvoiceCreate,
    VendorInvoiceIngest,
    VendorInvoiceRead,
    VendorInvoiceUpdate,
    VendorInvoiceItemUpdate,
    VendorInvoiceMatch,
    VendorInvoiceApprovePayment,
    VendorInvoiceMarkPaid,
)
from app.procurement.vendor_invoice.service import VendorInvoiceService

router = APIRouter(prefix="/vendor-invoices", tags=["Vendor Invoices"])


@router.post("", response_model=VendorInvoiceRead, status_code=201, dependencies=[Depends(require("invoice:write"))])
def create_invoice(payload: VendorInvoiceCreate, db: Session = Depends(get_db)):
    return VendorInvoiceService(db).create_manual(payload)


@router.post("/ingest", response_model=VendorInvoiceRead, status_code=201, dependencies=[Depends(require("invoice:ingest"))])
def ingest_invoice(payload: VendorInvoiceIngest, db: Session = Depends(get_db)):
    return VendorInvoiceService(db).ingest(payload)


@router.get("", response_model=List[VendorInvoiceRead], dependencies=[Depends(require("invoice:read"))])
def list_invoices(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    status: Optional[InvoiceStatus] = None,
    po_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    service = VendorInvoiceService(db)
    if status:
        return service.get_by_status(status)
    if po_id:
        return service.get_by_po(po_id)
    return service.get_page(skip=skip, limit=limit)


@router.get("/{invoice_id}", response_model=VendorInvoiceRead, dependencies=[Depends(require("invoice:read"))])
def get_invoice(invoice_id: int, db: Session = Depends(get_db)):
    return VendorInvoiceService(db).get(invoice_id)


@router.put("/{invoice_id}", response_model=VendorInvoiceRead, dependencies=[Depends(require("invoice:write"))])
def update_invoice(invoice_id: int, payload: VendorInvoiceUpdate, db: Session = Depends(get_db)):
    return VendorInvoiceService(db).update_header(invoice_id, payload)


@router.put(
    "/{invoice_id}/items/{item_id}",
    response_model=VendorInvoiceRead,
    dependencies=[Depends(require("invoice:write"))],
)
def update_invoice_item(invoice_id: int, item_id: int, payload: VendorInvoiceItemUpdate, db: Session = Depends(get_db)):
    return VendorInvoiceService(db).update_item(invoice_id, item_id, payload)


@router.post("/{invoice_id}/match", response_model=VendorInvoiceRead, dependencies=[Depends(require("invoice:match"))])
def match_invoice(
    invoice_id: int,
    payload: Optional[VendorInvoiceMatch] = Body(default=None),
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return VendorInvoiceService(db).match(
        invoice_id,
        matched_by=payload.matched_by if payload else None,
        actor=me,
    )


@router.post(
    "/{invoice_id}/approve-payment",
    response_model=VendorInvoiceRead,
    dependencies=[Depends(require("invoice:approve_payment"))],
)
def approve_invoice_payment(
    invoice_id: int,
    payload: Optional[VendorInvoiceApprovePayment] = Body(default=None),
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return VendorInvoiceService(db).approve_payment(
        invoice_id,
        approved_by=payload.approved_by if payload else None,
        actor=me,
    )


@router.post(
    "/{invoice_id}/mark-paid",
    response_model=VendorInvoiceRead,
    dependencies=[Depends(require("invoice:mark_paid"))],
)
def mark_invoice_paid(
    invoice_id: int,
    payload: Optional[VendorInvoiceMarkPaid] = Body(default=None),
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return VendorInvoiceService(db).mark_paid(
        invoice_id,
        paid_by=payload.paid_by if payload else None,
        actor=me,
    )
