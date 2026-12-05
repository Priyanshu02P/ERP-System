from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
import enum
from typing import Literal, Optional


class Role(str, enum.Enum):
    ADMIN = "ADMIN"
    VISITOR = "VISITOR"
    PURCHASE_MANAGER = "PURCHASE_MANAGER"
    PURCHASE_OFFICER = "PURCHASE_OFFICER"
    WAREHOUSE = "WAREHOUSE"
    QC_INSPECTOR = "QC_INSPECTOR"
    QC_SUPERVISOR = "QC_SUPERVISOR"
    REQUESTER = "REQUESTER"
    MAINTENANCE_ENGINEER = "MAINTENANCE_ENGINEER"
    MAINTENANCE_SUPERVISOR = "MAINTENANCE_SUPERVISOR"


# Ordered list of all 71 permissions in the catalog (spec P1/P2 + P3 §5.1).
PERMISSIONS: tuple[str, ...] = (
    # Master data
    "masterdata:read",
    "masterdata:write",
    "masterdata:delete",
    # Suppliers
    "supplier:read",
    "supplier:write",
    "supplier:delete",
    # Warehouse structure
    "warehouse:read",
    "warehouse:write",
    "warehouse:delete",
    # Inventory
    "inventory:read",
    "inventory:receive",
    "inventory:edit",
    "inventory:issue",
    "inventory:move",
    "inventory:reserve",
    "inventory:adjust",
    "inventory:status",
    "inventory:delete",
    # Requisitions
    "pr:read",
    "pr:create",
    "pr:edit",
    "pr:submit",
    "pr:approve",
    "pr:reject",
    "pr:delete",
    # RFQ
    "rfq:read",
    "rfq:write",
    "rfq:send",
    "rfq:close",
    # Quotations
    "quotation:read",
    "quotation:write",
    "quotation:ingest",
    "quotation:review",
    "quotation:select",
    "quotation:reject",
    # Purchase orders
    "po:read",
    "po:write",
    "po:send",
    "po:confirm",
    "po:cancel",
    # Goods receipts
    "grn:read",
    "grn:create",
    "grn:close",
    # Quality
    "qc:read",
    "qc:create",
    "qc:approve_deviation",
    # Quality AI (Weld Screening)
    "qcai:read",
    "qcai:ingest",
    "qcai:review",
    # Invoices
    "invoice:read",
    "invoice:write",
    "invoice:ingest",
    "invoice:match",
    "invoice:approve_payment",
    "invoice:mark_paid",
    # Maintenance
    "machine:read",
    "machine:write",
    "maint:read",
    "maint:ack",
    "maint:wo_write",
    "maint:dismiss",
    # Analytics / Insights
    "insight:read",
    "insight:ingest",
    # Dashboard
    "dashboard:read",
    # Platform / IAM
    "audit:read",
    "audit:read_own",
    "platform:seed",
    "user:manage",
    "session:manage",
    "apikey:manage",
    "sandbox:manage",
)

ALL_PERMISSIONS: frozenset[str] = frozenset(PERMISSIONS)

VISITOR_EXCLUDED_PERMISSIONS: frozenset[str] = frozenset({
    "quotation:ingest",
    "invoice:ingest",
    "qcai:ingest",
    "insight:ingest",
    "audit:read",
    "platform:seed",
    "user:manage",
    "session:manage",
    "apikey:manage",
    "sandbox:manage",
})

# Permissions service API keys are never allowed to hold (spec section 7.5 + P3 §5.3).
API_KEY_FORBIDDEN_PERMISSIONS: frozenset[str] = frozenset({
    "pr:approve",
    "pr:reject",
    "pr:delete",
    "quotation:select",
    "quotation:reject",
    "po:send",
    "po:cancel",
    "grn:read",
    "grn:create",
    "grn:close",
    "qc:read",
    "qc:create",
    "qc:approve_deviation",
    "qcai:review",
    "invoice:approve_payment",
    "invoice:mark_paid",
    "maint:ack",
    "maint:wo_write",
    "maint:dismiss",
    "platform:seed",
    "user:manage",
    "session:manage",
    "apikey:manage",
    "masterdata:delete",
    "supplier:delete",
    "warehouse:delete",
    "inventory:delete",
})

