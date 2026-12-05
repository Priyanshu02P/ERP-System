from datetime import date
from typing import Any, List, Optional

from sqlalchemy.orm import Session

from app.analytics.model_registry.models import MlModel, MlModelRun
from app.analytics.model_registry.repository import MlModelRepository, MlModelRunRepository
from app.shared.base_service import BaseService
from app.shared.enums import MlDocStatus, MlModule, MlRunStatus, PredictionSource
from app.shared.exceptions import NotFoundError
from app.shared.mixins import utcnow
from app.shared.security.policy import Principal

DEFAULT_MODEL_CATALOG: tuple[tuple[str, str, MlModule, MlDocStatus], ...] = (
    ("qa-weld", "Weld defect inspection", MlModule.QUALITY, MlDocStatus.PARTIAL),
    ("pm-rul", "Predictive maintenance (RUL)", MlModule.MAINTENANCE, MlDocStatus.RESULTS),
    ("wms-demand", "Demand forecast", MlModule.WMS, MlDocStatus.RESULTS),
    ("wms-replenish", "Replenishment planner", MlModule.WMS, MlDocStatus.RESULTS),
    ("proc-leadtime", "Lead time & delay", MlModule.PROCUREMENT, MlDocStatus.PENDING),
    ("proc-defect", "Defect rate", MlModule.PROCUREMENT, MlDocStatus.PENDING),
    ("proc-compliance", "Compliance breach", MlModule.PROCUREMENT, MlDocStatus.PENDING),
    ("proc-price", "Price anomaly detection", MlModule.PROCUREMENT, MlDocStatus.PENDING),
    ("proc-spend", "Spend forecast", MlModule.PROCUREMENT, MlDocStatus.PENDING),
    ("proc-supplier-risk", "Supplier risk score", MlModule.PROCUREMENT, MlDocStatus.PENDING),
)


class ModelRegistryService(BaseService[MlModel]):
    """Registry of analytics models and their loaded/live execution runs."""

    def __init__(self, db: Session):
        self.db = db
        self.repository = MlModelRepository(db)
        self.run_repository = MlModelRunRepository(db)
        super().__init__(self.repository, entity_name="MlModel")

    def ensure_catalog(self) -> List[MlModel]:
        models: List[MlModel] = []
        for code, name, module, doc_status in DEFAULT_MODEL_CATALOG:
            existing = self.repository.get_by_code(code)
            if existing is None:
                existing = MlModel(code=code, name=name, module=module, doc_status=doc_status)
                self.db.add(existing)
                self.db.flush()
            models.append(existing)
        self.db.commit()
        for m in models:
            self.db.refresh(m)
        return models

    def list_models(self) -> List[MlModel]:
        self.ensure_catalog()
        return self.repository.get_all()

    def get_by_code(self, code: str) -> MlModel:
        self.ensure_catalog()
        model = self.repository.get_by_code(code)
        if model is None:
            raise NotFoundError(f"MlModel with code={code} not found")
        return model

    def list_runs(self, model_code: Optional[str] = None, skip: int = 0, limit: int = 100) -> List[MlModelRun]:
        if model_code:
            model = self.get_by_code(model_code)
            return self.run_repository.list_by_model(model.id)
        return self.run_repository.list_all(skip=skip, limit=limit)

    def get_active_run(self, model_code: str) -> Optional[MlModelRun]:
        model = self.repository.get_by_code(model_code)
        if model is None:
            return None
        return self.run_repository.get_active_for_model(model.id)

    def find_idempotent_run(self, model_code: str, run_id: str, pack_checksum: str) -> Optional[MlModelRun]:
        model = self.repository.get_by_code(model_code)
        if model is None:
            return None
        return self.run_repository.get_by_idempotent_key(model.id, run_id, pack_checksum)

    def register_run(
        self,
        *,
        model_code: str,
        run_id: str,
        run_date: date,
        data_through: Optional[str],
        is_simulated: bool,
        prediction_source: PredictionSource,
        source_uri: Optional[str],
        pack_checksum: str,
        metadata_json: Optional[dict[str, Any]] = None,
        actor: Optional[Principal] = None,
    ) -> MlModelRun:
        model = self.get_by_code(model_code)
        existing = self.run_repository.get_by_idempotent_key(model.id, run_id, pack_checksum)
        if existing is not None:
            return existing

        # Supersede any previously active run for this model; old predictions remain queryable.
        active = self.run_repository.get_active_for_model(model.id)
        if active is not None:
            active.status = MlRunStatus.SUPERSEDED
            self.db.add(active)

        run = MlModelRun(
            run_id=run_id,
            model_id=model.id,
            run_date=run_date,
            data_through=data_through,
            is_simulated=is_simulated,
            prediction_source=prediction_source,
            source_uri=source_uri,
            pack_checksum=pack_checksum,
            loaded_at=utcnow(),
            loaded_by_user_id=actor.user_id if actor else None,
            status=MlRunStatus.ACTIVE,
            metadata_json=metadata_json,
        )
        self.db.add(run)
        self.db.flush()
        return run
