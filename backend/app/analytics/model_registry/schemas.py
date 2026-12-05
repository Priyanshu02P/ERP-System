from datetime import date, datetime
from typing import Any, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.shared.enums import MlDocStatus, MlModule, MlRunStatus, PredictionSource
from app.shared.schemas_common import ORMBase


class MlModelRunRead(ORMBase):
    model_config = ConfigDict(from_attributes=True, protected_namespaces=())

    id: int
    run_id: str
    model_id: int
    run_date: date
    data_through: Optional[str] = None
    is_simulated: bool
    prediction_source: PredictionSource
    source_uri: Optional[str] = None
    pack_checksum: str
    loaded_at: datetime
    loaded_by_user_id: Optional[int] = None
    status: MlRunStatus
    metadata_json: Optional[dict[str, Any]] = None


class MlModelRead(ORMBase):
    id: int
    code: str
    name: str
    module: MlModule
    doc_status: MlDocStatus
    runs: List[MlModelRunRead] = []


class PackLoadRequest(BaseModel):
    pack_dir: Optional[str] = Field(None, description="Defaults to settings.ml_artifacts_dir")
    only: Optional[str] = Field(None, description="Optional single model code to load")
    dry_run: bool = False


class ModelLoadResult(BaseModel):
    model: str
    run_id: str
    status: str  # loaded | skipped_idempotent | dry_run
    rows_loaded: int = 0
    details: Optional[dict[str, Any]] = None


class PackLoadResponse(BaseModel):
    pack_version: str
    pack_checksum: str
    dry_run: bool
    results: List[ModelLoadResult]