# Matrix values: "full" or "own" (own applies to REQUESTER on pr:read/edit/submit/delete).
GrantLevel = Literal["full", "own"]

ROLE_GRANTS: dict[Role, dict[str, GrantLevel]] = {
    Role.ADMIN: {perm: "full" for perm in PERMISSIONS},
    Role.VISITOR: {perm: "full" for perm in PERMISSIONS if perm not in VISITOR_EXCLUDED_PERMISSIONS},
    Role.PURCHASE_MANAGER: {
        "masterdata:read": "full",
        "masterdata:write": "full",
        "supplier:read": "full",
        "supplier:write": "full",
        "warehouse:read": "full",
        "inventory:read": "full",
        "pr:read": "full",
        "pr:create": "full",
        "pr:edit": "full",
        "pr:submit": "full",
        "pr:approve": "full",
        "pr:reject": "full",
        "pr:delete": "full",
        "rfq:read": "full",
        "rfq:close": "full",
        "quotation:read": "full",
        "quotation:review": "full",
        "quotation:select": "full",
        "quotation:reject": "full",
        "po:read": "full",
        "po:send": "full",
        "po:confirm": "full",
        "po:cancel": "full",
        "grn:read": "full",
        "qc:read": "full",
        "qcai:read": "full",
        "invoice:read": "full",
        "invoice:match": "full",
        "invoice:approve_payment": "full",
        "invoice:mark_paid": "full",
        "insight:read": "full",
        "dashboard:read": "full",
        "audit:read": "full",
    },
    Role.PURCHASE_OFFICER: {
        "masterdata:read": "full",
        "supplier:read": "full",
        "supplier:write": "full",
        "warehouse:read": "full",
        "inventory:read": "full",
        "pr:read": "full",
        "pr:create": "full",
        "pr:edit": "full",
        "pr:submit": "full",
        "rfq:read": "full",
        "rfq:write": "full",
        "rfq:send": "full",
        "rfq:close": "full",
        "quotation:read": "full",
        "quotation:write": "full",
        "quotation:review": "full",
        "po:read": "full",
        "po:write": "full",
        "po:confirm": "full",
        "grn:read": "full",
        "grn:close": "full",
        "qc:read": "full",
        "qcai:read": "full",
        "invoice:read": "full",
        "invoice:write": "full",
        "invoice:match": "full",
        "insight:read": "full",
        "dashboard:read": "full",
    },
    Role.WAREHOUSE: {
        "masterdata:read": "full",
        "supplier:read": "full",
        "warehouse:read": "full",
        "warehouse:write": "full",
        "inventory:read": "full",
        "inventory:receive": "full",
        "inventory:edit": "full",
        "inventory:issue": "full",
        "inventory:move": "full",
        "inventory:reserve": "full",
        "inventory:adjust": "full",
        "inventory:status": "full",
        "po:read": "full",
        "grn:read": "full",
        "grn:create": "full",
        "qc:read": "full",
        "qcai:read": "full",
        "machine:read": "full",
        "maint:read": "full",
        "insight:read": "full",
        "dashboard:read": "full",
    },
    Role.QC_INSPECTOR: {
        "masterdata:read": "full",
        "supplier:read": "full",
        "warehouse:read": "full",
        "inventory:read": "full",
        "po:read": "full",
        "grn:read": "full",
        "qc:read": "full",
        "qc:create": "full",
        "qcai:read": "full",
        "qcai:review": "full",
        "dashboard:read": "full",
    },
    Role.QC_SUPERVISOR: {
        "masterdata:read": "full",
        "supplier:read": "full",
        "warehouse:read": "full",
        "inventory:read": "full",
        "inventory:status": "full",
        "po:read": "full",
        "grn:read": "full",
        "qc:read": "full",
        "qc:create": "full",
        "qc:approve_deviation": "full",
        "qcai:read": "full",
        "qcai:review": "full",
        "dashboard:read": "full",
    },
    Role.REQUESTER: {
        "masterdata:read": "full",
        "inventory:read": "full",
        "pr:read": "own",
        "pr:create": "full",
        "pr:edit": "own",
        "pr:submit": "own",
        "pr:delete": "own",
    },
    Role.MAINTENANCE_ENGINEER: {
        "masterdata:read": "full",
        "warehouse:read": "full",
        "inventory:read": "full",
        "pr:read": "own",
        "pr:create": "full",
        "machine:read": "full",
        "maint:read": "full",
        "maint:ack": "full",
        "maint:wo_write": "full",
        "dashboard:read": "full",
    },
    Role.MAINTENANCE_SUPERVISOR: {
        "masterdata:read": "full",
        "warehouse:read": "full",
        "inventory:read": "full",
        "pr:read": "own",
        "pr:create": "full",
        "machine:read": "full",
        "machine:write": "full",
        "maint:read": "full",
        "maint:ack": "full",
        "maint:wo_write": "full",
        "maint:dismiss": "full",
        "dashboard:read": "full",
    },
}


