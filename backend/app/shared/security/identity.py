from typing import Optional

from app.config import settings
from app.shared.exceptions import PermissionDeniedError, ValidationError
from app.shared.security.policy import Principal, get_current_principal
from app.shared.transaction_logger import TransactionAction, log_security_event


def resolve_actor_identity(
    supplied_value: Optional[str],
    *,
    field_name: str,
    entity: str,
    entity_id: Optional[int] = None,
    actor: Optional[Principal] = None,
) -> tuple[str, Optional[int]]:
    """
    Derive (actor_stamp, actor_user_id) from the active Principal.
    - When a request supplies a non-empty `*_by` value that differs from the
      principal, ignore it and write an IDENTITY_OVERRIDE_IGNORED audit event.
    - When called in direct unit tests with no Principal in ContextVar, fall
      back to `supplied_value` so legacy service-level tests remain additive.
    """
    principal = actor if actor is not None else get_current_principal()
    if principal is None:
        if supplied_value and supplied_value.strip():
            return supplied_value.strip(), None
        raise ValidationError(f"{field_name} is required.")

    derived_name = principal.audit_stamp
    derived_user_id = principal.user_id

    if supplied_value is not None and supplied_value.strip():
        cleaned = supplied_value.strip()
        if cleaned not in {derived_name, principal.username}:
            log_security_event(
                TransactionAction.IDENTITY_OVERRIDE_IGNORED,
                entity,
                entity_id,
                {
                    "field": field_name,
                    "supplied": cleaned,
                    "derived": derived_name,
                },
                actor=principal,
            )

    return derived_name, derived_user_id


def enforce_sod(
    *,
    rule: str,
    conflicting_user_id: Optional[int],
    entity: str,
    entity_id: int,
    message: str,
    actor: Optional[Principal] = None,
) -> None:
    """
    Enforce Segregation of Duties (spec section 8.4).
    Skipped for Visitors, legacy rows where `conflicting_user_id` is NULL,
    unauthenticated unit tests, and when SOD_ENFORCEMENT=off.
    """
    principal = actor if actor is not None else get_current_principal()
    if (
        principal is None
        or principal.kind != "user"
        or principal.is_visitor
        or principal.user_id is None
        or conflicting_user_id is None
    ):
        return

    mode = (settings.sod_enforcement or "strict").strip().lower()
    if mode == "off":
        return

    if principal.user_id == conflicting_user_id:
        if mode == "warn":
            log_security_event(
                TransactionAction.SOD_WARNING,
                entity,
                entity_id,
                {"rule": rule, "user_id": principal.user_id, "message": message},
                actor=principal,
            )
            return

        log_security_event(
            TransactionAction.SOD_VIOLATION,
            entity,
            entity_id,
            {"rule": rule, "user_id": principal.user_id, "message": message},
            actor=principal,
        )
        raise PermissionDeniedError(message, code="sod_violation")
