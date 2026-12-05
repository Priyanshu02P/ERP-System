from datetime import date
from typing import List, Optional

from sqlalchemy.orm import Session

from app.config import settings
from app.maintenance.alert.models import MaintenanceAlert
from app.maintenance.alert.repository import MaintenanceAlertRepository, _TERMINAL_STATUSES
from app.maintenance.alert.schemas import MaintenanceAlertRead
from app.maintenance.health.models import MachineHealthSnapshot
from app.maintenance.machine.models import Machine
from app.shared.base_service import BaseService
from app.shared.enums import ConfidenceTier, HealthTier, MaintAlertStatus
from app.shared.exceptions import ConflictError, ValidationError
from app.shared.mixins import utcnow
from app.shared.security.identity import enforce_sod, resolve_actor_identity
from app.shared.security.policy import Principal
from app.shared.transaction_logger import TransactionAction, log_transaction

_TIER_RANK: dict[HealthTier, int] = {
    HealthTier.LOW: 0,
    HealthTier.MODERATE: 1,
    HealthTier.HIGH: 2,
    HealthTier.CRITICAL: 3,
}


class AlertService(BaseService[MaintenanceAlert]):
    """Evaluates health snapshots into deduplicated maintenance alerts and manages ack/dismissal."""

    def __init__(self, db: Session):
        self.db = db
        self.repository = MaintenanceAlertRepository(db)
        super().__init__(self.repository, entity_name="MaintenanceAlert")

    def _generate_ma_number(self) -> str:
        year = date.today().year
        count = self.repository.count_for_year(year)
        return f"MA-{year}-{count + 1:05d}"

    @staticmethod
    def to_read(alert: MaintenanceAlert) -> MaintenanceAlertRead:
        snap = alert.snapshot
        mach = alert.machine
        return MaintenanceAlertRead(
            id=alert.id,
            ma_number=alert.ma_number,
            machine_id=alert.machine_id,
            snapshot_id=alert.snapshot_id,
            tier=alert.tier,
            confidence=alert.confidence,
            needs_verification=alert.needs_verification,
            status=alert.status,
            ack_by=alert.ack_by,
            ack_by_user_id=alert.ack_by_user_id,
            ack_at=alert.ack_at,
            dismiss_reason=alert.dismiss_reason,
            dismiss_proposed_by=alert.dismiss_proposed_by,
            dismiss_proposed_by_user_id=alert.dismiss_proposed_by_user_id,
            dismiss_proposed_at=alert.dismiss_proposed_at,
            dismiss_approved_by=alert.dismiss_approved_by,
            dismiss_approved_by_user_id=alert.dismiss_approved_by_user_id,
            dismiss_approved_at=alert.dismiss_approved_at,
            resolved_at=alert.resolved_at,
            created_at=alert.created_at,
            updated_at=alert.updated_at,
            machine_code=mach.code if mach else None,
            machine_name=mach.name if mach else None,
            rul_pred=snap.rul_pred if snap else None,
            rul_spread=snap.rul_spread if snap else None,
            p_fail_30=snap.p_fail_30 if snap else None,
            top_sensors=list(snap.top_sensors or []) if snap else [],
            is_simulated=snap.is_simulated if snap else None,
        )

    def evaluate_snapshot(
        self, machine: Machine, snapshot: MachineHealthSnapshot
    ) -> Optional[MaintenanceAlert]:
        min_tier = HealthTier((settings.maint_alert_min_tier or "HIGH").upper())
        if _TIER_RANK[snapshot.tier] < _TIER_RANK[min_tier]:
            return None

        low_conf = snapshot.confidence == ConfidenceTier.LOW
        # Low confidence never auto-escalates to CRITICAL (§7.6, §7.10 AC 3)
        effective_tier = (
            HealthTier.HIGH
            if (low_conf and snapshot.tier == HealthTier.CRITICAL)
            else snapshot.tier
        )

        existing = self.repository.get_active_for_machine(machine.id)
        if existing is not None:
            existing.snapshot_id = snapshot.id
            existing.confidence = snapshot.confidence
            if low_conf:
                existing.needs_verification = True
            elif _TIER_RANK[effective_tier] > _TIER_RANK[existing.tier]:
                existing.tier = effective_tier
                log_transaction(
                    TransactionAction.MAINT_ALERT_OPEN,
                    "MaintenanceAlert",
                    existing.id,
                    {
                        "ma_number": existing.ma_number,
                        "machine_code": machine.code,
                        "escalated_to": effective_tier.value,
                    },
                )
            self.db.add(existing)
            self.db.commit()
            self.db.refresh(existing)
            return existing

        alert = MaintenanceAlert(
            ma_number=self._generate_ma_number(),
            machine_id=machine.id,
            snapshot_id=snapshot.id,
            tier=effective_tier,
            confidence=snapshot.confidence,
            needs_verification=low_conf,
            status=MaintAlertStatus.OPEN,
        )
        created = self.repository.create(alert)
        log_transaction(
            TransactionAction.MAINT_ALERT_OPEN,
            "MaintenanceAlert",
            created.id,
            {
                "ma_number": created.ma_number,
                "machine_code": machine.code,
                "tier": created.tier.value,
                "needs_verification": created.needs_verification,
            },
        )
        return created

    def list_alerts(
        self,
        *,
        status: Optional[MaintAlertStatus] = None,
        tier: Optional[HealthTier] = None,
        machine_id: Optional[int] = None,
        skip: int = 0,
        limit: int = 100,
    ) -> List[MaintenanceAlertRead]:
        rows = self.repository.list_filtered(
            status=status, tier=tier, machine_id=machine_id, skip=skip, limit=limit
        )
        return [self.to_read(r) for r in rows]

    def get_alert(self, alert_id: int) -> MaintenanceAlertRead:
        return self.to_read(self.get(alert_id))

    def acknowledge(self, alert_id: int, actor: Optional[Principal] = None) -> MaintenanceAlertRead:
        alert = self.get(alert_id)
        if alert.status != MaintAlertStatus.OPEN:
            raise ConflictError(
                f"Cannot acknowledge alert in status {alert.status.value}; it must be OPEN."
            )
        actor_name, actor_user_id = resolve_actor_identity(
            None if actor is not None else "engineer",
            field_name="ack_by",
            entity="MaintenanceAlert",
            entity_id=alert.id,
            actor=actor,
        )
        alert.status = MaintAlertStatus.ACKNOWLEDGED
        alert.ack_by = actor_name
        alert.ack_by_user_id = actor_user_id
        alert.ack_at = utcnow()
        updated = self.repository.update(alert)
        log_transaction(
            TransactionAction.MAINT_ALERT_ACK,
            "MaintenanceAlert",
            alert.id,
            {"ma_number": alert.ma_number, "ack_by": actor_name},
        )
        return self.to_read(updated)

    def dismiss(
        self, alert_id: int, reason: str, actor: Optional[Principal] = None
    ) -> MaintenanceAlertRead:
        alert = self.get(alert_id)
        if alert.status in _TERMINAL_STATUSES:
            raise ConflictError(f"Alert is already {alert.status.value}.")
        cleaned = (reason or "").strip()
        if not cleaned:
            raise ValidationError("A dismissal reason is required.")
        if alert.needs_verification and len(cleaned) < 5:
            raise ValidationError(
                "Low-confidence verification alerts require a descriptive engineer comment to dismiss."
            )

        actor_name, actor_user_id = resolve_actor_identity(
            None if actor is not None else "engineer",
            field_name="dismiss_proposed_by",
            entity="MaintenanceAlert",
            entity_id=alert.id,
            actor=actor,
        )
        alert.dismiss_reason = cleaned
        alert.dismiss_proposed_by = actor_name
        alert.dismiss_proposed_by_user_id = actor_user_id
        alert.dismiss_proposed_at = utcnow()

        if alert.tier == HealthTier.CRITICAL:
            alert.status = MaintAlertStatus.DISMISSAL_PROPOSED
            updated = self.repository.update(alert)
            log_transaction(
                TransactionAction.MAINT_ALERT_DISMISS_PROPOSE,
                "MaintenanceAlert",
                alert.id,
                {"ma_number": alert.ma_number, "reason": cleaned},
            )
            return self.to_read(updated)

        alert.status = MaintAlertStatus.DISMISSED
        alert.dismiss_approved_by = actor_name
        alert.dismiss_approved_by_user_id = actor_user_id
        alert.dismiss_approved_at = utcnow()
        updated = self.repository.update(alert)
        log_transaction(
            TransactionAction.MAINT_ALERT_DISMISS_APPROVE,
            "MaintenanceAlert",
            alert.id,
            {"ma_number": alert.ma_number, "reason": cleaned},
        )
        return self.to_read(updated)

    def approve_dismissal(self, alert_id: int, actor: Optional[Principal] = None) -> MaintenanceAlertRead:
        alert = self.get(alert_id)
        if alert.status != MaintAlertStatus.DISMISSAL_PROPOSED:
            raise ConflictError(
                f"Cannot approve dismissal for alert in status {alert.status.value}; "
                "it must be DISMISSAL_PROPOSED."
            )
        enforce_sod(
            rule="SoD-7",
            conflicting_user_id=alert.dismiss_proposed_by_user_id,
            entity="MaintenanceAlert",
            entity_id=alert.id,
            message="Segregation of duties violation: you cannot approve dismissal of a CRITICAL alert you proposed.",
            actor=actor,
        )
        actor_name, actor_user_id = resolve_actor_identity(
            None if actor is not None else "supervisor",
            field_name="dismiss_approved_by",
            entity="MaintenanceAlert",
            entity_id=alert.id,
            actor=actor,
        )
        alert.status = MaintAlertStatus.DISMISSED
        alert.dismiss_approved_by = actor_name
        alert.dismiss_approved_by_user_id = actor_user_id
        alert.dismiss_approved_at = utcnow()
        updated = self.repository.update(alert)
        log_transaction(
            TransactionAction.MAINT_ALERT_DISMISS_APPROVE,
            "MaintenanceAlert",
            alert.id,
            {"ma_number": alert.ma_number, "approved_by": actor_name},
        )
        return self.to_read(updated)
