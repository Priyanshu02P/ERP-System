from datetime import date

import pytest

from app.config import settings
from app.master_data.manufacturer.models import Manufacturer
from app.master_data.product.models import Product
from app.master_data.unit.models import Unit
from app.procurement.purchase_order.schemas import PurchaseOrderCreate, PurchaseOrderItemCreate
from app.procurement.purchase_order.service import PurchaseOrderService
from app.procurement.supplier.models import Supplier
from app.quality.inspection.schemas import QualityInspectionCreate, QualityInspectionItemCreate
from app.quality.inspection.service import QualityInspectionService
from app.quality.weld_screening.schemas import (
    WeldBoxSchema,
    WeldIngestItem,
    WeldIngestRequest,
    WeldReviewUpsert,
)
from app.quality.weld_screening.service import WeldScreeningService, resolve_safe_artifact_path
from app.shared.enums import (
    ProductType,
    QCDisposition,
    QCItemDisposition,
    SupplierCategory,
    WeldHumanVerdict,
    WeldScreeningStatus,
    WeldVerdict,
)
from app.shared.exceptions import ConflictError, PermissionDeniedError, ValidationError
from app.shared.security.policy import Principal
from app.wms.goods_receipt.schemas import GoodsReceiptCreate, GoodsReceiptItemCreate
from app.wms.goods_receipt.service import GoodsReceiptService
from app.wms.inventory.models import Inventory
from app.wms.warehouse_structure.models.location import Location
from app.wms.warehouse_structure.models.warehouse import Warehouse


def _principal(user_id: int, username: str, perms: set[str]) -> Principal:
    return Principal(
        kind="user",
        user_id=user_id,
        username=username,
        display_name=username,
        roles=frozenset(),
        permissions=frozenset(perms),
    )


def _setup_grn_for_weld(db):
    u = Unit(code="PCS", name="Pieces")
    m = Manufacturer(code="MFG-W", name="WeldMfg")
    wh = Warehouse(code="WH-W", name="Main")
    db.add_all([u, m, wh])
    db.flush()
    loc = Location(location_code="WH-W-A", warehouse_id=wh.id)
    sup = Supplier(code="SUP-W", name="WeldSup", category=SupplierCategory.STEEL, manufacturer_id=m.id)
    prod = Product(code="PROD-W", name="Welded Frame", product_type=ProductType.WIP, unit_id=u.id)
    db.add_all([loc, sup, prod])
    db.commit()

    wh_actor = _principal(10, "wh_user", {"po:write", "po:send", "po:confirm", "grn:create"})
    po_svc = PurchaseOrderService(db)
    po = po_svc.create_po(
        PurchaseOrderCreate(
            supplier_id=sup.id,
            order_date=date.today(),
            items=[PurchaseOrderItemCreate(product_id=prod.id, quantity=10, rate=100.0)],
        ),
        actor=wh_actor,
    )
    po_svc.send(po.id, actor=_principal(11, "mgr_user", {"po:send"}))
    po_svc.confirm(po.id)
    grn = GoodsReceiptService(db).create_grn(
        GoodsReceiptCreate(
            po_id=po.id,
            items=[GoodsReceiptItemCreate(po_item_id=po.items[0].id, received_quantity=10)],
        ),
        actor=wh_actor,
    )
    return {"grn": grn, "loc": loc, "mfg": m, "prod": prod, "wh_actor": wh_actor}


