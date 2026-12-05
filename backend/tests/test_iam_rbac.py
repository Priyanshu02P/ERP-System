from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.db.connection import get_db, get_iam_db
from app.iam.bootstrap import bootstrap_admin_if_empty
from app.iam.models import AuditLog, Sandbox
from app.iam.sandbox_service import SandboxService, _clone_business_metadata
from app.iam.service import ApiKeyService, UserAdminService, login_ip_limiter, visitor_rate_limiter
from app.main import app
from app.master_data.manufacturer.models import Manufacturer
from app.master_data.product.models import Product
from app.master_data.unit.models import Unit
from app.procurement.supplier.models import Supplier
from app.shared.enums import ProductType, SupplierCategory
from app.shared.security.dependencies import verify_route_security
from app.shared.security.policy import (
    ALL_PERMISSIONS,
    PERMISSIONS,
    ROLE_GRANTS,
    Role,
    VISITOR_EXCLUDED_PERMISSIONS,
    resolve_role_permissions,
)
from app.wms.warehouse_structure.models.location import Location
from app.wms.warehouse_structure.models.warehouse import Warehouse
from scripts.generate_rbac_docs import main as check_rbac_docs


@pytest.fixture()
def api_client(db_session):
    login_ip_limiter.reset()
    visitor_rate_limiter.reset()

    def override_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_iam_db] = override_db
    yield db_session
    app.dependency_overrides.clear()


def _create_user(db, username, roles, password="strong-password-1234", **kwargs):
    return UserAdminService(db).create_user(
        username=username,
        display_name=username.title(),
        password=password,
        roles=roles,
        **kwargs,
    )


def _login_client(username, password="strong-password-1234") -> TestClient:
    c = TestClient(app)
    res = c.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    c.headers.update({"X-CSRF-Token": res.json()["csrf_token"]})
    return c


def _seed_master_refs(db):
    u = Unit(code="KG", name="Kilogram")
    m = Manufacturer(code="MFG1", name="Acme Steel")
    wh = Warehouse(code="WH1", name="Main Warehouse")
    db.add_all([u, m, wh])
    db.commit()
    db.refresh(u)
    db.refresh(m)
    db.refresh(wh)

    loc = Location(location_code="WH1-A", warehouse_id=wh.id)
    sup = Supplier(code="SUP1", name="Acme Distributor", category=SupplierCategory.STEEL, manufacturer_id=m.id)
    prod = Product(code="P-001", name="Steel Bar", product_type=ProductType.RAW, unit_id=u.id)
    db.add_all([loc, sup, prod])
    db.commit()
    db.refresh(loc)
    db.refresh(sup)
    db.refresh(prod)
    return {"unit": u, "mfg": m, "wh": wh, "loc": loc, "sup": sup, "prod": prod}


# ------------------------------------------------------------------ #
# Policy & route security tests
# ------------------------------------------------------------------ #


def test_route_security_guard_and_doc_matrix_sync():
    verify_route_security(app)
    assert len(Role) == 10
    assert len(PERMISSIONS) == 71
    assert len(ALL_PERMISSIONS) == 71
    assert len(VISITOR_EXCLUDED_PERMISSIONS) == 10
    assert {"qcai:ingest", "insight:ingest"}.issubset(VISITOR_EXCLUDED_PERMISSIONS)
    assert set(ROLE_GRANTS[Role.VISITOR].keys()) == ALL_PERMISSIONS - VISITOR_EXCLUDED_PERMISSIONS
    assert check_rbac_docs(["--check"]) == 0


def test_unauthenticated_requests_rejected(api_client):
    c = TestClient(app)
    assert c.get("/health").status_code == 200
    for path in ["/api/v1/units", "/api/v1/purchase-requisitions", "/api/v1/logs", "/api/v1/admin/users", "/api/v1/auth/me"]:
        r = c.get(path)
        assert r.status_code == 401
        assert r.json()["code"] == "unauthenticated"


# ------------------------------------------------------------------ #
# Authentication, password policy, lockout, throttle, CSRF, sessions
# ------------------------------------------------------------------ #


