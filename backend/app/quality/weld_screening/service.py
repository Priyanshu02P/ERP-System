import hashlib
import json
import math
import random
from datetime import date
from pathlib import Path
from typing import Any, List, Optional

from sqlalchemy.orm import Session

from app.analytics.model_registry.service import ModelRegistryService
from app.config import settings
from app.quality.weld_screening.models import WeldImage, WeldPrediction, WeldReview, WeldScreening
from app.quality.weld_screening.repository import (
    WeldImageRepository,
    WeldPredictionRepository,
    WeldReviewRepository,
    WeldScreeningRepository,
)
from app.quality.weld_screening.schemas import (
    WeldImageItemRead,
    WeldIngestRequest,
    WeldIngestResponse,
    WeldPredictionRead,
    WeldQueueItemRead,
    WeldReviewerCount,
    WeldReviewRead,
    WeldReviewUpsert,
    WeldScreeningDetailRead,
    WeldScreeningRead,
    WeldStatsRead,
)
from app.shared.base_service import BaseService
from app.shared.enums import PredictionSource, WeldHumanVerdict, WeldScreeningStatus, WeldVerdict
from app.shared.exceptions import ConflictError, NotFoundError, ValidationError
from app.shared.mixins import utcnow
from app.shared.security.identity import enforce_sod, resolve_actor_identity
from app.shared.security.policy import Principal
from app.shared.transaction_logger import TransactionAction, log_transaction
from app.wms.goods_receipt.repository import GoodsReceiptRepository


_VERDICT_SORT_RANK = {
    WeldVerdict.REVIEW: 0,
    WeldVerdict.REJECT: 1,
    WeldVerdict.PASS: 2,
}


def resolve_safe_artifact_path(file_ref: str, artifacts_dir: Optional[Path] = None) -> Path:
    """Resolve `file_ref` strictly inside `ML_ARTIFACTS_DIR` (blocks traversal & symlink escapes)."""
    root = Path(artifacts_dir or settings.ml_artifacts_dir).resolve()
    raw = (file_ref or "").strip().replace("\\", "/")
    if not raw or raw.startswith("/") or (len(raw) >= 2 and raw[1] == ":"):
        raise ValidationError(f"Unsafe image path: {file_ref!r}")
    if ".." in Path(raw).parts:
        raise ValidationError(f"Path traversal rejected: {file_ref!r}")

    candidates = [root / raw]
    if not raw.startswith("weld/"):
        candidates.append(root / "weld" / raw)

    for candidate in candidates:
        resolved = candidate.resolve()
        if not resolved.is_relative_to(root):
            raise ValidationError(f"Image path escapes artifacts root: {file_ref!r}")
        if resolved.is_file():
            return resolved
    raise NotFoundError(f"Weld image file not found on disk: {file_ref}")


def normalize_artifact_relpath(file_ref: str, artifacts_dir: Optional[Path] = None) -> str:
    """Validate relative path (even if disk check is optional in unit tests) and normalize slashes."""
    root = Path(artifacts_dir or settings.ml_artifacts_dir).resolve()
    raw = (file_ref or "").strip().replace("\\", "/")
    if not raw or raw.startswith("/") or (len(raw) >= 2 and raw[1] == ":"):
        raise ValidationError(f"Unsafe image path: {file_ref!r}")
    if ".." in Path(raw).parts:
        raise ValidationError(f"Path traversal rejected: {file_ref!r}")
    candidate = (root / raw).resolve()
    if not candidate.is_relative_to(root):
        raise ValidationError(f"Image path escapes artifacts root: {file_ref!r}")
    # If stored under weld/, prefer weld/... canonical ref when present on disk
    if not raw.startswith("weld/") and (root / "weld" / raw).is_file():
        resolved_weld = (root / "weld" / raw).resolve()
        if not resolved_weld.is_relative_to(root):
            raise ValidationError(f"Image path escapes artifacts root: {file_ref!r}")
        return f"weld/{raw}"
    return raw


