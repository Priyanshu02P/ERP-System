from typing import Any, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db.connection import get_iam_db
from app.shared.exceptions import PermissionDeniedError
from app.shared.security.dependencies import get_principal, require
from app.shared.security.policy import Principal
from app.shared.transaction_logger import read_audit_logs

router = APIRouter(prefix="/logs", tags=["Transaction Logs"])


@router.get(
    "",
    response_model=list[dict[str, Any]],
    dependencies=[Depends(require("audit:read", "audit:read_own", any_of=True))],
)
def list_transaction_logs(
    action: Optional[str] = Query(None, description="Filter by exact action, e.g. RECEIVE, ISSUE, STATUS_CHANGE"),
    entity_id: Optional[int] = Query(None, description="Filter by inventory/entity id"),
    search: Optional[str] = Query(None, description="Free-text search across the log entry"),
    category: Optional[str] = Query(None, description="BUSINESS or SECURITY (SECURITY requires user:manage)"),
    include_sandbox: bool = Query(False, description="Include visitor sandbox entries (requires sandbox:manage)"),
    limit: int = Query(200, ge=1, le=2000),
    me: Principal = Depends(get_principal),
    iam_db: Session = Depends(get_iam_db),
):
    """
    Returns audit log entries (most recent first) from `iam.audit_log`.
    - Visitors see only their own sandbox's BUSINESS entries.
    - `SECURITY` category entries require `user:manage`.
    - Sandbox entries are hidden from default Admin/Manager views unless `include_sandbox=true`.
    """
    if category == "SECURITY" and not me.has_perm("user:manage"):
        raise PermissionDeniedError("Reading SECURITY audit logs requires user:manage.", code="forbidden")

    if me.is_visitor or (me.has_perm("audit:read_own") and not me.has_perm("audit:read")):
        sandbox_id = me.sandbox.id if me.sandbox else -1
        return read_audit_logs(
            iam_db,
            action=action,
            entity_id=entity_id,
            search=search,
            only_sandbox_id=sandbox_id,
            limit=limit,
        )

    return read_audit_logs(
        iam_db,
        action=action,
        entity_id=entity_id,
        search=search,
        category=category,
        include_security=me.has_perm("user:manage"),
        include_sandbox=bool(include_sandbox and me.has_perm("sandbox:manage")),
        limit=limit,
    )