def test_login_lockout_unlock_and_ip_throttle(api_client):
    _create_user(api_client, "alice", ["ADMIN"])
    c = TestClient(app)

    # Unknown user returns generic 401
    r = c.post("/api/v1/auth/login", json={"username": "nobody", "password": "wrong-password-123"})
    assert r.status_code == 401
    assert r.json()["detail"] == "Invalid username or password"

    # 5 bad attempts trigger lockout
    for _ in range(5):
        r = c.post("/api/v1/auth/login", json={"username": "alice", "password": "wrong-password-123"})
        assert r.status_code == 401

    # Even with the right password, account is now locked
    r = c.post("/api/v1/auth/login", json={"username": "alice", "password": "strong-password-1234"})
    assert r.status_code == 401

    # Admin unlock restores access (reset IP limiter for this step)
    login_ip_limiter.reset()
    user = UserAdminService(api_client).users.get_by_username("alice")
    UserAdminService(api_client).unlock_user(user.id)
    r = c.post("/api/v1/auth/login", json={"username": "alice", "password": "strong-password-1234"})
    assert r.status_code == 200

    # IP throttle triggers 429 + Retry-After after 10 attempts/min
    login_ip_limiter.reset()
    for _ in range(10):
        c.post("/api/v1/auth/login", json={"username": "nobody", "password": "wrong-password-123"})
    r = c.post("/api/v1/auth/login", json={"username": "nobody", "password": "wrong-password-123"})
    assert r.status_code == 429
    assert "Retry-After" in r.headers


def test_csrf_forced_password_change_and_session_revocation(api_client):
    _create_user(api_client, "bob", ["WAREHOUSE"], must_change_password=True)
    c = TestClient(app)
    r = c.post("/api/v1/auth/login", json={"username": "bob", "password": "strong-password-1234"})
    assert r.status_code == 200
    csrf = r.json()["csrf_token"]

    # Must change password blocks business routes
    r = c.get("/api/v1/inventory")
    assert r.status_code == 403
    assert r.json()["code"] == "password_change_required"

    # CSRF is still enforced on unsafe requests
    r = c.post(
        "/api/v1/auth/change-password",
        json={"current_password": "strong-password-1234", "new_password": "new-better-password-5678"},
    )
    assert r.status_code == 403
    assert r.json()["code"] == "csrf_failed"

    # Cross-origin unsafe request rejected
    r = c.post(
        "/api/v1/auth/change-password",
        headers={"X-CSRF-Token": csrf, "Origin": "https://evil.example"},
        json={"current_password": "strong-password-1234", "new_password": "new-better-password-5678"},
    )
    assert r.status_code == 403
    assert r.json()["code"] == "csrf_failed"

    # Open a second session to verify change-password revokes other sessions
    c2 = _login_client("bob", "strong-password-1234")

    # Change password succeeds with CSRF
    r = c.post(
        "/api/v1/auth/change-password",
        headers={"X-CSRF-Token": csrf},
        json={"current_password": "strong-password-1234", "new_password": "new-better-password-5678"},
    )
    assert r.status_code == 204
    c.headers.update({"X-CSRF-Token": csrf})

    assert c.get("/api/v1/inventory").status_code == 200
    assert c2.get("/api/v1/inventory").status_code == 401


def test_last_admin_protection_and_bootstrap(api_client):
    # Bootstrap creates admin once when empty
    old_u, old_p = settings.bootstrap_admin_username, settings.bootstrap_admin_password
    settings.bootstrap_admin_username = "rootadmin"
    settings.bootstrap_admin_password = "bootstrap-password-1234"
    try:
        assert bootstrap_admin_if_empty(api_client) is True
        assert bootstrap_admin_if_empty(api_client) is False
    finally:
        settings.bootstrap_admin_username = old_u
        settings.bootstrap_admin_password = old_p

    # Complete forced password change on bootstrapped admin
    c = _login_client("rootadmin", "bootstrap-password-1234")
    r = c.post(
        "/api/v1/auth/change-password",
        json={"current_password": "bootstrap-password-1234", "new_password": "rootadmin-new-password-99"},
    )
    assert r.status_code == 204

    users = c.get("/api/v1/admin/users").json()
    admin_id = users[0]["id"]

    # Cannot disable or strip ADMIN from the last active admin
    assert c.post(f"/api/v1/admin/users/{admin_id}/disable").status_code == 409
    assert c.put(f"/api/v1/admin/users/{admin_id}", json={"roles": ["PURCHASE_MANAGER"]}).status_code == 409


# ------------------------------------------------------------------ #
# API keys (n8n service principals)
# ------------------------------------------------------------------ #


