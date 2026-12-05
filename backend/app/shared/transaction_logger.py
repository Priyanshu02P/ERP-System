"""
Business & security audit logging.

Writes audit entries to `iam.audit_log` (source of truth) via the privileged
IAM engine, and also appends structured JSON lines to `backend/transaction.log`
as a secondary local sink.

Never raises on business operations: a logging failure does not crash the
request it is recording.
"""

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from sqlalchemy import desc, or_
from sqlalchemy.orm import Session

from app.shared.security.policy import Principal, get_current_principal


class TransactionAction:
    """Enumerates the business and security actions recorded in the audit log."""

    RECEIVE = "RECEIVE"
    ISSUE = "ISSUE"
    MOVE = "MOVE"
    RESERVE = "RESERVE"
    RELEASE = "RELEASE"
    STATUS_CHANGE = "STATUS_CHANGE"
    ADJUST = "ADJUST"
    DELETE = "DELETE"
    SEED = "SEED"

    # Procurement - Purchase Requisition
    PR_CREATE = "PR_CREATE"
    PR_ITEM_ADD = "PR_ITEM_ADD"
    PR_ITEM_REMOVE = "PR_ITEM_REMOVE"
    PR_SUBMIT = "PR_SUBMIT"
    PR_APPROVE = "PR_APPROVE"
    PR_REJECT = "PR_REJECT"
    PR_DELETE = "PR_DELETE"

    # Procurement - RFQ
    RFQ_CREATE = "RFQ_CREATE"
    RFQ_SEND = "RFQ_SEND"
    RFQ_CLOSE = "RFQ_CLOSE"

    # Procurement - Vendor Quotation
    QUOTATION_CREATE = "QUOTATION_CREATE"
    QUOTATION_INGEST = "QUOTATION_INGEST"
    QUOTATION_ITEM_UPDATE = "QUOTATION_ITEM_UPDATE"
    QUOTATION_REVIEW = "QUOTATION_REVIEW"
    QUOTATION_SELECT = "QUOTATION_SELECT"
    QUOTATION_REJECT = "QUOTATION_REJECT"

    # Procurement - Purchase Order
    PO_CREATE = "PO_CREATE"
    PO_UPDATE = "PO_UPDATE"
    PO_SEND = "PO_SEND"
    PO_CONFIRM = "PO_CONFIRM"
    PO_CANCEL = "PO_CANCEL"

    # Procurement - Goods Receipt Note
    GRN_CREATE = "GRN_CREATE"
    GRN_CLOSE = "GRN_CLOSE"

    # Procurement - Quality Inspection
    QC_INSPECT = "QC_INSPECT"
    QC_DEVIATION_APPROVE = "QC_DEVIATION_APPROVE"

    # Procurement - Vendor Invoice / 3-way match
    INVOICE_CREATE = "INVOICE_CREATE"
    INVOICE_INGEST = "INVOICE_INGEST"
    INVOICE_ITEM_UPDATE = "INVOICE_ITEM_UPDATE"
    INVOICE_MATCH = "INVOICE_MATCH"
    INVOICE_APPROVE_PAYMENT = "INVOICE_APPROVE_PAYMENT"
    INVOICE_MARK_PAID = "INVOICE_MARK_PAID"

    # Security / IAM events
    LOGIN_SUCCESS = "LOGIN_SUCCESS"
    LOGIN_FAILURE = "LOGIN_FAILURE"
    LOGOUT = "LOGOUT"
    PASSWORD_CHANGE = "PASSWORD_CHANGE"
    PASSWORD_RESET = "PASSWORD_RESET"
    USER_CREATE = "USER_CREATE"
    USER_UPDATE = "USER_UPDATE"
    USER_DISABLE = "USER_DISABLE"
    USER_ENABLE = "USER_ENABLE"
    USER_UNLOCK = "USER_UNLOCK"
    SESSION_REVOKE = "SESSION_REVOKE"
    API_KEY_CREATE = "API_KEY_CREATE"
    API_KEY_REVOKE = "API_KEY_REVOKE"
    SANDBOX_CREATE = "SANDBOX_CREATE"
    SANDBOX_RESET = "SANDBOX_RESET"
    SANDBOX_DROP = "SANDBOX_DROP"
    PERMISSION_DENIED = "PERMISSION_DENIED"
    SOD_VIOLATION = "SOD_VIOLATION"
    SOD_WARNING = "SOD_WARNING"
    IDENTITY_OVERRIDE_IGNORED = "IDENTITY_OVERRIDE_IGNORED"

    # Model Integration Layer (Spec P3) - BUSINESS category
    ML_RUN_LOAD = "ML_RUN_LOAD"
    WELD_SCREENING_INGEST = "WELD_SCREENING_INGEST"
    WELD_REVIEW = "WELD_REVIEW"
    WELD_SCREENING_COMPLETE = "WELD_SCREENING_COMPLETE"
    QC_AI_CONFLICT_BLOCKED = "QC_AI_CONFLICT_BLOCKED"
    QC_AI_SKIPPED = "QC_AI_SKIPPED"
    MACHINE_REPLAY_ADVANCE = "MACHINE_REPLAY_ADVANCE"
    MAINT_ALERT_OPEN = "MAINT_ALERT_OPEN"
    MAINT_ALERT_ACK = "MAINT_ALERT_ACK"
    MAINT_ALERT_DISMISS_PROPOSE = "MAINT_ALERT_DISMISS_PROPOSE"
    MAINT_ALERT_DISMISS_APPROVE = "MAINT_ALERT_DISMISS_APPROVE"
    MWO_CREATE = "MWO_CREATE"
    MWO_START = "MWO_START"
    MWO_COMPLETE = "MWO_COMPLETE"
    INSIGHT_PR_CREATE = "INSIGHT_PR_CREATE"
    ANOMALY_DISPOSITION = "ANOMALY_DISPOSITION"