def resolve_role_permissions(roles: list[str] | set[str] | frozenset[str]) -> tuple[frozenset[str], frozenset[str]]:
    """
    Resolve effective permissions for a set of roles.
    Returns (all_granted_permissions, own_only_permissions).
    Rule: any unscoped ("full") grant wins over an "own" grant.
    """
    full_perms: set[str] = set()
    own_perms: set[str] = set()
    for role_name in roles:
        try:
            role = Role(role_name)
        except ValueError:
            continue
        for perm, level in ROLE_GRANTS.get(role, {}).items():
            if level == "full":
                full_perms.add(perm)
            elif level == "own":
                own_perms.add(perm)
    own_only = frozenset(own_perms - full_perms)
    all_granted = frozenset(full_perms | own_only)
    return all_granted, own_only


@dataclass(frozen=True)
class SandboxRef:
    id: int
    schema_name: str
    expires_at: datetime
    idle_expires_at: datetime
    source_snapshot_at: Optional[datetime]
    source: str


@dataclass(frozen=True)
class Principal:
    kind: Literal["user", "service", "system"]
    user_id: Optional[int]
    username: str  # "svc:<key-name>" for API keys, "system" for internal
    display_name: str
    roles: frozenset[str]
    permissions: frozenset[str]
    own_permissions: frozenset[str] = frozenset()
    session_id: Optional[int] = None
    sandbox: Optional[SandboxRef] = None
    must_change_password: bool = False
    ip_address: Optional[str] = None

    @property
    def is_visitor(self) -> bool:
        return self.kind == "user" and Role.VISITOR.value in self.roles

    @property
    def audit_stamp(self) -> str:
        """Identity string stamped onto legacy *_by String(100) columns."""
        if self.is_visitor:
            return f"visitor:{self.username}"
        return self.username

    def has_perm(self, perm: str) -> bool:
        return perm in self.permissions

    def is_own_only(self, perm: str) -> bool:
        """True if the principal holds `perm` ONLY via `own` scope (no unscoped grant)."""
        return perm in self.own_permissions and perm in self.permissions


SYSTEM_PRINCIPAL = Principal(
    kind="system",
    user_id=None,
    username="system",
    display_name="System",
    roles=frozenset(),
    permissions=ALL_PERMISSIONS,
)

_principal_ctx: ContextVar[Optional[Principal]] = ContextVar("erp_current_principal", default=None)


def get_current_principal() -> Optional[Principal]:
    return _principal_ctx.get()


def set_current_principal(principal: Optional[Principal]):
    return _principal_ctx.set(principal)


def reset_current_principal(token) -> None:
    _principal_ctx.reset(token)