class WeldScreeningService(BaseService[WeldScreening]):
    """Manages weld defect image ingestion, human review queue, spot checks, and feedback export."""

    def __init__(self, db: Session):
        self.db = db
        self.repository = WeldScreeningRepository(db)
        self.image_repo = WeldImageRepository(db)
        self.prediction_repo = WeldPredictionRepository(db)
        self.review_repo = WeldReviewRepository(db)
        self.grn_repo = GoodsReceiptRepository(db)
        self.registry_service = ModelRegistryService(db)
        super().__init__(self.repository, entity_name="WeldScreening")

    def _generate_ws_number(self) -> str:
        year = date.today().year
        count = self.repository.count_for_year(year)
        return f"WS-{year}-{count + 1:05d}"

    @staticmethod
    def _compute_sha256_or_fallback(file_ref: str, artifacts_dir: Optional[Path] = None) -> str:
        root = Path(artifacts_dir or settings.ml_artifacts_dir).resolve()
        for cand in [root / file_ref, root / "weld" / file_ref]:
            if cand.is_file() and cand.resolve().is_relative_to(root):
                return hashlib.sha256(cand.read_bytes()).hexdigest()
        return hashlib.sha256(file_ref.encode("utf-8")).hexdigest()

    @staticmethod
    def _select_spot_check_ids(pass_image_ids: List[int]) -> List[int]:
        rate = float(settings.weld_pass_spot_check_rate or 0.0)
        if not pass_image_ids or rate <= 0.0:
            return []
        k = max(1, math.ceil(len(pass_image_ids) * rate))
        k = min(k, len(pass_image_ids))
        return sorted(random.sample(pass_image_ids, k))

    def _resolve_grn_line(self, item) -> tuple[Optional[int], Optional[int]]:
        if item.grn_item_id is not None:
            from app.wms.goods_receipt.models import GoodsReceiptItem

            grn_item = self.db.get(GoodsReceiptItem, item.grn_item_id)
            if grn_item is None:
                raise ValidationError(f"GoodsReceiptItem id={item.grn_item_id} does not exist")
            return grn_item.grn_id, grn_item.id

        if item.grn_number:
            grn = self.grn_repo.get_by_number(item.grn_number)
            if grn is None:
                raise ValidationError(f"GoodsReceipt {item.grn_number} does not exist")
            if item.grn_item_ref:
                for gi in grn.items:
                    if gi.po_item and gi.po_item.product and gi.po_item.product.code == item.grn_item_ref:
                        return grn.id, gi.id
                    if str(gi.id) == str(item.grn_item_ref):
                        return grn.id, gi.id
                raise ValidationError(
                    f"GoodsReceipt {item.grn_number} has no line matching grn_item_ref={item.grn_item_ref}"
                )
            if len(grn.items) == 1:
                return grn.id, grn.items[0].id
            raise ValidationError(f"grn_item_ref is required when {item.grn_number} has multiple lines")
        return None, None

    def ingest(
        self,
        payload: WeldIngestRequest,
        *,
        artifacts_dir: Optional[Path] = None,
        actor: Optional[Principal] = None,
        source: PredictionSource = PredictionSource.REPLAY,
    ) -> WeldIngestResponse:
        run_id = payload.run_id
        if not run_id:
            active_run = self.registry_service.get_active_run("qa-weld")
            run_id = active_run.run_id if active_run else "demo-weld-001"

        images_ingested = 0
        library_images = 0
        touched_grn_items: dict[int, tuple[int, List[tuple[WeldImage, WeldPrediction]]]] = {}

        for row in payload.items:
            norm_ref = normalize_artifact_relpath(row.image, artifacts_dir=artifacts_dir)
            grn_id, grn_item_id = self._resolve_grn_line(row)
            sha = self._compute_sha256_or_fallback(norm_ref, artifacts_dir=artifacts_dir)

            img = self.image_repo.get_by_ref_and_grn_item(norm_ref, grn_item_id)
            if img is None:
                img = WeldImage(
                    file_ref=norm_ref,
                    sha256=sha,
                    width=row.width,
                    height=row.height,
                    grn_id=grn_id,
                    grn_item_id=grn_item_id,
                    gt_label=row.gt_label,
                    captured_at=utcnow(),
                )
                self.db.add(img)
                self.db.flush()
                images_ingested += 1
            else:
                if row.gt_label and not img.gt_label:
                    img.gt_label = row.gt_label

            pred = self.prediction_repo.get_for_image_and_run(img.id, run_id)
            if pred is None:
                pred = WeldPrediction(
                    image_id=img.id,
                    run_id=run_id,
                    pipeline=row.pipeline,
                    verdict=row.verdict,
                    p_notok=row.p_notok,
                    verdict_confidence=row.verdict_confidence,
                    sent_to_human=row.sent_to_human if row.sent_to_human is not None else (row.verdict != WeldVerdict.PASS),
                    s_any=row.s_any,
                    boxes=[b.model_dump() for b in row.boxes],
                    policy_hash=payload.policy_hash,
                    is_simulated=row.is_simulated,
                    prediction_source=source,
                )
                self.db.add(pred)
                self.db.flush()

            if grn_item_id is None:
                library_images += 1
            else:
                touched_grn_items.setdefault(grn_item_id, (grn_id, []))[1].append((img, pred))

        screening_ids: List[int] = []
        screenings_created = 0
        for grn_item_id, (grn_id, _) in touched_grn_items.items():
            all_imgs = self.image_repo.list_by_grn_item(grn_item_id)
            img_preds = []
            for i in all_imgs:
                p = self.prediction_repo.get_for_image_and_run(i.id, run_id)
                if p is not None:
                    img_preds.append((i, p))

            pass_ids = [i.id for i, p in img_preds if p.verdict == WeldVerdict.PASS]
            reject_count = sum(1 for _, p in img_preds if p.verdict == WeldVerdict.REJECT)
            review_count = sum(1 for _, p in img_preds if p.verdict == WeldVerdict.REVIEW)

            screening = self.repository.get_by_grn_item_and_run(grn_item_id, run_id)
            if screening is None:
                spot_ids = self._select_spot_check_ids(pass_ids)
                screening = WeldScreening(
                    ws_number=self._generate_ws_number(),
                    grn_id=grn_id,
                    grn_item_id=grn_item_id,
                    run_id=run_id,
                    status=WeldScreeningStatus.PENDING_REVIEW,
                    total_images=len(img_preds),
                    pass_count=len(pass_ids),
                    reject_count=reject_count,
                    review_count=review_count,
                    spot_check_image_ids=spot_ids,
                    reviewed_count=0,
                    is_simulated=all(p.is_simulated for _, p in img_preds) if img_preds else True,
                    prediction_source=source,
                )
                self.db.add(screening)
                self.db.flush()
                screenings_created += 1
            else:
                screening.total_images = len(img_preds)
                screening.pass_count = len(pass_ids)
                screening.reject_count = reject_count
                screening.review_count = review_count
                if not screening.spot_check_image_ids and pass_ids:
                    screening.spot_check_image_ids = self._select_spot_check_ids(pass_ids)
                self.db.add(screening)

            screening_ids.append(screening.id)

        self.db.commit()
        for sid in screening_ids:
            log_transaction(
                TransactionAction.WELD_SCREENING_INGEST,
                "WeldScreening",
                sid,
                {"run_id": run_id, "images_ingested": images_ingested},
            )
        return WeldIngestResponse(
            run_id=run_id,
            images_ingested=images_ingested,
            screenings_created=screenings_created,
            library_images=library_images,
            screening_ids=screening_ids,
        )

    def _to_screening_read(self, s: WeldScreening) -> WeldScreeningRead:
        reviews = self.review_repo.list_for_screening(s.id)
        ok_count = sum(1 for r in reviews if r.human_verdict == WeldHumanVerdict.OK)
        not_ok_count = sum(1 for r in reviews if r.human_verdict == WeldHumanVerdict.NOT_OK)
        prod = s.grn_item.po_item.product if (s.grn_item and s.grn_item.po_item) else None
        return WeldScreeningRead(
            id=s.id,
            ws_number=s.ws_number,
            grn_id=s.grn_id,
            grn_item_id=s.grn_item_id,
            run_id=s.run_id,
            status=s.status,
            total_images=s.total_images,
            pass_count=s.pass_count,
            reject_count=s.reject_count,
            review_count=s.review_count,
            spot_check_image_ids=list(s.spot_check_image_ids or []),
            reviewed_count=s.reviewed_count,
            is_simulated=s.is_simulated,
            prediction_source=s.prediction_source,
            reviewed_by=s.reviewed_by,
            reviewed_by_user_id=s.reviewed_by_user_id,
            reviewed_at=s.reviewed_at,
            qc_item_id=s.qc_item_id,
            grn_number=s.grn.grn_number if s.grn else None,
            product_id=prod.id if prod else None,
            product_code=prod.code if prod else None,
            product_name=prod.name if prod else None,
            ok_count=ok_count,
            not_ok_count=not_ok_count,
        )

    def list_screenings(
        self,
        *,
        status: Optional[WeldScreeningStatus] = None,
        grn_id: Optional[int] = None,
        verdict: Optional[WeldVerdict] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[WeldScreeningRead]:
        rows = self.repository.list_filtered(status=status, grn_id=grn_id, skip=skip, limit=limit)
        if verdict is not None:
            if verdict == WeldVerdict.REVIEW:
                rows = [r for r in rows if r.review_count > 0]
            elif verdict == WeldVerdict.REJECT:
                rows = [r for r in rows if r.reject_count > 0]
            elif verdict == WeldVerdict.PASS:
                rows = [r for r in rows if r.pass_count > 0]
        return [self._to_screening_read(r) for r in rows]

    def get_screening_detail(self, screening_id: int) -> WeldScreeningDetailRead:
        s = self.get(screening_id)
        base = self._to_screening_read(s)
        spot_set = set(s.spot_check_image_ids or [])
        reviews_by_img = {r.image_id: r for r in self.review_repo.list_for_screening(s.id)}
        images = self.image_repo.list_by_grn_item(s.grn_item_id)

        items: List[WeldImageItemRead] = []
        for img in images:
            pred = self.prediction_repo.get_for_image_and_run(img.id, s.run_id) or self.prediction_repo.get_latest_for_image(img.id)
            rev = reviews_by_img.get(img.id)
            is_spot = img.id in spot_set
            requires_rev = (pred is not None and pred.verdict != WeldVerdict.PASS) or is_spot
            items.append(
                WeldImageItemRead(
                    image_id=img.id,
                    file_ref=img.file_ref,
                    width=img.width,
                    height=img.height,
                    grn_id=img.grn_id,
                    grn_item_id=img.grn_item_id,
                    gt_label=img.gt_label,
                    captured_at=img.captured_at,
                    prediction=WeldPredictionRead.model_validate(pred) if pred else None,
                    review=WeldReviewRead.model_validate(rev) if rev else None,
                    is_spot_check=is_spot,
                    requires_review=requires_rev,
                )
            )

        # Risk-sorted: REVIEW -> REJECT -> PASS (spot-check PASS before regular PASS), highest p_notok first
        items.sort(
            key=lambda it: (
                _VERDICT_SORT_RANK.get(it.prediction.verdict if it.prediction else WeldVerdict.REVIEW, 0),
                0 if it.is_spot_check else 1,
                -(it.prediction.p_notok if it.prediction else 0.0),
                it.image_id,
            )
        )
        return WeldScreeningDetailRead(**base.model_dump(), images=items)

    def review_image(
        self,
        screening_id: int,
        image_id: int,
        payload: WeldReviewUpsert,
        actor: Optional[Principal] = None,
    ) -> WeldReviewRead:
        s = self.get(screening_id)
        if s.status == WeldScreeningStatus.REVIEWED:
            raise ConflictError("This weld screening has already been completed and locked.")
        img = self.image_repo.get(image_id)
        if img is None or img.grn_item_id != s.grn_item_id:
            raise NotFoundError(f"WeldImage id={image_id} does not belong to WeldScreening id={screening_id}")

        pred = self.prediction_repo.get_for_image_and_run(img.id, s.run_id)
        if pred is None:
            raise ValidationError(f"No prediction found for image id={image_id} in run {s.run_id}")

        agrees: Optional[bool] = None
        if pred.verdict == WeldVerdict.PASS:
            agrees = payload.human_verdict == WeldHumanVerdict.OK
        elif pred.verdict == WeldVerdict.REJECT:
            agrees = payload.human_verdict == WeldHumanVerdict.NOT_OK

        comment = (payload.comment or "").strip() or None
        if pred.verdict == WeldVerdict.REVIEW and not comment:
            raise ValidationError("A comment is required when reviewing an AI REVIEW verdict.")
        if agrees is False and not comment:
            raise ValidationError("A comment is required when disagreeing with the AI verdict.")

        reviewer_name, reviewer_user_id = resolve_actor_identity(
            None if actor is not None else "inspector",
            field_name="reviewer",
            entity="WeldReview",
            entity_id=s.id,
            actor=actor,
        )

        review = self.review_repo.get_for_screening_image(s.id, img.id)
        if review is None:
            review = WeldReview(
                screening_id=s.id,
                image_id=img.id,
                human_verdict=payload.human_verdict,
                agrees_with_ai=agrees,
                comment=comment,
                reviewer=reviewer_name,
                reviewer_user_id=reviewer_user_id,
                reviewed_at=utcnow(),
            )
            self.db.add(review)
        else:
            review.human_verdict = payload.human_verdict
            review.agrees_with_ai = agrees
            review.comment = comment
            review.reviewer = reviewer_name
            review.reviewer_user_id = reviewer_user_id
            review.reviewed_at = utcnow()
            self.db.add(review)

        self.db.flush()
        if s.status == WeldScreeningStatus.PENDING_REVIEW:
            s.status = WeldScreeningStatus.IN_REVIEW
        s.reviewed_count = len(self.review_repo.list_for_screening(s.id))
        self.db.add(s)
        self.db.commit()
        self.db.refresh(review)

        log_transaction(
            TransactionAction.WELD_REVIEW,
            "WeldScreening",
            s.id,
            {
                "ws_number": s.ws_number,
                "image_id": img.id,
                "ai_verdict": pred.verdict.value,
                "human_verdict": payload.human_verdict.value,
                "agrees_with_ai": agrees,
            },
        )
        return WeldReviewRead.model_validate(review)

    def complete_screening(self, screening_id: int, actor: Optional[Principal] = None) -> WeldScreeningRead:
        s = self.get(screening_id)
        if s.status == WeldScreeningStatus.REVIEWED:
            raise ConflictError("Weld screening is already completed.")

        grn = self.grn_repo.get(s.grn_id)
        enforce_sod(
            rule="SoD-8",
            conflicting_user_id=grn.received_by_user_id if grn else None,
            entity="WeldScreening",
            entity_id=s.id,
            message="Segregation of duties violation: you cannot complete a weld screening for a GRN you received.",
            actor=actor,
        )

        spot_set = set(s.spot_check_image_ids or [])
        reviews_by_img = {r.image_id: r for r in self.review_repo.list_for_screening(s.id)}
        images = self.image_repo.list_by_grn_item(s.grn_item_id)

        missing_ids = []
        for img in images:
            pred = self.prediction_repo.get_for_image_and_run(img.id, s.run_id)
            must_review = (pred is not None and pred.verdict != WeldVerdict.PASS) or (img.id in spot_set)
            if must_review and img.id not in reviews_by_img:
                missing_ids.append(img.id)

        if missing_ids:
            raise ConflictError(
                f"Cannot complete screening: {len(missing_ids)} required/spot-check image(s) still need review."
            )

        reviewer_name, reviewer_user_id = resolve_actor_identity(
            None if actor is not None else "inspector",
            field_name="reviewed_by",
            entity="WeldScreening",
            entity_id=s.id,
            actor=actor,
        )
        s.status = WeldScreeningStatus.REVIEWED
        s.reviewed_by = reviewer_name
        s.reviewed_by_user_id = reviewer_user_id
        s.reviewed_at = utcnow()
        s.reviewed_count = len(reviews_by_img)
        self.db.add(s)
        self.db.commit()
        self.db.refresh(s)

        log_transaction(
            TransactionAction.WELD_SCREENING_COMPLETE,
            "WeldScreening",
            s.id,
            {"ws_number": s.ws_number, "reviewed_count": s.reviewed_count},
        )
        return self._to_screening_read(s)

    def get_review_queue(self, limit: int = 100) -> List[WeldQueueItemRead]:
        screenings = self.repository.list_filtered(limit=100)
        queue: List[WeldQueueItemRead] = []
        for s in screenings:
            if s.status == WeldScreeningStatus.REVIEWED:
                continue
            spot_set = set(s.spot_check_image_ids or [])
            reviews_by_img = {r.image_id: r for r in self.review_repo.list_for_screening(s.id)}
            for img in self.image_repo.list_by_grn_item(s.grn_item_id):
                pred = self.prediction_repo.get_for_image_and_run(img.id, s.run_id)
                if pred is None:
                    continue
                is_spot = img.id in spot_set
                if pred.verdict == WeldVerdict.PASS and not is_spot:
                    continue
                rev = reviews_by_img.get(img.id)
                queue.append(
                    WeldQueueItemRead(
                        screening_id=s.id,
                        ws_number=s.ws_number,
                        grn_id=s.grn_id,
                        grn_number=s.grn.grn_number if s.grn else None,
                        grn_item_id=s.grn_item_id,
                        image_id=img.id,
                        file_ref=img.file_ref,
                        verdict=pred.verdict,
                        p_notok=pred.p_notok,
                        verdict_confidence=pred.verdict_confidence,
                        is_spot_check=is_spot,
                        reviewed=rev is not None,
                        human_verdict=rev.human_verdict if rev else None,
                        is_simulated=pred.is_simulated,
                    )
                )
        queue.sort(key=lambda q: (1 if q.reviewed else 0, _VERDICT_SORT_RANK.get(q.verdict, 0), -q.p_notok))
        return queue[:limit]

    def get_library_images(self, skip: int = 0, limit: int = 200) -> List[WeldImageItemRead]:
        imgs = self.image_repo.list_library(skip=skip, limit=limit)
        out: List[WeldImageItemRead] = []
        for img in imgs:
            pred = self.prediction_repo.get_latest_for_image(img.id)
            out.append(
                WeldImageItemRead(
                    image_id=img.id,
                    file_ref=img.file_ref,
                    width=img.width,
                    height=img.height,
                    grn_id=None,
                    grn_item_id=None,
                    gt_label=img.gt_label,
                    captured_at=img.captured_at,
                    prediction=WeldPredictionRead.model_validate(pred) if pred else None,
                    review=None,
                    is_spot_check=False,
                    requires_review=bool(pred and pred.verdict != WeldVerdict.PASS),
                )
            )
        return out

    def get_image_file_path(self, image_id: int) -> Path:
        img = self.image_repo.get(image_id)
        if img is None:
            raise NotFoundError(f"WeldImage with id={image_id} not found")
        return resolve_safe_artifact_path(img.file_ref)

    def get_stats(self) -> WeldStatsRead:
        reviews = self.db.query(WeldReview).all()
        preds = self.db.query(WeldPrediction).all()

        directional = [r for r in reviews if r.agrees_with_ai is not None]
        agree_count = sum(1 for r in directional if r.agrees_with_ai is True)

        # False-negative signal: AI PASS marked NOT_OK by human
        fn_signal = 0
        fp_signal = 0
        for r in reviews:
            pred = (
                self.prediction_repo.get_for_image_and_run(r.image_id, r.screening.run_id)
                if r.screening
                else self.prediction_repo.get_latest_for_image(r.image_id)
            )
            if pred is None:
                continue
            if pred.verdict == WeldVerdict.PASS and r.human_verdict == WeldHumanVerdict.NOT_OK:
                fn_signal += 1
            elif pred.verdict == WeldVerdict.REJECT and r.human_verdict == WeldHumanVerdict.OK:
                fp_signal += 1

        review_verdict_count = sum(1 for p in preds if p.verdict == WeldVerdict.REVIEW)
        total_reviews = len(reviews)
        total_preds = len(preds)

        # Suppress percentages when n < 30 per §6.8
        agreement_rate = round(agree_count / len(directional), 4) if (total_reviews >= 30 and directional) else None
        review_share = round(review_verdict_count / total_preds, 4) if total_preds >= 30 else None

        by_reviewer: dict[str, int] = {}
        for r in reviews:
            by_reviewer[r.reviewer] = by_reviewer.get(r.reviewer, 0) + 1

        active_run = self.registry_service.get_active_run("qa-weld")
        policy_meta: Optional[dict[str, Any]] = None
        if active_run and active_run.metadata_json:
            policy_meta = active_run.metadata_json
        else:
            cfg_path = Path(settings.ml_artifacts_dir) / "weld" / "deployment_config.json"
            if cfg_path.is_file():
                try:
                    policy_meta = json.loads(cfg_path.read_text(encoding="utf-8"))
                except Exception:
                    policy_meta = None

        return WeldStatsRead(
            total_reviews=total_reviews,
            directional_reviews=len(directional),
            agreement_count=agree_count,
            agreement_rate=agreement_rate,
            ai_pass_human_not_ok_count=fn_signal,
            ai_reject_human_ok_count=fp_signal,
            review_verdict_count=review_verdict_count,
            total_predictions=total_preds,
            review_share=review_share,
            reviews_per_reviewer=[
                WeldReviewerCount(reviewer=k, count=v) for k, v in sorted(by_reviewer.items())
            ],
            policy=policy_meta,
        )

    def get_feedback_jsonl(self) -> str:
        reviews = self.db.query(WeldReview).order_by(WeldReview.id.asc()).all()
        lines: List[str] = []
        for r in reviews:
            img = r.image
            pred = (
                self.prediction_repo.get_for_image_and_run(r.image_id, r.screening.run_id)
                if r.screening
                else self.prediction_repo.get_latest_for_image(r.image_id)
            )
            lines.append(
                json.dumps(
                    {
                        "review_id": r.id,
                        "screening_id": r.screening_id,
                        "ws_number": r.screening.ws_number if r.screening else None,
                        "image_id": r.image_id,
                        "file_ref": img.file_ref if img else None,
                        "sha256": img.sha256 if img else None,
                        "run_id": pred.run_id if pred else None,
                        "ai_verdict": pred.verdict.value if pred else None,
                        "p_notok": pred.p_notok if pred else None,
                        "human_verdict": r.human_verdict.value,
                        "agrees_with_ai": r.agrees_with_ai,
                        "comment": r.comment,
                        "reviewer": r.reviewer,
                        "reviewed_at": r.reviewed_at.isoformat(),
                    }
                )
            )
        return "\n".join(lines) + ("\n" if lines else "")
