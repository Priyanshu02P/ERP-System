from typing import List, Optional

from fastapi import APIRouter, Body, Depends, Query
from sqlalchemy.orm import Session

from app.db.connection import get_db
from app.quality.inspection.schemas import (
    QualityInspectionCreate,
    QualityInspectionRead,
    QualityInspectionApproveDeviation,
)
from app.quality.inspection.service import QualityInspectionService
from app.shared.security.dependencies import get_principal, require
from app.shared.security.policy import Principal

router = APIRouter(prefix="/quality-inspections", tags=["Quality Inspections"])


@router.post("", response_model=QualityInspectionRead, status_code=201, dependencies=[Depends(require("qc:create"))])
def create_qc(
    payload: QualityInspectionCreate,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return QualityInspectionService(db).create_qc(payload, actor=me)


@router.get("", response_model=List[QualityInspectionRead], dependencies=[Depends(require("qc:read"))])
def list_qcs(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    grn_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    service = QualityInspectionService(db)
    if grn_id:
        result = service.get_by_grn(grn_id)
        return [result] if result else []
    return service.get_page(skip=skip, limit=limit)


@router.get("/{qc_id}", response_model=QualityInspectionRead, dependencies=[Depends(require("qc:read"))])
def get_qc(qc_id: int, db: Session = Depends(get_db)):
    return QualityInspectionService(db).get(qc_id)


@router.post(
    "/{qc_id}/approve-deviation",
    response_model=QualityInspectionRead,
    dependencies=[Depends(require("qc:approve_deviation"))],
)
def approve_deviation(
    qc_id: int,
    payload: Optional[QualityInspectionApproveDeviation] = Body(default=None),
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return QualityInspectionService(db).approve_deviation(
        qc_id,
        approved_by=payload.approved_by if payload else None,
        actor=me,
    )