def test_weld_screening_spot_check_comments_completion_and_sod8(db_session, tmp_path):
    ctx = _setup_grn_for_weld(db_session)
    old_dir = settings.ml_artifacts_dir
    settings.ml_artifacts_dir = str(tmp_path)
    try:
        (tmp_path / "weld" / "images").mkdir(parents=True)
        for name in ("p1.png", "p2.png", "r1.png", "rev1.png"):
            (tmp_path / "weld" / "images" / name).write_bytes(b"png")

        ws_svc = WeldScreeningService(db_session)
        ing = ws_svc.ingest(
            WeldIngestRequest(
                run_id="run-weld-1",
                items=[
                    WeldIngestItem(
                        image="images/p1.png",
                        grn_number=ctx["grn"].grn_number,
                        grn_item_ref="PROD-W",
                        verdict=WeldVerdict.PASS,
                        p_notok=0.05,
                        verdict_confidence=0.95,
                    ),
                    WeldIngestItem(
                        image="images/p2.png",
                        grn_number=ctx["grn"].grn_number,
                        grn_item_ref="PROD-W",
                        verdict=WeldVerdict.PASS,
                        p_notok=0.08,
                        verdict_confidence=0.92,
                    ),
                    WeldIngestItem(
                        image="images/r1.png",
                        grn_number=ctx["grn"].grn_number,
                        grn_item_ref="PROD-W",
                        verdict=WeldVerdict.REJECT,
                        p_notok=0.91,
                        verdict_confidence=0.91,
                        boxes=[WeldBoxSchema(cls="Bad Weld", conf=0.91, xyxy_n=[0.1, 0.1, 0.5, 0.5])],
                    ),
                    WeldIngestItem(
                        image="images/rev1.png",
                        grn_number=ctx["grn"].grn_number,
                        grn_item_ref="PROD-W",
                        verdict=WeldVerdict.REVIEW,
                        p_notok=0.55,
                        verdict_confidence=0.55,
                    ),
                ],
            ),
            artifacts_dir=tmp_path,
        )
        assert ing.screenings_created == 1
        sid = ing.screening_ids[0]
        detail = ws_svc.get_screening_detail(sid)
        # Spot-check rate 10% over 2 PASS images -> min 1 spot-check selected
        assert len(detail.spot_check_image_ids) == 1
        # Risk-sorted: REVIEW first, then REJECT, then PASS
        assert detail.images[0].prediction.verdict == WeldVerdict.REVIEW
        assert detail.images[1].prediction.verdict == WeldVerdict.REJECT

        qc_actor = _principal(20, "qc_insp", {"qcai:read", "qcai:review", "qc:create"})
        rev_img = detail.images[0]
        rej_img = detail.images[1]
        spot_img = next(i for i in detail.images if i.is_spot_check)

        # REVIEW requires a comment
        with pytest.raises(ValidationError):
            ws_svc.review_image(sid, rev_img.image_id, WeldReviewUpsert(human_verdict=WeldHumanVerdict.OK), actor=qc_actor)

        r_rev = ws_svc.review_image(
            sid,
            rev_img.image_id,
            WeldReviewUpsert(human_verdict=WeldHumanVerdict.NOT_OK, comment="Slag inclusion"),
            actor=qc_actor,
        )
        assert r_rev.agrees_with_ai is None

        # Disagreeing with REJECT requires a comment; agreeing does not
        with pytest.raises(ValidationError):
            ws_svc.review_image(sid, rej_img.image_id, WeldReviewUpsert(human_verdict=WeldHumanVerdict.OK), actor=qc_actor)

        r_rej = ws_svc.review_image(
            sid, rej_img.image_id, WeldReviewUpsert(human_verdict=WeldHumanVerdict.NOT_OK), actor=qc_actor
        )
        assert r_rej.agrees_with_ai is True

        # Cannot complete until spot-check PASS image is also reviewed
        with pytest.raises(ConflictError):
            ws_svc.complete_screening(sid, actor=qc_actor)

        # Disagreeing with PASS requires comment and records agrees_with_ai=False
        r_spot = ws_svc.review_image(
            sid,
            spot_img.image_id,
            WeldReviewUpsert(human_verdict=WeldHumanVerdict.NOT_OK, comment="Missed crack"),
            actor=qc_actor,
        )
        assert r_spot.agrees_with_ai is False

        # SoD-8 blocks the user who received the GRN from completing the screening
        with pytest.raises(PermissionDeniedError):
            ws_svc.complete_screening(sid, actor=ctx["wh_actor"])

        completed = ws_svc.complete_screening(sid, actor=qc_actor)
        assert completed.status == WeldScreeningStatus.REVIEWED

        # Stats: n < 30 suppresses percentages, but counts false-negative signal
        st = ws_svc.get_stats()
        assert st.total_reviews == 3
        assert st.agreement_rate is None
        assert st.ai_pass_human_not_ok_count == 1
    finally:
        settings.ml_artifacts_dir = old_dir


