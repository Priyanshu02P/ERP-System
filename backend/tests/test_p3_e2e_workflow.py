from pathlib import Path

from fastapi.testclient import TestClient

from app.analytics.loader.service import PackLoaderService, seed_p3_scenario
from app.config import settings
from app.db.connection import get_db, get_iam_db
from app.iam.service import ApiKeyService, UserAdminService, login_ip_limiter, visitor_rate_limiter
from app.main import app
from app.wms.inventory.models import Inventory
from app.wms.warehouse_structure.models.location import Location


def _login(username: str, password: str = "strong-password-1234") -> TestClient:
    c = TestClient(app)
    r = c.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, r.text
    c.headers.update({"X-CSRF-Token": r.json()["csrf_token"]})
    return c


def test_p3_end_to_end_http_workflow(db_session):
    """HTTP TestClient smoke walk of the §10 real working-day workflow end to end."""
    login_ip_limiter.reset()
    visitor_rate_limiter.reset()

    def override_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_iam_db] = override_db

    old_dir = settings.ml_artifacts_dir
    pack_dir = Path(__file__).resolve().parents[2] / "ml_artifacts"
    settings.ml_artifacts_dir = str(pack_dir)

    try:
        u_svc = UserAdminService(db_session)
        adm = u_svc.create_user(username="adm", display_name="Admin", password="strong-password-1234", roles=["ADMIN"])
        u_svc.create_user(username="maint_eng", display_name="Maint Eng", password="strong-password-1234", roles=["MAINTENANCE_ENGINEER"])
        u_svc.create_user(username="maint_sup", display_name="Maint Sup", password="strong-password-1234", roles=["MAINTENANCE_SUPERVISOR"])
        u_svc.create_user(username="purch_off", display_name="Purch Off", password="strong-password-1234", roles=["PURCHASE_OFFICER"])
        u_svc.create_user(username="purch_mgr", display_name="Purch Mgr", password="strong-password-1234", roles=["PURCHASE_MANAGER"])
        u_svc.create_user(username="qc_insp", display_name="QC Insp", password="strong-password-1234", roles=["QC_INSPECTOR"])
        u_svc.create_user(username="qc_sup", display_name="QC Sup", password="strong-password-1234", roles=["QC_SUPERVISOR"])

        # Seed scenario preconditions + load full ml_artifacts pack
        scenario = seed_p3_scenario(db_session)
        assert scenario["grn_number"] == "GRN-2026-00001"
        PackLoaderService(db_session).load_pack(pack_dir)

        c_eng = _login("maint_eng")
        c_off = _login("purch_off")
        c_mgr = _login("purch_mgr")
        c_qci = _login("qc_insp")
        c_qcs = _login("qc_sup")

        # 1. Maintenance Engineer acks CRITICAL alert, plans WO, orders spare parts (DRAFT PR)
        alerts = c_eng.get("/api/v1/maintenance-alerts?tier=CRITICAL").json()
        assert len(alerts) >= 1
        crit_alert = alerts[0]
        assert c_eng.post(f"/api/v1/maintenance-alerts/{crit_alert['id']}/ack").status_code == 200

        wo = c_eng.post(
            "/api/v1/maintenance-work-orders",
            json={"machine_id": crit_alert["machine_id"], "alert_id": crit_alert["id"]},
        ).json()
        assert wo["status"] == "PLANNED"
        spare_pr = c_eng.post(f"/api/v1/maintenance-work-orders/{wo['id']}/spare-parts-requisition").json()
        assert spare_pr["status"] == "DRAFT"

        # 2. Purchase Officer submits PR, sees supplier risk, Purchase Manager approves (SoD-9)
        assert c_off.post(f"/api/v1/purchase-requisitions/{spare_pr['id']}/submit").status_code == 200
        assert c_off.get("/api/v1/insights/suppliers/risk").status_code == 200
        assert c_mgr.post(f"/api/v1/purchase-requisitions/{spare_pr['id']}/approve").status_code == 200

        # 3. QC Inspector opens Weld Screening, verifies authenticated image streaming, reviews required images, completes screening
        screenings = c_qci.get("/api/v1/weld-screenings").json()
        assert len(screenings) >= 1
        ws_id = screenings[0]["id"]
        detail = c_qci.get(f"/api/v1/weld-screenings/{ws_id}").json()

        first_img_id = detail["images"][0]["image_id"]
        # Unauthenticated image fetch -> 401
        assert TestClient(app).get(f"/api/v1/weld-images/{first_img_id}/file").status_code == 401
        # Authenticated image fetch -> 200 PNG
        img_resp = c_qci.get(f"/api/v1/weld-images/{first_img_id}/file")
        assert img_resp.status_code == 200
        assert img_resp.content.startswith(b"\x89PNG")

        for im in detail["images"]:
            if im["requires_review"]:
                hv = "NOT_OK" if im["prediction"]["verdict"] in ("REJECT", "REVIEW") else "OK"
                r = c_qci.put(
                    f"/api/v1/weld-screenings/{ws_id}/images/{im['image_id']}/review",
                    json={"human_verdict": hv, "comment": "Reviewed on shop floor"},
                )
                assert r.status_code == 200, r.text

        assert c_qci.post(f"/api/v1/weld-screenings/{ws_id}/complete").status_code == 200

        # 4. QC Inspector records QC with screening_id: ACCEPT blocked (409), DEVIATION succeeds -> QC Supervisor approves -> Inventory created
        loc_id = db_session.query(Location).first().id
        grn_id = detail["grn_id"]
        grn_item_id = detail["grn_item_id"]

        bad_qc = c_qci.post(
            "/api/v1/quality-inspections",
            json={
                "grn_id": grn_id,
                "items": [
                    {
                        "grn_item_id": grn_item_id,
                        "disposition": "ACCEPT",
                        "accepted_quantity": 24,
                        "putaway_location_id": loc_id,
                        "screening_id": ws_id,
                    }
                ],
            },
        )
        assert bad_qc.status_code == 409
        assert bad_qc.json()["code"] == "ai_evidence_conflict"

        dev_qc = c_qci.post(
            "/api/v1/quality-inspections",
            json={
                "grn_id": grn_id,
                "items": [
                    {
                        "grn_item_id": grn_item_id,
                        "disposition": "DEVIATION",
                        "accepted_quantity": 20,
                        "rejected_quantity": 4,
                        "putaway_location_id": loc_id,
                        "screening_id": ws_id,
                    }
                ],
            },
        )
        assert dev_qc.status_code == 201, dev_qc.text
        qc_id = dev_qc.json()["id"]
        assert c_qcs.post(f"/api/v1/quality-inspections/{qc_id}/approve-deviation", json={}).status_code == 200
        assert db_session.query(Inventory).filter(Inventory.quantity == 20).count() >= 1

        # 5. Service API key with qcai:ingest is allowed (not forbidden)
        _, raw_key = ApiKeyService(db_session).create_key(
            name="weld-cam-station",
            permissions=["qcai:ingest", "qcai:read"],
            allowed_ips=None,
            expires_at=None,
            created_by_user_id=adm.id,
        )
        svc_client = TestClient(app)
        svc_client.headers.update({"Authorization": f"Bearer {raw_key}"})
        assert svc_client.get("/api/v1/weld-screenings").status_code == 200

        # 6. Warehouse/Purchase Officer views stale replenishment and creates netted draft PR
        rep = c_off.get("/api/v1/insights/replenishment").json()
        assert rep["stale"] is True
        grade_a_prod = next(i["product_id"] for i in rep["items"] if i["reliability_grade"] == "A")
        r_pr = c_off.post(
            "/api/v1/insights/replenishment/draft-pr",
            json={"product_ids": [grade_a_prod], "acknowledge_stale": True},
        )
        assert r_pr.status_code == 201, r_pr.text
        assert r_pr.json()["status"] == "DRAFT"

        # 7. Complete WO -> alert resolves & machine resets
        assert c_eng.post(f"/api/v1/maintenance-work-orders/{wo['id']}/complete", json={}).status_code == 200
        assert c_eng.get(f"/api/v1/maintenance-alerts/{crit_alert['id']}").json()["status"] == "RESOLVED"
    finally:
        settings.ml_artifacts_dir = old_dir
        app.dependency_overrides.clear()
