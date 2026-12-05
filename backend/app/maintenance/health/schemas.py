from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel

from app.shared.enums import ConfidenceTier, HealthTier, PredictionSource
from app.shared.schemas_common import ORMBase


class HealthSnapshotRead(ORMBase):
    id: int
    machine_id: int
    cycle: int
    rul_pred: float
    rul_spread: float
    p_fail_30: float
    tier: HealthTier
    confidence: ConfidenceTier
    top_sensors: List[str] = []
    rul_true: Optional[float] = None
    run_id: str
    is_simulated: bool
    prediction_source: PredictionSource
    suggested_action: str = ""
    created_at: datetime