def test_qc_integration_conflict_parameter_results_and_enforcement(db_session, tmp_path):
    ctx = _setup_grn_for_weld(db_session)
    old_dir = settings.ml_artifacts_dir
    old_enf = settings.qc_ai_enforcement
    settings.ml_artifacts_dir = str(tmp_path)
    try:
        (tmp_path / "weld" / "images").mkdir(parents=True)
        (tmp_path / "weld" / "images" / "bad.png").write_bytes(b"png")

        ws_svc = WeldScreeningService(db_session)
        ing = ws_svc.ingest(
            WeldIngestRequest(
                run_id="run-qc-1",
                items=[
                    WeldIngestItem(
                        image="images/bad.png",
                        grn_number=ctx["grn"].grn_number,
                        grn_item_ref="PROD-W",
                        verdict=WeldVerdict.REJECT,
                        p_notok=0.92,
                        verdict_confidence=0.92,
                    )
                ],
            ),
            artifacts_dir=tmp_path,
        )
        sid = ing.screening_ids[0]
        detail = ws_svc.get_screening_detail(sid)
        qc_actor = _principal(20, "qc_insp", {"qcai:read", "qcai:review", "qc:create"})
        ws_svc.review_image(
            sid, detail.images[0].image_id, WeldReviewUpsert(human_verdict=WeldHumanVerdict.NOT_OK), actor=qc_actor
        )
        ws_svc.complete_screening(sid, actor=qc_actor)

        qc_svc = QualityInspectionService(db_session)
        grn_item_id = ctx["grn"].items[0].id

        # Strict mode blocks missing screening_id when screening exists
        settings.qc_ai_enforcement = "strict"
        with pytest.raises(ConflictError):
            qc_svc.create_qc(
                QualityInspectionCreate(
                    grn_id=ctx["grn"].id,
                    items=[
                        QualityInspectionItemCreate(
                            grn_item_id=grn_item_id,
                            disposition=QCItemDisposition.REJECT,
                            rejected_quantity=10,
                        )
                    ],
                ),
                actor=qc_actor,
            )

        # ACCEPT with a NOT_OK image raises 409 ai_evidence_conflict
        with pytest.raises(ConflictError) as exc:
            qc_svc.create_qc(
                QualityInspectionCreate(
                    grn_id=ctx["grn"].id,
                    items=[
                        QualityInspectionItemCreate(
                            grn_item_id=grn_item_id,
                            disposition=QCItemDisposition.ACCEPT,
                            accepted_quantity=10,
                            putaway_location_id=ctx["loc"].id,
                            screening_id=sid,
                        )
                    ],
                ),
                actor=qc_actor,
            )
        assert exc.value.code == "ai_evidence_conflict"

        # REJECT with screening_id succeeds, appends parameter_results, and never creates Inventory
        qc = qc_svc.create_qc(
            QualityInspectionCreate(
                grn_id=ctx["grn"].id,
                items=[
                    QualityInspectionItemCreate(
                        grn_item_id=grn_item_id,
                        disposition=QCItemDisposition.REJECT,
                        rejected_quantity=10,
                        screening_id=sid,
                    )
                ],
            ),
            actor=qc_actor,
        )
        assert qc.overall_disposition == QCDisposition.REJECTED
        assert qc.items[0].parameter_results[0]["parameter"] == "Weld visual inspection"
        assert qc.items[0].parameter_results[0]["result"] == "FAIL"
        assert db_session.query(Inventory).count() == 0
        assert ws_svc.get(sid).qc_item_id == qc.items[0].id
    finally:
        settings.ml_artifacts_dir = old_dir
        settings.qc_ai_enforcement = old_enf


def test_safe_artifact_path_blocks_traversal(tmp_path):
    with pytest.raises(ValidationError):
        resolve_safe_artifact_path("../secret.txt", artifacts_dir=tmp_path)
    with pytest.raises(ValidationError):
        resolve_safe_artifact_path("/etc/passwd", artifacts_dir=tmp_path)
