from datetime import date

import pytest

from app.analytics.insights.models import (
    MlPoRisk,
    MlPriceAnomaly,
    MlReplenishment,
    MlSpendForecast,
    MlSupplierRisk,
)
from app.analytics.insights.schemas import PriceAnomalyDispositionRequest, ReplenishmentDraftPRRequest
from app.analytics.insights.service import InsightService
from app.analytics.model_registry.service import ModelRegistryService
from app.master_data.manufacturer.models import Manufacturer
from app.master_data.product.models import Product
from app.master_data.unit.models import Unit
from app.procurement.purchase_order.schemas import PurchaseOrderCreate, PurchaseOrderItemCreate
from app.procurement.purchase_order.service import PurchaseOrderService
from app.procurement.supplier.models import Supplier
from app.shared.enums import (
    AnomalyDisposition,
    InventoryStatus,
    PRStatus,
    PredictionSource,
    ProductType,
    ReliabilityGrade,
    RiskBand,
    SupplierCategory,
)
from app.shared.exceptions import ConflictError, ValidationError
from app.shared.security.policy import Principal
from app.wms.inventory.models import Inventory
from app.wms.warehouse_structure.models.location import Location
from app.wms.warehouse_structure.models.warehouse import Warehouse


def _actor(uid=50, name="planner"):
    return Principal(
        kind="user",
        user_id=uid,
        username=name,
        display_name=name,
        roles=frozenset(),
        permissions=frozenset({"insight:read", "pr:create", "po:read"}),
    )


def test_replenishment_staleness_open_po_netting_and_grade_c_guard(db_session):
    u = Unit(code="PCS", name="Pieces")
    mfg = Manufacturer(code="MFG-I", name="Mfg")
    wh = Warehouse(code="WH-I", name="WH")
    db_session.add_all([u, mfg, wh])
    db_session.flush()
    loc = Location(location_code="WH-I-A", warehouse_id=wh.id)
    sup = Supplier(code="SUP-I", name="Sup", category=SupplierCategory.STEEL, manufacturer_id=mfg.id)
    p_a = Product(code="P-A", name="Grade A Item", product_type=ProductType.RAW, unit_id=u.id)
    p_c = Product(code="P-C", name="Grade C Item", product_type=ProductType.RAW, unit_id=u.id)
    db_session.add_all([loc, sup, p_a, p_c])
    db_session.flush()

    # Available OK stock = 10 for P-A
    db_session.add(
        Inventory(
            product_id=p_a.id,
            manufacturer_id=mfg.id,
            location_id=loc.id,
            batch_number="B-A",
            manufacturing_date=date.today(),
            quantity=10.0,
            reserved_quantity=0.0,
            status=InventoryStatus.OK,
        )
    )
    db_session.commit()

    # Open CONFIRMED PO for 25 units of P-A
    po_svc = PurchaseOrderService(db_session)
    po = po_svc.create_po(
        PurchaseOrderCreate(
            supplier_id=sup.id,
            order_date=date.today(),
            items=[PurchaseOrderItemCreate(product_id=p_a.id, quantity=25.0, rate=100.0)],
        )
    )
    po_svc.send(po.id, approved_by="mgr")
    po_svc.confirm(po.id)

    reg = ModelRegistryService(db_session)
    reg.ensure_catalog()
    reg.register_run(
        model_code="wms-replenish",
        run_id="20260919-095409",
        run_date=date(2026, 9, 19),
        data_through="2025-12",  # stale (> 30 days)
        is_simulated=True,
        prediction_source=PredictionSource.REPLAY,
        source_uri="wms/replenishment.csv",
        pack_checksum="chk1",
    )
    db_session.add_all([
        MlReplenishment(
            product_id=p_a.id,
            run_id="20260919-095409",
            order_up_to=100.0,
            safety_stock=20.0,
            recommended_order_qty=100.0,
            as_of="2026-01",
            reliability_grade=ReliabilityGrade.A,
            is_simulated=True,
        ),
        MlReplenishment(
            product_id=p_c.id,
            run_id="20260919-095409",
            order_up_to=50.0,
            safety_stock=10.0,
            recommended_order_qty=50.0,
            as_of="2026-01",
            reliability_grade=ReliabilityGrade.C,
            grade_reason="frequent demand spikes",
            is_simulated=True,
        ),
    ])
    db_session.commit()

    svc = InsightService(db_session)
    rep = svc.get_replenishment()
    assert rep.stale is True
    item_a = next(i for i in rep.items if i.product_id == p_a.id)
    # net_order_qty = 100 - (10 avail + 25 open PO) = 65
    assert item_a.available_stock == 10.0
    assert item_a.open_po_qty == 25.0
    assert item_a.net_order_qty == 65.0

    actor = _actor()
    # Must acknowledge staleness
    with pytest.raises(ConflictError):
        svc.create_replenishment_draft_pr(
            ReplenishmentDraftPRRequest(product_ids=[p_a.id], acknowledge_stale=False),
            actor=actor,
        )

    # Grade-C SKU cannot be bulk-selected
    with pytest.raises(ValidationError):
        svc.create_replenishment_draft_pr(
            ReplenishmentDraftPRRequest(product_ids=[p_c.id], acknowledge_stale=True),
            actor=actor,
        )

    # Valid draft PR uses netted quantity (65)
    pr = svc.create_replenishment_draft_pr(
        ReplenishmentDraftPRRequest(product_ids=[p_a.id], acknowledge_stale=True),
        actor=actor,
    )
    assert pr.status == PRStatus.DRAFT
    assert pr.items[0].quantity == pytest.approx(65.0)