def test_api_keys_scoping_and_auth(api_client):
    _create_user(api_client, "adm", ["ADMIN"])
    admin_c = _login_client("adm")

    # Forbidden permissions rejected
    for bad_perm in ["pr:approve", "grn:create", "qc:create", "user:manage", "platform:seed"]:
        r = admin_c.post("/api/v1/admin/api-keys", json={"name": f"bad-{bad_perm}", "permissions": [bad_perm]})
        assert r.status_code == 422

    # Valid scoped key works via Bearer without CSRF
    r = admin_c.post(
        "/api/v1/admin/api-keys",
        json={"name": "reorder-digest", "permissions": ["dashboard:read", "pr:create"]},
    )
    assert r.status_code == 201
    raw_key = r.json()["raw_key"]
    key_id = r.json()["id"]
    assert raw_key.startswith("erp_")

    svc = TestClient(app)
    svc.headers.update({"Authorization": f"Bearer {raw_key}"})
    assert svc.get("/api/v1/procurement/kpis").status_code == 200
    assert svc.get("/api/v1/inventory").status_code == 403

    # Cannot send both Bearer and session cookie
    both_res = admin_c.get("/api/v1/procurement/kpis", headers={"Authorization": f"Bearer {raw_key}"})
    assert both_res.status_code == 401

    # Revoking key immediately blocks it
    assert admin_c.post(f"/api/v1/admin/api-keys/{key_id}/revoke").status_code == 200
    assert svc.get("/api/v1/procurement/kpis").status_code == 401


# ------------------------------------------------------------------ #
# Ownership scope (REQUESTER), identity derivation, and SoD 1..6
# ------------------------------------------------------------------ #


def test_requester_ownership_scope_returns_404_for_others(api_client):
    refs = _seed_master_refs(api_client)
    _create_user(api_client, "req1", ["REQUESTER"])
    _create_user(api_client, "req2", ["REQUESTER"])
    _create_user(api_client, "officer", ["PURCHASE_OFFICER"])

    c1 = _login_client("req1")
    c2 = _login_client("req2")
    co = _login_client("officer")

    pr_payload = {
        "department": "Production",
        "raised_by": "spoofed-someone-else",
        "required_by_date": str(date.today() + timedelta(days=5)),
        "items": [{"product_id": refs["prod"].id, "quantity": 10}],
    }
    r1 = c1.post("/api/v1/purchase-requisitions", json=pr_payload)
    assert r1.status_code == 201
    pr1 = r1.json()
    # Server-derived identity overrides spoofed raised_by
    assert pr1["raised_by"] == "req1"

    # Spoof check logged in iam.audit_log
    override_logs = (
        api_client.query(AuditLog)
        .filter(AuditLog.action == "IDENTITY_OVERRIDE_IGNORED")
        .all()
    )
    assert len(override_logs) == 1

    # req2 cannot see req1's PR in list or single-get (404, not 403)
    assert c2.get("/api/v1/purchase-requisitions").json() == []
    assert c2.get(f"/api/v1/purchase-requisitions/{pr1['id']}").status_code == 404
    assert c2.post(f"/api/v1/purchase-requisitions/{pr1['id']}/submit").status_code == 404
    assert c2.delete(f"/api/v1/purchase-requisitions/{pr1['id']}").status_code == 404

    # PURCHASE_OFFICER has unscoped pr:read
    assert len(co.get("/api/v1/purchase-requisitions").json()) == 1
    assert co.get(f"/api/v1/purchase-requisitions/{pr1['id']}").status_code == 200


