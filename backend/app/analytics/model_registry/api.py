from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.analytics.loader.service import PackLoaderService
from app.analytics.model_registry.schemas import (
    MlModelRead,
    MlModelRunRead,
    PackLoadRequest,
    PackLoadResponse,
)
from app.analytics.model_registry.service import ModelRegistryService
from app.db.connection import get_db
from app.shared.security.dependencies import get_principal, require
from app.shared.security.policy import Principal

router = APIRouter(prefix="/analytics", tags=["Analytics Registry & Loader"])


@router.get(
    "/models",
    response_model=List[MlModelRead],
    dependencies=[Depends(require("insight:read", "qcai:read", "maint:read", any_of=True))],
)
def list_models(db: Session = Depends(get_db)):
    return ModelRegistryService(db).list_models()


@router.get(
    "/runs",
    response_model=List[MlModelRunRead],
    dependencies=[Depends(require("insight:read", "qcai:read", "maint:read", any_of=True))],
)
def list_runs(
    model_code: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return ModelRegistryService(db).list_runs(model_code=model_code, skip=skip, limit=limit)


@router.post(
    "/runs/load",
    response_model=PackLoadResponse,
    dependencies=[Depends(require("insight:ingest"))],
)
def load_pack_runs(
    payload: PackLoadRequest,
    db: Session = Depends(get_db),
    me: Principal = Depends(get_principal),
):
    return PackLoaderService(db).load_pack(
        payload.pack_dir,
        only=payload.only,
        dry_run=payload.dry_run,
        actor=me,
    )
