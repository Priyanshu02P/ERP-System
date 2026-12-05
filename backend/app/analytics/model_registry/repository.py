from typing import List, Optional

from sqlalchemy.orm import Session

from app.analytics.model_registry.models import MlModel, MlModelRun
from app.shared.base_repository import BaseRepository
from app.shared.enums import MlRunStatus


class MlModelRepository(BaseRepository[MlModel]):
    def __init__(self, db: Session):
        super().__init__(MlModel, db)

    def get_by_code(self, code: str) -> Optional[MlModel]:
        return self.db.query(MlModel).filter(MlModel.code == code).first()


class MlModelRunRepository(BaseRepository[MlModelRun]):
    def __init__(self, db: Session):
        super().__init__(MlModelRun, db)

    def get_active_for_model(self, model_id: int) -> Optional[MlModelRun]:
        return (
            self.db.query(MlModelRun)
            .filter(MlModelRun.model_id == model_id, MlModelRun.status == MlRunStatus.ACTIVE)
            .order_by(MlModelRun.id.desc())
            .first()
        )

    def get_by_idempotent_key(self, model_id: int, run_id: str, pack_checksum: str) -> Optional[MlModelRun]:
        return (
            self.db.query(MlModelRun)
            .filter(
                MlModelRun.model_id == model_id,
                MlModelRun.run_id == run_id,
                MlModelRun.pack_checksum == pack_checksum,
            )
            .first()
        )

    def list_by_model(self, model_id: int) -> List[MlModelRun]:
        return (
            self.db.query(MlModelRun)
            .filter(MlModelRun.model_id == model_id)
            .order_by(MlModelRun.id.desc())
            .all()
        )

    def list_all(self, skip: int = 0, limit: int = 100) -> List[MlModelRun]:
        return (
            self.db.query(MlModelRun)
            .order_by(MlModelRun.id.desc())
            .offset(skip)
            .limit(limit)
            .all()
        )
