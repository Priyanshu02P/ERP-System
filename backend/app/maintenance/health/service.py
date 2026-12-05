from typing import List, Optional

from sqlalchemy.orm import Session

from app.maintenance.health.models import MachineHealthSnapshot
from app.maintenance.health.repository import HealthSnapshotRepository
from app.maintenance.health.schemas import HealthSnapshotRead
from app.maintenance.machine.repository import MachineRepository
from app.shared.base_service import BaseService
from app.shared.enums import ConfidenceTier, HealthTier, PredictionSource
from app.shared.exceptions import NotFoundError
from app.shared.security.policy import Principal

TIER_SUGGESTED_ACTIONS: dict[HealthTier, str] = {
    HealthTier.CRITICAL: "Inspect and replace immediately",
    HealthTier.HIGH: "Schedule maintenance in the next window",
    HealthTier.MODERATE: "Plan for next downtime and order parts",
    HealthTier.LOW: "Routine monitoring",
}


class HealthService(BaseService[MachineHealthSnapshot]):
    """Computes risk tiers/confidence and manages machine health snapshots."""

    def __init__(self, db: Session):
        self.db = db
        self.repository = HealthSnapshotRepository(db)
        self.machine_repo = MachineRepository(db)
        super().__init__(self.repository, entity_name="MachineHealthSnapshot")

    @staticmethod
    def compute_tier(rul_pred: float, p_fail_30: float) -> HealthTier:
        if p_fail_30 >= 0.75 or rul_pred <= 15:
            return HealthTier.CRITICAL
        if p_fail_30 >= 0.40 or rul_pred <= 30:
            return HealthTier.HIGH
        if p_fail_30 >= 0.15 or rul_pred <= 60:
            return HealthTier.MODERATE
        return HealthTier.LOW

    @staticmethod
    def compute_confidence(rul_spread: float) -> ConfidenceTier:
        if rul_spread <= 10:
            return ConfidenceTier.HIGH
        if rul_spread <= 20:
            return ConfidenceTier.MEDIUM
        return ConfidenceTier.LOW

    @staticmethod
    def to_read(
        snap: MachineHealthSnapshot,
        *,
        reveal_ground_truth: bool = False,
        actor: Optional[Principal] = None,
    ) -> HealthSnapshotRead:
        can_reveal = bool(reveal_ground_truth and (actor is None or actor.has_perm("machine:write")))
        return HealthSnapshotRead(
            id=snap.id,
            machine_id=snap.machine_id,
            cycle=snap.cycle,
            rul_pred=snap.rul_pred,
            rul_spread=snap.rul_spread,
            p_fail_30=snap.p_fail_30,
            tier=snap.tier,
            confidence=snap.confidence,
            top_sensors=list(snap.top_sensors or []),
            rul_true=snap.rul_true if can_reveal else None,
            run_id=snap.run_id,
            is_simulated=snap.is_simulated,
            prediction_source=snap.prediction_source,
            suggested_action=TIER_SUGGESTED_ACTIONS.get(snap.tier, ""),
            created_at=snap.created_at,
        )

    def record_snapshot(
        self,
        machine_id: int,
        *,
        cycle: int,
        rul_pred: float,
        rul_spread: float,
        p_fail_30: float,
        top_sensors: List[str],
        rul_true: Optional[float] = None,
        run_id: str = "demo-pm-001",
        is_simulated: bool = True,
        source: PredictionSource = PredictionSource.REPLAY,
    ) -> MachineHealthSnapshot:
        snap = MachineHealthSnapshot(
            machine_id=machine_id,
            cycle=cycle,
            rul_pred=rul_pred,
            rul_spread=rul_spread,
            p_fail_30=p_fail_30,
            tier=self.compute_tier(rul_pred, p_fail_30),
            confidence=self.compute_confidence(rul_spread),
            top_sensors=top_sensors,
            rul_true=rul_true,
            run_id=run_id,
            is_simulated=is_simulated,
            prediction_source=source,
        )
        return self.repository.create(snap)

    def get_latest(
        self,
        machine_id: int,
        *,
        reveal_ground_truth: bool = False,
        actor: Optional[Principal] = None,
    ) -> HealthSnapshotRead:
        if self.machine_repo.get(machine_id) is None:
            raise NotFoundError(f"Machine with id={machine_id} not found")
        snap = self.repository.get_latest_for_machine(machine_id)
        if snap is None:
            raise NotFoundError(f"No health snapshot recorded for Machine id={machine_id}")
        return self.to_read(snap, reveal_ground_truth=reveal_ground_truth, actor=actor)

    def get_history(
        self,
        machine_id: int,
        *,
        from_cycle: Optional[int] = None,
        reveal_ground_truth: bool = False,
        actor: Optional[Principal] = None,
    ) -> List[HealthSnapshotRead]:
        if self.machine_repo.get(machine_id) is None:
            raise NotFoundError(f"Machine with id={machine_id} not found")
        snaps = self.repository.list_for_machine(machine_id, from_cycle=from_cycle)
        return [self.to_read(s, reveal_ground_truth=reveal_ground_truth, actor=actor) for s in snaps]
