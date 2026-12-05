from typing import List, Optional

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.db.connection import get_db
from app.quality.weld_screening.schemas import (
    WeldImageItemRead,
    WeldIngestRequest,
    WeldIngestResponse,
    WeldQueueItemRead,
    WeldReviewRead,
    WeldReviewUpsert,
    WeldScreeningDetailRead,
    WeldScreeningRead,
    WeldStatsRead,
)
from app.quality.weld_screening.service import WeldScreeningService
from app.shared.enums import WeldScreeningStatus, WeldVerdict
from app.shared.security.dependencies import get_principal, require
from app.shared.security.policy import Principal

router = APIRouter(tags=["Weld Screening"])


@router.get(
    "/weld-screenings",
    response_model=List[WeldScreeningRead],
    dependencies=[Depends(require("qcai:read"))],
)
def list_weld_screenings(
    status: Optional[WeldScreeningStatus] = None,
    grn_id: Optional[int] = None,
    verdict: Optional[WeldVerdict] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return WeldScreeningService(db).list_screenings(
        status=status, grn_id=grn_id, verdict=verdict, skip=skip, limit=limit
    )


@router.get(
    "/weld-screenings/queue",
    response_model=List[WeldQueueItemRead],
    dependencies=[Depends(require("qcai:read"))],
)
def get_weld_review_queue(
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return WeldScreeningService(db).get_review_queue(limit=limit)


@router.get(
    "/weld-screenings/stats",
    response_model=WeldStatsRead,
    dependencies=[Depends(require("qcai:read"))],
)
def get_weld_stats(db: Session = Depends(get_db)):
    return WeldScreeningService(db).get_stats()


@router.get(
    "/weld-screenings/feedback.jsonl",
    dependencies=[Depends(require("qcai:review"))],
)
def export_weld_feedback(db: Session = Depends(get_db)):
    content = WeldScreeningService(db).get_feedback_jsonl()
    return Response(content=content, media_type="application/x-ndjson")


@router.post(
    "/weld-screenings/ingest",
    response_model=WeldIngestResponse,
    status_code=201,
    dependencies=[Depends(require("qcai:ingest"))],
)
def ingest_weld_screenings(
    payload: WeldIngestRequest,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return WeldScreeningService(db).ingest(payload, actor=me)


@router.get(
    "/weld-screenings/{screening_id}",
    response_model=WeldScreeningDetailRead,
    dependencies=[Depends(require("qcai:read"))],
)
def get_weld_screening(screening_id: int, db: Session = Depends(get_db)):
    return WeldScreeningService(db).get_screening_detail(screening_id)


@router.put(
    "/weld-screenings/{screening_id}/images/{image_id}/review",
    response_model=WeldReviewRead,
    dependencies=[Depends(require("qcai:review"))],
)
def review_weld_image(
    screening_id: int,
    image_id: int,
    payload: WeldReviewUpsert,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return WeldScreeningService(db).review_image(screening_id, image_id, payload, actor=me)


@router.post(
    "/weld-screenings/{screening_id}/complete",
    response_model=WeldScreeningRead,
    dependencies=[Depends(require("qcai:review"))],
)
def complete_weld_screening(
    screening_id: int,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return WeldScreeningService(db).complete_screening(screening_id, actor=me)


@router.get(
    "/weld-library",
    response_model=List[WeldImageItemRead],
    dependencies=[Depends(require("qcai:read"))],
)
def list_weld_library(
    skip: int = Query(0, ge=0),
    limit: int = Query(200, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return WeldScreeningService(db).get_library_images(skip=skip, limit=limit)


@router.get(
    "/weld-images/{image_id}/file",
    dependencies=[Depends(require("qcai:read"))],
)
def get_weld_image_file(image_id: int, db: Session = Depends(get_db)):
    path = WeldScreeningService(db).get_image_file_path(image_id)
    return FileResponse(path)