def test_procurement_insights_and_anomaly_disposition(db_session):
    u = Unit(code="PCS", name="Pieces")
    mfg = Manufacturer(code="MFG-P", name="Mfg")
    db_session.add_all([u, mfg])
    db_session.flush()
    sup = Supplier(code="SUP-P", name="Sup", category=SupplierCategory.STEEL, manufacturer_id=mfg.id)
    prod = Product(code="P-P", name="Steel", product_type=ProductType.RAW, unit_id=u.id)
    db_session.add_all([sup, prod])
    db_session.commit()

    po = PurchaseOrderService(db_session).create_po(
        PurchaseOrderCreate(
            supplier_id=sup.id,
            order_date=date.today(),
            items=[PurchaseOrderItemCreate(product_id=prod.id, quantity=10, rate=100.0)],
        )
    )
    db_session.add_all([
        MlPoRisk(
            po_id=po.id,
            run_id="demo-proc-001",
            expected_lead_days=9.5,
            p50_lead_days=8.0,
            p90_lead_days=14.0,
            p_late=0.32,
            expected_defect_rate=0.04,
            expected_defect_units=0.4,
            p_breach=0.18,
            is_simulated=True,
        ),
        MlSupplierRisk(
            supplier_id=sup.id,
            run_id="demo-proc-001",
            risk_percentile=68.0,
            band=RiskBand.AMBER,
            contributions={"defect_rate": 24.0},
            trend=[],
            is_simulated=True,
        ),
        MlSpendForecast(
            run_id="demo-proc-001",
            month="2027-01",
            category="ALL",
            forecast_spend=50000.0,
            ci_low=42000.0,
            ci_high=58000.0,
            currency="INR",
            is_simulated=True,
        ),
        MlPriceAnomaly(
            po_id=po.id,
            po_item_id=po.items[0].id,
            run_id="demo-proc-001",
            anomaly_score=0.91,
            reason="overpay",
            unit_price=100.0,
            reference_price=72.0,
            quantity=10.0,
            disposition=AnomalyDisposition.PENDING,
            is_simulated=True,
        ),
    ])
    db_session.commit()

    svc = InsightService(db_session)
    assert svc.get_po_risk(po.id).p_late == pytest.approx(0.32)
    assert svc.get_supplier_risks()[0].band == RiskBand.AMBER
    assert svc.get_spend_forecast()[0].forecast_spend == pytest.approx(50000.0)

    anoms = svc.list_price_anomalies()
    assert len(anoms) == 1
    updated = svc.dispose_price_anomaly(
        anoms[0].id,
        PriceAnomalyDispositionRequest(disposition=AnomalyDisposition.CONFIRMED, note="Verified invoice quote gap"),
        actor=_actor(),
    )
    assert updated.disposition == AnomalyDisposition.CONFIRMED
    jsonl = svc.export_price_anomalies_jsonl()
    assert '"disposition": "CONFIRMED"' in jsonl
