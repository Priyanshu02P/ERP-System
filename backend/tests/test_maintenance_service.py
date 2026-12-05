import csv
import json
from datetime import date

import pytest

from app.config import settings
from app.maintenance.alert.service import AlertService
from app.maintenance.health.service import HealthService
from app.maintenance.machine.schemas import MachineCreate, MachineSparePartItem
from app.maintenance.machine.service import MachineService
from app.maintenance.work_order.schemas import WorkOrderCreate
from app.maintenance.work_order.service import WorkOrderService
from app.master_data.manufacturer.models import Manufacturer
from app.master_data.product.models import Product
from app.master_data.unit.models import Unit
from app.procurement.requisition.service import PurchaseRequisitionService
from app.shared.enums import (
    ConfidenceTier,
    HealthTier,
    InventoryStatus,
    MaintAlertStatus,
    PRStatus,
    ProductType,
    WorkOrderStatus,
)
from app.shared.exceptions import ConflictError, PermissionDeniedError
from app.shared.security.policy import Principal
from app.wms.inventory.models import Inventory
from app.wms.warehouse_structure.models.location import Location
from app.wms.warehouse_structure.models.warehouse import Warehouse


def _principal(uid: int, username: str, perms: set[str]) -> Principal:
    return Principal(
        kind="user",
        user_id=uid,
        username=username,
        display_name=username,
        roles=frozenset(),
        permissions=frozenset(perms),
    )


@pytest.mark.parametrize(
    "rul,p_fail,expected_tier",
    [
        (15.0, 0.10, HealthTier.CRITICAL),
        (50.0, 0.75, HealthTier.CRITICAL),
        (30.0, 0.10, HealthTier.HIGH),
        (50.0, 0.40, HealthTier.HIGH),
        (60.0, 0.05, HealthTier.MODERATE),
        (80.0, 0.15, HealthTier.MODERATE),
        (61.0, 0.14, HealthTier.LOW),
    ],
)
def test_tier_boundaries_inclusive(rul, p_fail, expected_tier):
    assert HealthService.compute_tier(rul, p_fail) == expected_tier


@pytest.mark.parametrize(
    "spread,expected_conf",
    [
        (10.0, ConfidenceTier.HIGH),
        (10.1, ConfidenceTier.MEDIUM),
        (20.0, ConfidenceTier.MEDIUM),
        (20.1, ConfidenceTier.LOW),
    ],
)
def test_confidence_boundaries(spread, expected_conf):
    assert HealthService.compute_confidence(spread) == expected_conf


