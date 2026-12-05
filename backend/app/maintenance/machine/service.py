import csv
import json
from pathlib import Path
from typing import List, Optional

from sqlalchemy.orm import Session

from app.analytics.model_registry.service import ModelRegistryService
from app.analytics.provider import HealthSnapshotData
from app.config import settings
from app.maintenance.alert.repository import MaintenanceAlertRepository
from app.maintenance.alert.service import AlertService
from app.maintenance.health.repository import HealthSnapshotRepository
from app.maintenance.health.schemas import HealthSnapshotRead
from app.maintenance.health.service import HealthService
from app.maintenance.machine.models import Machine, MachineSparePart
from app.maintenance.machine.repository import MachineRepository, MachineSparePartRepository
from app.maintenance.machine.schemas import (
    MachineCreate,
    MachineRead,
    MachineSparePartItem,
    MachineSparePartRead,
    MachineUpdate,
)
from app.master_data.product.repository import ProductRepository
from app.shared.base_service import BaseService
from app.shared.enums import PredictionSource
from app.shared.exceptions import ConflictError, ValidationError
from app.shared.security.policy import Principal
from app.shared.transaction_logger import TransactionAction, log_transaction
from app.wms.inventory.service import InventoryService


def _read_trajectory_row(
    trajectory_ref: str,
    target_cycle: int,
    artifacts_dir: Optional[Path] = None,
) -> HealthSnapshotData:
    root = Path(artifacts_dir or settings.ml_artifacts_dir).resolve()
    raw = (trajectory_ref or "").strip().replace("\\", "/")
    if not raw or raw.startswith("/") or ".." in Path(raw).parts:
        raise ValidationError(f"Invalid trajectory path: {trajectory_ref!r}")
    path = (root / raw).resolve()
    if not path.is_relative_to(root):
        raise ValidationError(f"Trajectory path escapes artifacts dir: {trajectory_ref!r}")
    if not path.is_file():
        raise ValidationError(f"Trajectory file not found: {raw}")

    chosen = None
    last = None
    with open(path, "r", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            last = row
            c = int(row["cycle"])
            if c >= target_cycle:
                chosen = row
                break
    row_to_use = chosen or last
    if row_to_use is None:
        raise ValidationError(f"Trajectory file {raw} is empty")
    return HealthSnapshotData(
        cycle=int(row_to_use["cycle"]),
        rul_pred=float(row_to_use["rul_pred"]),
        rul_spread=float(row_to_use["rul_spread"]),
        p_fail_30=float(row_to_use["p_fail_30"]),
        top_sensors=json.loads(row_to_use["top_sensors"]) if row_to_use.get("top_sensors") else [],
        rul_true=float(row_to_use["rul_true"]) if row_to_use.get("rul_true") not in (None, "") else None,
        is_simulated=True,
    )


class MachineService(BaseService[Machine]):
    """Manages plant machines, spare-part BOMs, and C-MAPSS demo replay advancement."""

    def __init__(self, db: Session):
        self.db = db
        self.repository = MachineRepository(db)
        self.spare_part_repo = MachineSparePartRepository(db)
        self.health_repo = HealthSnapshotRepository(db)
        self.alert_repo = MaintenanceAlertRepository(db)
        self.product_repo = ProductRepository(db)
        self.inventory_service = InventoryService(db)
        self.registry_service = ModelRegistryService(db)
        super().__init__(self.repository, entity_name="Machine")

    def _to_read(self, m: Machine) -> MachineRead:
        snap = self.health_repo.get_latest_for_machine(m.id)
        alert = self.alert_repo.get_active_for_machine(m.id)
        return MachineRead(
            id=m.id,
            code=m.code,
            name=m.name,
            plant=m.plant,
            cycle_unit=m.cycle_unit,
            provider=m.provider,
            engine_unit=m.engine_unit,
            trajectory_ref=m.trajectory_ref,
            post_service_trajectory_ref=m.post_service_trajectory_ref,
            sensor_labels=m.sensor_labels or {},
            replay_cursor=m.replay_cursor,
            status=m.status,
            created_at=m.created_at,
            updated_at=m.updated_at,
            latest_rul_pred=snap.rul_pred if snap else None,
            latest_rul_spread=snap.rul_spread if snap else None,
            latest_p_fail_30=snap.p_fail_30 if snap else None,
            latest_tier=snap.tier if snap else None,
            latest_confidence=snap.confidence if snap else None,
            latest_is_simulated=snap.is_simulated if snap else None,
            open_alert_id=alert.id if alert else None,
            open_alert_status=alert.status.value if alert else None,
        )

    def list_machines(self) -> List[MachineRead]:
        return [self._to_read(m) for m in self.repository.list_all()]

    def get_machine(self, machine_id: int) -> MachineRead:
        return self._to_read(self.get(machine_id))

    def create_machine(self, data: MachineCreate) -> MachineRead:
        if self.repository.get_by_code(data.code) is not None:
            raise ConflictError(f"Machine with code={data.code} already exists")
        m = Machine(**data.model_dump())
        created = self.repository.create(m)
        return self._to_read(created)

    def update_machine(self, machine_id: int, data: MachineUpdate) -> MachineRead:
        m = self.get(machine_id)
        for field, val in data.model_dump(exclude_unset=True).items():
            setattr(m, field, val)
        updated = self.repository.update(m)
        return self._to_read(updated)

    def get_spare_parts(self, machine_id: int) -> List[MachineSparePartRead]:
        self.get(machine_id)
        parts = self.spare_part_repo.list_for_machine(machine_id)
        avail_map = self.inventory_service.repository.get_available_stock_map()
        out: List[MachineSparePartRead] = []
        for p in parts:
            out.append(
                MachineSparePartRead(
                    id=p.id,
                    machine_id=p.machine_id,
                    product_id=p.product_id,
                    qty_per_service=float(p.qty_per_service),
                    product_code=p.product.code if p.product else None,
                    product_name=p.product.name if p.product else None,
                    available_stock=avail_map.get(p.product_id, 0.0),
                )
            )
        return out

    def set_spare_parts(
        self, machine_id: int, items: List[MachineSparePartItem]
    ) -> List[MachineSparePartRead]:
        m = self.get(machine_id)
        seen: set[int] = set()
        for item in items:
            if item.product_id in seen:
                raise ValidationError(f"Duplicate spare part product_id={item.product_id}")
            seen.add(item.product_id)
            if not self.product_repo.exists(item.product_id):
                raise ValidationError(f"Product with id={item.product_id} does not exist")

        for existing in list(m.spare_parts):
            self.db.delete(existing)
        self.db.flush()

        for item in items:
            self.db.add(
                MachineSparePart(
                    machine_id=m.id,
                    product_id=item.product_id,
                    qty_per_service=item.qty_per_service,
                )
            )
        self.db.commit()
        return self.get_spare_parts(m.id)

    def advance_replay(
        self,
        machine_id: int,
        cycles: int,
        *,
        artifacts_dir: Optional[Path] = None,
        actor: Optional[Principal] = None,
    ) -> HealthSnapshotRead:
        m = self.get(machine_id)
        if m.provider != PredictionSource.REPLAY:
            raise ConflictError(
                f"Cannot advance replay for machine {m.code}: provider is {m.provider.value} (must be REPLAY)."
            )
        if cycles < 1 or cycles > settings.maint_replay_max_step:
            raise ValidationError(
                f"Replay step must be between 1 and {settings.maint_replay_max_step} cycles."
            )
        if not m.trajectory_ref:
            raise ValidationError(f"Machine {m.code} has no trajectory_ref configured.")

        target_cycle = m.replay_cursor + cycles
        data = _read_trajectory_row(m.trajectory_ref, target_cycle, artifacts_dir=artifacts_dir)

        active_run = self.registry_service.get_active_run("pm-rul")
        run_id = active_run.run_id if active_run else "demo-pm-001"

        m.replay_cursor = data.cycle
        self.db.add(m)
        self.db.flush()

        health_svc = HealthService(self.db)
        snap = health_svc.record_snapshot(
            m.id,
            cycle=data.cycle,
            rul_pred=data.rul_pred,
            rul_spread=data.rul_spread,
            p_fail_30=data.p_fail_30,
            top_sensors=data.top_sensors,
            rul_true=data.rul_true,
            run_id=run_id,
            is_simulated=data.is_simulated,
            source=PredictionSource.REPLAY,
        )
        AlertService(self.db).evaluate_snapshot(m, snap)

        log_transaction(
            TransactionAction.MACHINE_REPLAY_ADVANCE,
            "Machine",
            m.id,
            {
                "machine_code": m.code,
                "cycle": snap.cycle,
                "rul_pred": snap.rul_pred,
                "tier": snap.tier.value,
            },
        )
        return health_svc.to_read(snap, reveal_ground_truth=False, actor=actor)

    def reset_post_service_health(
        self, machine_id: int, *, artifacts_dir: Optional[Path] = None
    ) -> HealthSnapshotRead:
        m = self.get(machine_id)
        if m.post_service_trajectory_ref:
            m.trajectory_ref = m.post_service_trajectory_ref
        m.replay_cursor = 1
        self.db.add(m)
        self.db.flush()

        active_run = self.registry_service.get_active_run("pm-rul")
        run_id = active_run.run_id if active_run else "demo-pm-001"

        if m.trajectory_ref:
            try:
                data = _read_trajectory_row(m.trajectory_ref, 1, artifacts_dir=artifacts_dir)
                # Ensure recovered post-service reading is healthy if trajectory started high
                rul_pred = max(data.rul_pred, 115.0) if not m.post_service_trajectory_ref else data.rul_pred
                p_fail = min(data.p_fail_30, 0.03) if not m.post_service_trajectory_ref else data.p_fail_30
                spread = min(data.rul_spread, 5.0) if not m.post_service_trajectory_ref else data.rul_spread
                top_sensors = data.top_sensors or ["s_4_rmean", "s_11_rmean", "s_9_rmean"]
                rul_true = data.rul_true
            except ValidationError:
                rul_pred, spread, p_fail, top_sensors, rul_true = (
                    125.0,
                    4.0,
                    0.02,
                    ["s_4_rmean", "s_11_rmean", "s_9_rmean"],
                    180.0,
                )
        else:
            rul_pred, spread, p_fail, top_sensors, rul_true = (
                125.0,
                4.0,
                0.02,
                ["s_4_rmean", "s_11_rmean", "s_9_rmean"],
                180.0,
            )

        health_svc = HealthService(self.db)
        snap = health_svc.record_snapshot(
            m.id,
            cycle=1,
            rul_pred=rul_pred,
            rul_spread=spread,
            p_fail_30=p_fail,
            top_sensors=top_sensors,
            rul_true=rul_true,
            run_id=run_id,
            is_simulated=True,
            source=PredictionSource.REPLAY,
        )
        return health_svc.to_read(snap)
