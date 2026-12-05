from datetime import datetime
from typing import Any, List, Optional

from pydantic import BaseModel, Field

from app.shared.enums import PredictionSource, WeldHumanVerdict, WeldScreeningStatus, WeldVerdict
from app.shared.schemas_common import ORMBase


class WeldBoxSchema(BaseModel):
    cls: str
    conf: float = Field(..., ge=0.0, le=1.0)
    xyxy_n: List[float] = Field(..., min_length=4, max_length=4)


class WeldIngestItem(BaseModel):
    image: str = Field(..., min_length=1, max_length=255)
    grn_number: Optional[str] = None
    grn_item_ref: Optional[str] = None
    grn_id: Optional[int] = None
    grn_item_id: Optional[int] = None
    verdict: WeldVerdict
    p_notok: float = Field(..., ge=0.0, le=1.0)
    verdict_confidence: float = Field(..., ge=0.0, le=1.0)
    sent_to_human: Optional[bool] = None
    s_any: float = Field(1.0, ge=0.0, le=1.0)
    boxes: List[WeldBoxSchema] = Field(default_factory=list)
    pipeline: str = "P2_filt"
    gt_label: Optional[str] = None
    width: int = 640
    height: int = 640
    is_simulated: bool = True


class WeldIngestRequest(BaseModel):
    run_id: Optional[str] = None
    policy_hash: Optional[str] = None
    items: List[WeldIngestItem] = Field(..., min_length=1)


class WeldReviewUpsert(BaseModel):
    human_verdict: WeldHumanVerdict
    comment: Optional[str] = Field(None, max_length=500)


class WeldReviewRead(ORMBase):
    id: int
    screening_id: Optional[int] = None
    image_id: int
    human_verdict: WeldHumanVerdict
    agrees_with_ai: Optional[bool] = None
    comment: Optional[str] = None
    reviewer: str
    reviewer_user_id: Optional[int] = None
    reviewed_at: datetime


class WeldPredictionRead(ORMBase):
    id: int
    image_id: int
    run_id: str
    pipeline: str
    verdict: WeldVerdict
    p_notok: float
    verdict_confidence: float
    sent_to_human: bool
    s_any: float
    boxes: List[dict[str, Any]]
    policy_hash: Optional[str] = None
    is_simulated: bool
    prediction_source: PredictionSource


class WeldImageItemRead(BaseModel):
    image_id: int
    file_ref: str
    width: int
    height: int
    grn_id: Optional[int] = None
    grn_item_id: Optional[int] = None
    gt_label: Optional[str] = None
    captured_at: Optional[datetime] = None
    prediction: Optional[WeldPredictionRead] = None
    review: Optional[WeldReviewRead] = None
    is_spot_check: bool = False
    requires_review: bool = False


class WeldScreeningRead(ORMBase):
    id: int
    ws_number: str
    grn_id: int
    grn_item_id: int
    run_id: str
    status: WeldScreeningStatus
    total_images: int
    pass_count: int
    reject_count: int
    review_count: int
    spot_check_image_ids: List[int] = []
    reviewed_count: int
    is_simulated: bool
    prediction_source: PredictionSource
    reviewed_by: Optional[str] = None
    reviewed_by_user_id: Optional[int] = None
    reviewed_at: Optional[datetime] = None
    qc_item_id: Optional[int] = None
    grn_number: Optional[str] = None
    product_id: Optional[int] = None
    product_code: Optional[str] = None
    product_name: Optional[str] = None
    ok_count: int = 0
    not_ok_count: int = 0


class WeldScreeningDetailRead(WeldScreeningRead):
    images: List[WeldImageItemRead] = []


class WeldQueueItemRead(BaseModel):
    screening_id: int
    ws_number: str
    grn_id: int
    grn_number: Optional[str] = None
    grn_item_id: int
    image_id: int
    file_ref: str
    verdict: WeldVerdict
    p_notok: float
    verdict_confidence: float
    is_spot_check: bool
    reviewed: bool
    human_verdict: Optional[WeldHumanVerdict] = None
    is_simulated: bool


class WeldReviewerCount(BaseModel):
    reviewer: str
    count: int


class WeldStatsRead(BaseModel):
    total_reviews: int
    directional_reviews: int
    agreement_count: int
    agreement_rate: Optional[float] = None  # suppressed when total_reviews < 30 per §6.8
    ai_pass_human_not_ok_count: int
    ai_reject_human_ok_count: int
    review_verdict_count: int
    total_predictions: int
    review_share: Optional[float] = None  # suppressed when total_predictions < 30
    reviews_per_reviewer: List[WeldReviewerCount] = []
    policy: Optional[dict[str, Any]] = None


class WeldIngestResponse(BaseModel):
    run_id: str
    images_ingested: int
    screenings_created: int
    library_images: int
    screening_ids: List[int]
