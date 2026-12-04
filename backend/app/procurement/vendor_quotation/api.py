from typing import List, Optional

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from app.db.connection import get_db
from app.shared.enums import QuotationStatus
from app.shared.security.dependencies import get_principal, require
from app.shared.security.policy import Principal
from app.procurement.vendor_quotation.schemas import (
    VendorQuotationCreate,
    VendorQuotationIngest,
    VendorQuotationRead,
    VendorQuotationReview,
    VendorQuotationReject,
    QuotationItemUpdate,
)
from app.procurement.vendor_quotation.service import VendorQuotationService

router = APIRouter(tags=["Vendor Quotations"])


@router.post(
    "/rfqs/{rfq_id}/quotations",
    response_model=VendorQuotationRead,
    status_code=201,
    dependencies=[Depends(require("quotation:write"))],
)
def create_quotation_for_rfq(rfq_id: int, payload: VendorQuotationCreate, db: Session = Depends(get_db)):
    return VendorQuotationService(db).create_manual(rfq_id, payload)


@router.get(
    "/rfqs/{rfq_id}/quotations",
    response_model=List[VendorQuotationRead],
    dependencies=[Depends(require("quotation:read"))],
)
def list_quotations_for_rfq(rfq_id: int, db: Session = Depends(get_db)):
    return VendorQuotationService(db).get_by_rfq(rfq_id)


@router.post(
    "/quotations",
    response_model=VendorQuotationRead,
    status_code=201,
    dependencies=[Depends(require("quotation:write"))],
)
def create_quotation(payload: VendorQuotationCreate, db: Session = Depends(get_db)):
    return VendorQuotationService(db).create_manual(None, payload)


@router.post(
    "/quotations/ingest",
    response_model=VendorQuotationRead,
    status_code=201,
    dependencies=[Depends(require("quotation:ingest"))],
)
def ingest_quotation(payload: VendorQuotationIngest, db: Session = Depends(get_db)):
    return VendorQuotationService(db).ingest(payload)


@router.get(
    "/quotations",
    response_model=List[VendorQuotationRead],
    dependencies=[Depends(require("quotation:read"))],
)
def list_quotations(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    status: Optional[QuotationStatus] = None,
    db: Session = Depends(get_db),
):
    service = VendorQuotationService(db)
    if status:
        return service.get_by_status(status)
    return service.get_page(skip=skip, limit=limit)


@router.get(
    "/quotations/{quotation_id}",
    response_model=VendorQuotationRead,
    dependencies=[Depends(require("quotation:read"))],
)
def get_quotation(quotation_id: int, db: Session = Depends(get_db)):
    return VendorQuotationService(db).get(quotation_id)


@router.put(
    "/quotations/{quotation_id}/items/{item_id}",
    response_model=VendorQuotationRead,
    dependencies=[Depends(require("quotation:review"))],
)
def update_quotation_item(quotation_id: int, item_id: int, payload: QuotationItemUpdate, db: Session = Depends(get_db)):
    return VendorQuotationService(db).update_item(quotation_id, item_id, payload)


@router.post(
    "/quotations/{quotation_id}/review",
    response_model=VendorQuotationRead,
    dependencies=[Depends(require("quotation:review"))],
)
def review_quotation(
    quotation_id: int,
    payload: Optional[VendorQuotationReview] = Body(default=None),
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return VendorQuotationService(db).review(
        quotation_id,
        reviewed_by=payload.reviewed_by if payload else None,
        actor=me,
    )


@router.post(
    "/quotations/{quotation_id}/select",
    response_model=VendorQuotationRead,
    dependencies=[Depends(require("quotation:select"))],
)
def select_quotation(quotation_id: int, db: Session = Depends(get_db)):
    return VendorQuotationService(db).select(quotation_id)


@router.post(
    "/quotations/{quotation_id}/reject",
    response_model=VendorQuotationRead,
    dependencies=[Depends(require("quotation:reject"))],
)
def reject_quotation(
    quotation_id: int,
    payload: VendorQuotationReject,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return VendorQuotationService(db).reject(
        quotation_id,
        rejected_by=payload.rejected_by,
        rejection_reason=payload.rejection_reason,
        actor=me,
    )