def test_all_six_sod_rules_and_enforcement_modes(api_client):
    refs = _seed_master_refs(api_client)

    # Give a single user all business roles to test all 6 SoD boundaries
    _create_user(
        api_client,
        "alice_all",
        ["PURCHASE_MANAGER", "PURCHASE_OFFICER", "WAREHOUSE", "QC_INSPECTOR", "QC_SUPERVISOR"],
    )
    _create_user(
        api_client,
        "bob_all",
        ["PURCHASE_MANAGER", "PURCHASE_OFFICER", "WAREHOUSE", "QC_INSPECTOR", "QC_SUPERVISOR"],
    )
    ca = _login_client("alice_all")
    cb = _login_client("bob_all")

    # SoD-1: cannot approve/reject own PR
    pr = ca.post(
        "/api/v1/purchase-requisitions",
        json={
            "department": "Ops",
            "required_by_date": str(date.today() + timedelta(days=5)),
            "items": [{"product_id": refs["prod"].id, "quantity": 5}],
        },
    ).json()
    assert ca.post(f"/api/v1/purchase-requisitions/{pr['id']}/submit").status_code == 200
    r = ca.post(f"/api/v1/purchase-requisitions/{pr['id']}/approve", json={})
    assert r.status_code == 403
    assert r.json()["code"] == "sod_violation"
    assert cb.post(f"/api/v1/purchase-requisitions/{pr['id']}/approve", json={}).status_code == 200

    # SoD-2: cannot send/approve PO you created
    po = ca.post(
        "/api/v1/purchase-orders",
        json={
            "supplier_id": refs["sup"].id,
            "order_date": str(date.today()),
            "items": [{"product_id": refs["prod"].id, "quantity": 10, "rate": 100}],
        },
    ).json()
    assert po["created_by"] == "alice_all"
    r = ca.post(f"/api/v1/purchase-orders/{po['id']}/send", json={})
    assert r.status_code == 403
    assert r.json()["code"] == "sod_violation"
    assert cb.post(f"/api/v1/purchase-orders/{po['id']}/send", json={}).status_code == 200
    assert cb.post(f"/api/v1/purchase-orders/{po['id']}/confirm").status_code == 200

    # SoD-3: cannot inspect GRN you received
    po_item_id = po["items"][0]["id"]
    grn = ca.post(
        "/api/v1/goods-receipts",
        json={"po_id": po["id"], "items": [{"po_item_id": po_item_id, "received_quantity": 10}]},
    ).json()
    grn_item_id = grn["items"][0]["id"]
    qc_payload = {
        "grn_id": grn["id"],
        "items": [{
            "grn_item_id": grn_item_id,
            "disposition": "DEVIATION",
            "accepted_quantity": 10,
            "putaway_location_id": refs["loc"].id,
        }],
    }
    r = ca.post("/api/v1/quality-inspections", json=qc_payload)
    assert r.status_code == 403
    assert r.json()["code"] == "sod_violation"
    qc = cb.post("/api/v1/quality-inspections", json=qc_payload).json()

    # SoD-4: cannot approve deviation on QC you recorded
    r = cb.post(f"/api/v1/quality-inspections/{qc['id']}/approve-deviation", json={})
    assert r.status_code == 403
    assert r.json()["code"] == "sod_violation"
    assert ca.post(f"/api/v1/quality-inspections/{qc['id']}/approve-deviation", json={}).status_code == 200

    # SoD-5 & SoD-6: invoice match -> approve payment -> mark paid
    inv = ca.post(
        "/api/v1/vendor-invoices",
        json={
            "supplier_id": refs["sup"].id,
            "po_id": po["id"],
            "items": [{"po_item_id": po_item_id, "description": "Steel Bar", "quantity": 10, "rate": 100}],
        },
    ).json()
    assert ca.post(f"/api/v1/vendor-invoices/{inv['id']}/match", json={}).status_code == 200

    r = ca.post(f"/api/v1/vendor-invoices/{inv['id']}/approve-payment", json={})
    assert r.status_code == 403
    assert r.json()["code"] == "sod_violation"
    assert cb.post(f"/api/v1/vendor-invoices/{inv['id']}/approve-payment", json={}).status_code == 200

    r = cb.post(f"/api/v1/vendor-invoices/{inv['id']}/mark-paid", json={})
    assert r.status_code == 403
    assert r.json()["code"] == "sod_violation"
    assert ca.post(f"/api/v1/vendor-invoices/{inv['id']}/mark-paid", json={}).status_code == 200

    # Check SOD_ENFORCEMENT=warn allows & logs SOD_WARNING
    old_mode = settings.sod_enforcement
    settings.sod_enforcement = "warn"
    try:
        pr2 = ca.post(
            "/api/v1/purchase-requisitions",
            json={
                "department": "Ops",
                "required_by_date": str(date.today() + timedelta(days=5)),
                "items": [{"product_id": refs["prod"].id, "quantity": 2}],
            },
        ).json()
        ca.post(f"/api/v1/purchase-requisitions/{pr2['id']}/submit")
        assert ca.post(f"/api/v1/purchase-requisitions/{pr2['id']}/approve", json={}).status_code == 200
        warnings = api_client.query(AuditLog).filter(AuditLog.action == "SOD_WARNING").all()
        assert len(warnings) >= 1
    finally:
        settings.sod_enforcement = old_mode