_LOG_PATH = Path(__file__).resolve().parents[2] / "transaction.log"
_lock = threading.Lock()
_audit_session_factory_override: Optional[Callable[[], Session]] = None


def set_audit_session_factory(factory: Optional[Callable[[], Session]]) -> None:
    global _audit_session_factory_override
    _audit_session_factory_override = factory


def _get_audit_session_factory() -> Callable[[], Session]:
    if _audit_session_factory_override is not None:
        return _audit_session_factory_override
    from app.db.connection import SessionLocal
    return SessionLocal


def _log_path() -> Path:
    return _LOG_PATH


def _write_audit_entry(
    *,
    category: str,
    action: str,
    entity: str,
    entity_id: Optional[int] = None,
    details: Optional[dict[str, Any]] = None,
    actor: Optional[Principal] = None,
    ip_address: Optional[str] = None,
) -> None:
    principal = actor if actor is not None else get_current_principal()
    actor_kind = principal.kind if principal else "system"
    actor_user_id = principal.user_id if principal else None
    actor_username = principal.audit_stamp if principal else "system"
    sandbox_id = principal.sandbox.id if (principal and principal.sandbox) else None
    resolved_ip = ip_address if ip_address is not None else (principal.ip_address if principal else None)
    now = datetime.now(timezone.utc)

    # 1. Write to iam.audit_log (source of truth) using privileged engine.
    try:
        from app.iam.models import AuditLog

        session_factory = _get_audit_session_factory()
        db = session_factory()
        try:
            row = AuditLog(
                timestamp=now,
                category=category,
                action=action,
                entity=entity,
                entity_id=entity_id,
                actor_kind=actor_kind,
                actor_user_id=actor_user_id,
                actor_username=actor_username,
                sandbox_id=sandbox_id,
                ip_address=resolved_ip,
                details=details or {},
            )
            db.add(row)
            db.commit()
        finally:
            db.close()
    except Exception:
        pass

    # 2. Secondary JSONL file sink for local inspection.
    entry = {
        "timestamp": now.isoformat(),
        "category": category,
        "action": action,
        "entity": entity,
        "entity_id": entity_id,
        "actor_kind": actor_kind,
        "actor_user_id": actor_user_id,
        "actor": actor_username,
        "sandbox_id": sandbox_id,
        "details": details or {},
    }
    try:
        with _lock:
            with open(_log_path(), "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, default=str) + "\n")
    except OSError:
        pass


def log_transaction(
    action: str,
    entity: str,
    entity_id: Optional[int] = None,
    details: Optional[dict[str, Any]] = None,
) -> None:
    """Record a BUSINESS audit entry stamped with the active principal."""
    _write_audit_entry(
        category="BUSINESS",
        action=action,
        entity=entity,
        entity_id=entity_id,
        details=details,
    )


def log_security_event(
    action: str,
    entity: str,
    entity_id: Optional[int] = None,
    details: Optional[dict[str, Any]] = None,
    actor: Optional[Principal] = None,
    ip_address: Optional[str] = None,
) -> None:
    """Record a SECURITY audit entry in iam.audit_log."""
    _write_audit_entry(
        category="SECURITY",
        action=action,
        entity=entity,
        entity_id=entity_id,
        details=details,
        actor=actor,
        ip_address=ip_address,
    )


def read_audit_logs(
    db: Session,
    *,
    action: Optional[str] = None,
    entity_id: Optional[int] = None,
    search: Optional[str] = None,
    category: Optional[str] = None,
    include_security: bool = False,
    include_sandbox: bool = False,
    only_sandbox_id: Optional[int] = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Read audit entries from iam.audit_log, most-recent-first, applying visibility rules."""
    from app.iam.models import AuditLog

    q = db.query(AuditLog)
    if only_sandbox_id is not None:
        q = q.filter(AuditLog.sandbox_id == only_sandbox_id, AuditLog.category == "BUSINESS")
    else:
        if not include_sandbox:
            q = q.filter(AuditLog.sandbox_id.is_(None))
        if not include_security:
            q = q.filter(AuditLog.category != "SECURITY")
        elif category:
            q = q.filter(AuditLog.category == category)

    if action:
        q = q.filter(AuditLog.action == action)
    if entity_id is not None:
        q = q.filter(AuditLog.entity_id == entity_id)

    rows = q.order_by(desc(AuditLog.timestamp), desc(AuditLog.id)).limit(limit * 3 if search else limit).all()
    results: list[dict[str, Any]] = []
    for r in rows:
        item = {
            "id": r.id,
            "timestamp": r.timestamp.isoformat() if r.timestamp else None,
            "category": r.category,
            "action": r.action,
            "entity": r.entity,
            "entity_id": r.entity_id,
            "actor_kind": r.actor_kind,
            "actor_user_id": r.actor_user_id,
            "actor": r.actor_username,
            "sandbox_id": r.sandbox_id,
            "ip_address": r.ip_address,
            "details": r.details or {},
        }
        if search:
            haystack = json.dumps(item, default=str).lower()
            if search.lower() not in haystack:
                continue
        results.append(item)
        if len(results) >= limit:
            break
    return results


def read_transactions(
    action: Optional[str] = None,
    entity_id: Optional[int] = None,
    search: Optional[str] = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Legacy reader helper backed by iam.audit_log."""
    session_factory = _get_audit_session_factory()
    db = session_factory()
    try:
        return read_audit_logs(
            db,
            action=action,
            entity_id=entity_id,
            search=search,
            include_security=False,
            include_sandbox=False,
            limit=limit,
        )
    finally:
        db.close()