def test_alert_dedupe_escalation_low_confidence_and_sod7(db_session, tmp_path):
    traj_dir = tmp_path / "maintenance" / "trajectories"
    traj_dir.mkdir(parents=True)
    with open(traj_dir / "M1.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["cycle", "rul_pred", "rul_spread", "p_fail_30", "top_sensors", "rul_true"])
        w.writeheader()
        w.writerow({"cycle": 10, "rul_pred": 25.0, "rul_spread": 8.0, "p_fail_30": 0.45, "top_sensors": json.dumps(["s_4_rmean"]), "rul_true": 26})
        w.writerow({"cycle": 20, "rul_pred": 10.0, "rul_spread": 6.0, "p_fail_30": 0.85, "top_sensors": json.dumps(["s_4_rmean"]), "rul_true": 16})
    with open(traj_dir / "M_LOWCONF.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["cycle", "rul_pred", "rul_spread", "p_fail_30", "top_sensors", "rul_true"])
        w.writeheader()
        w.writerow({"cycle": 10, "rul_pred": 10.0, "rul_spread": 25.0, "p_fail_30": 0.85, "top_sensors": json.dumps(["s_4_rmean"]), "rul_true": 12})

    old_dir = settings.ml_artifacts_dir
    settings.ml_artifacts_dir = str(tmp_path)
    try:
        m_svc = MachineService(db_session)
        a_svc = AlertService(db_session)

        m1 = m_svc.create_machine(MachineCreate(code="M1", name="Machine 1", trajectory_ref="maintenance/trajectories/M1.csv"))
        m_svc.advance_replay(m1.id, 10)
        alerts = a_svc.list_alerts(machine_id=m1.id)
        assert len(alerts) == 1
        assert alerts[0].tier == HealthTier.HIGH

        # Advancing again escalates the SAME alert in place (no duplicate)
        m_svc.advance_replay(m1.id, 10)
        alerts = a_svc.list_alerts(machine_id=m1.id)
        assert len(alerts) == 1
        assert alerts[0].tier == HealthTier.CRITICAL

        # CRITICAL dismissal requires SoD-7
        eng = _principal(30, "eng", {"maint:ack"})
        sup = _principal(31, "sup", {"maint:dismiss"})
        proposed = a_svc.dismiss(alerts[0].id, "Scheduled shutdown overlaps", actor=eng)
        assert proposed.status == MaintAlertStatus.DISMISSAL_PROPOSED

        with pytest.raises(PermissionDeniedError) as exc:
            a_svc.approve_dismissal(alerts[0].id, actor=eng)
        assert exc.value.code == "sod_violation"

        approved = a_svc.approve_dismissal(alerts[0].id, actor=sup)
        assert approved.status == MaintAlertStatus.DISMISSED

        # Low-confidence machine produces needs_verification alert, never auto-CRITICAL
        m_low = m_svc.create_machine(
            MachineCreate(code="M-LC", name="Low Conf Machine", trajectory_ref="maintenance/trajectories/M_LOWCONF.csv")
        )
        m_svc.advance_replay(m_low.id, 10)
        low_alerts = a_svc.list_alerts(machine_id=m_low.id)
        assert len(low_alerts) == 1
        assert low_alerts[0].needs_verification is True
        assert low_alerts[0].tier == HealthTier.HIGH
    finally:
        settings.ml_artifacts_dir = old_dir


def test_work_order_spare_parts_pr_net_of_stock_and_completion_reset(db_session, tmp_path):
    traj_dir = tmp_path / "maintenance" / "trajectories"
    traj_dir.mkdir(parents=True)
    with open(traj_dir / "post.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["cycle", "rul_pred", "rul_spread", "p_fail_30", "top_sensors", "rul_true"])
        w.writeheader()
        w.writerow({"cycle": 1, "rul_pred": 125.0, "rul_spread": 4.0, "p_fail_30": 0.02, "top_sensors": json.dumps(["s_4_rmean"]), "rul_true": 200})

    old_dir = settings.ml_artifacts_dir
    settings.ml_artifacts_dir = str(tmp_path)
    try:
        u = Unit(code="PCS", name="Pieces")
        mfg = Manufacturer(code="MFG-M", name="Mfg")
        wh = Warehouse(code="WH-M", name="WH")
        db_session.add_all([u, mfg, wh])
        db_session.flush()
        loc = Location(location_code="WH-M-A", warehouse_id=wh.id)
        part = Product(code="SP-1", name="Bearing", product_type=ProductType.RAW, unit_id=u.id)
        db_session.add_all([loc, part])
        db_session.flush()
        # 3 OK units available in stock (2 reserved -> 1 available)
        db_session.add(
            Inventory(
                product_id=part.id,
                manufacturer_id=mfg.id,
                location_id=loc.id,
                batch_number="B-1",
                manufacturing_date=date.today(),
                quantity=3.0,
                reserved_quantity=2.0,
                status=InventoryStatus.OK,
            )
        )
        db_session.commit()

        m_svc = MachineService(db_session)
        h_svc = HealthService(db_session)
        a_svc = AlertService(db_session)
        wo_svc = WorkOrderService(db_session)

        mach = m_svc.create_machine(
            MachineCreate(
                code="TRB-9",
                name="Turbine 9",
                post_service_trajectory_ref="maintenance/trajectories/post.csv",
            )
        )
        m_svc.set_spare_parts(mach.id, [MachineSparePartItem(product_id=part.id, qty_per_service=5.0)])
        snap = h_svc.record_snapshot(mach.id, cycle=170, rul_pred=18.0, rul_spread=6.0, p_fail_30=0.65, top_sensors=["s_4_rmean"])
        alert = a_svc.evaluate_snapshot(m_svc.get(mach.id), snap)

        eng = _principal(40, "maint_eng", {"maint:wo_write", "pr:create"})
        mgr = _principal(41, "purch_mgr", {"pr:approve"})
        wo = wo_svc.create_work_order(WorkOrderCreate(machine_id=mach.id, alert_id=alert.id), actor=eng)

        # Spare-part PR should be DRAFT with net qty = 5 - 1 = 4
        pr = wo_svc.create_spare_parts_requisition(wo.id, actor=eng)
        assert pr.status == PRStatus.DRAFT
        assert pr.items[0].quantity == pytest.approx(4.0)

        # SoD-9: engineer who raised PR cannot approve it
        pr_svc = PurchaseRequisitionService(db_session)
        pr_svc.submit(pr.id, actor=eng)
        with pytest.raises(PermissionDeniedError):
            pr_svc.approve(pr.id, actor=eng)
        approved = pr_svc.approve(pr.id, actor=mgr)
        assert approved.status == PRStatus.APPROVED

        # Start and complete WO -> alert RESOLVED & machine health resets to LOW at cycle 1
        wo_svc.start_work_order(wo.id, actor=eng)
        done = wo_svc.complete_work_order(wo.id, actor=eng)
        assert done.status == WorkOrderStatus.COMPLETED
        assert a_svc.get(alert.id).status == MaintAlertStatus.RESOLVED
        latest = h_svc.get_latest(mach.id)
        assert latest.cycle == 1
        assert latest.tier == HealthTier.LOW
    finally:
        settings.ml_artifacts_dir = old_dir