# ------------------------------------------------------------------ #
# Audit log visibility & Visitor sandbox rules
# ------------------------------------------------------------------ #


def test_audit_log_visibility_and_visitor_constraints(api_client):
    _create_user(api_client, "adm", ["ADMIN"])
    _create_user(api_client, "mgr", ["PURCHASE_MANAGER"])
    _create_user(api_client, "vis", ["VISITOR"])

    # Cannot combine VISITOR with other roles or set expiry > 30d
    with pytest.raises(Exception):
        _create_user(api_client, "badvis1", ["VISITOR", "WAREHOUSE"])
    with pytest.raises(Exception):
        _create_user(
            api_client,
            "badvis2",
            ["VISITOR"],
            account_expires_at=datetime.now(timezone.utc) + timedelta(days=45),
        )

    c_mgr = _login_client("mgr")
    c_adm = _login_client("adm")
    c_vis = _login_client("vis")

    # Manager cannot read SECURITY logs
    assert c_mgr.get("/api/v1/logs?category=SECURITY").status_code == 403
    mgr_logs = c_mgr.get("/api/v1/logs").json()
    assert all(entry["category"] != "SECURITY" for entry in mgr_logs)

    # Admin can read SECURITY logs
    adm_sec = c_adm.get("/api/v1/logs?category=SECURITY").json()
    assert any(entry["action"] == "LOGIN_SUCCESS" for entry in adm_sec)

    # Visitor gets 503 sandbox_unavailable on business call under SQLite (requires Postgres)
    r = c_vis.get("/api/v1/products")
    assert r.status_code == 503
    assert r.json()["code"] == "sandbox_unavailable"

    # Cloned metadata keeps enum schemas on public while moving tables to vis schema
    cloned = _clone_business_metadata("vis_0123456789abcdef")
    assert "vis_0123456789abcdef.purchase_orders" in cloned.tables
    assert "vis_0123456789abcdef.weld_screenings" in cloned.tables
    assert "vis_0123456789abcdef.machines" in cloned.tables
    assert "vis_0123456789abcdef.ml_replenishment" in cloned.tables
    po_tbl = cloned.tables["vis_0123456789abcdef.purchase_orders"]
    assert po_tbl.c.status.type.schema == "public"

    # Sweep drops expired sandbox rows
    now = datetime.now(timezone.utc)
    vis_user = UserAdminService(api_client).users.get_by_username("vis")
    sb = Sandbox(
        user_id=vis_user.id,
        schema_name="vis_abcdef0123456789",
        status="ACTIVE",
        source="snapshot",
        created_at=now - timedelta(hours=2),
        last_activity_at=now - timedelta(hours=2),
        idle_expires_at=now - timedelta(minutes=1),
        expires_at=now + timedelta(hours=6),
    )
    api_client.add(sb)
    api_client.commit()
    res = SandboxService(api_client).sweep_expired()
    assert res["dropped_sandboxes"] == 1
    api_client.refresh(sb)
    assert sb.status == "EXPIRED"


def test_p3_roles_and_api_key_forbidden_permissions(api_client):
    from app.shared.security.policy import API_KEY_FORBIDDEN_PERMISSIONS

    for p in ("qcai:review", "maint:ack", "maint:wo_write", "maint:dismiss"):
        assert p in API_KEY_FORBIDDEN_PERMISSIONS
    assert "qcai:ingest" not in API_KEY_FORBIDDEN_PERMISSIONS
    assert "insight:ingest" not in API_KEY_FORBIDDEN_PERMISSIONS

    me_perms, me_own = resolve_role_permissions(["MAINTENANCE_ENGINEER"])
    assert {"machine:read", "maint:read", "maint:ack", "maint:wo_write", "pr:create", "pr:read"}.issubset(me_perms)
    assert "maint:dismiss" not in me_perms
    assert "machine:write" not in me_perms
    assert "pr:read" in me_own

    ms_perms, _ = resolve_role_permissions(["MAINTENANCE_SUPERVISOR"])
    assert {"machine:write", "maint:dismiss"}.issubset(ms_perms)
