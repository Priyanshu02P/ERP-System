from typing import List, Optional

from sqlalchemy import extract
from sqlalchemy.orm import Session

from app.quality.weld_screening.models import WeldImage, WeldPrediction, WeldReview, WeldScreening
from app.shared.base_repository import BaseRepository
from app.shared.enums import WeldScreeningStatus


class WeldImageRepository(BaseRepository[WeldImage]):
    def __init__(self, db: Session):
        super().__init__(WeldImage, db)

    def get_by_ref_and_grn_item(self, file_ref: str, grn_item_id: Optional[int]) -> Optional[WeldImage]:
        q = self.db.query(WeldImage).filter(WeldImage.file_ref == file_ref)
        if grn_item_id is None:
            q = q.filter(WeldImage.grn_item_id.is_(None))
        else:
            q = q.filter(WeldImage.grn_item_id == grn_item_id)
        return q.first()

    def list_by_grn_item(self, grn_item_id: int) -> List[WeldImage]:
        return (
            self.db.query(WeldImage)
            .filter(WeldImage.grn_item_id == grn_item_id)
            .order_by(WeldImage.id.asc())
            .all()
        )

    def list_library(self, skip: int = 0, limit: int = 200) -> List[WeldImage]:
        return (
            self.db.query(WeldImage)
            .filter(WeldImage.grn_item_id.is_(None))
            .order_by(WeldImage.id.asc())
            .offset(skip)
            .limit(limit)
            .all()
        )


class WeldPredictionRepository(BaseRepository[WeldPrediction]):
    def __init__(self, db: Session):
        super().__init__(WeldPrediction, db)

    def get_for_image_and_run(self, image_id: int, run_id: str) -> Optional[WeldPrediction]:
        return (
            self.db.query(WeldPrediction)
            .filter(WeldPrediction.image_id == image_id, WeldPrediction.run_id == run_id)
            .first()
        )

    def get_latest_for_image(self, image_id: int) -> Optional[WeldPrediction]:
        return (
            self.db.query(WeldPrediction)
            .filter(WeldPrediction.image_id == image_id)
            .order_by(WeldPrediction.id.desc())
            .first()
        )


class WeldScreeningRepository(BaseRepository[WeldScreening]):
    def __init__(self, db: Session):
        super().__init__(WeldScreening, db)

    def count_for_year(self, year: int) -> int:
        return (
            self.db.query(WeldScreening)
            .filter(WeldScreening.ws_number.like(f"WS-{year}-%"))
            .count()
        )

    def get_by_grn_item_and_run(self, grn_item_id: int, run_id: str) -> Optional[WeldScreening]:
        return (
            self.db.query(WeldScreening)
            .filter(WeldScreening.grn_item_id == grn_item_id, WeldScreening.run_id == run_id)
            .first()
        )

    def list_for_grn_item(self, grn_item_id: int) -> List[WeldScreening]:
        return (
            self.db.query(WeldScreening)
            .filter(WeldScreening.grn_item_id == grn_item_id)
            .order_by(WeldScreening.id.desc())
            .all()
        )

    def list_filtered(
        self,
        *,
        status: Optional[WeldScreeningStatus] = None,
        grn_id: Optional[int] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[WeldScreening]:
        q = self.db.query(WeldScreening)
        if status is not None:
            q = q.filter(WeldScreening.status == status)
        if grn_id is not None:
            q = q.filter(WeldScreening.grn_id == grn_id)
        return q.order_by(WeldScreening.id.desc()).offset(skip).limit(limit).all()


class WeldReviewRepository(BaseRepository[WeldReview]):
    def __init__(self, db: Session):
        super().__init__(WeldReview, db)

    def get_for_screening_image(self, screening_id: int, image_id: int) -> Optional[WeldReview]:
        return (
            self.db.query(WeldReview)
            .filter(WeldReview.screening_id == screening_id, WeldReview.image_id == image_id)
            .first()
        )

    def list_for_screening(self, screening_id: int) -> List[WeldReview]:
        return (
            self.db.query(WeldReview)
            .filter(WeldReview.screening_id == screening_id)
            .order_by(WeldReview.id.asc())
            .all()
        )
