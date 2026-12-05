import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.shared.error_handlers import register_exception_handlers
from app.shared.security.dependencies import verify_route_security
from app.shared.security.policy import set_current_principal, reset_current_principal

from app.iam.api import admin_router, auth_router
from app.iam.bootstrap import bootstrap_admin_if_empty, ensure_iam_schema
from app.iam.sandbox_service import SandboxService, verify_visitor_db_grants

from app.master_data.unit import api as unit_api
from app.master_data.manufacturer import api as manufacturer_api
from app.master_data.product import api as product_api

from app.procurement.supplier import api as supplier_api
from app.procurement.requisition import api as requisition_api
from app.procurement.rfq import api as rfq_api
from app.procurement.vendor_quotation import api as vendor_quotation_api
from app.procurement.purchase_order import api as purchase_order_api
from app.procurement.vendor_invoice import api as vendor_invoice_api
from app.procurement.dashboard import api as procurement_dashboard_api

from app.wms.warehouse_structure import api as warehouse_api
from app.wms.inventory import api as inventory_api
from app.wms.goods_receipt import api as goods_receipt_api

from app.quality.inspection import api as quality_inspection_api
from app.quality.weld_screening import api as weld_screening_api

from app.maintenance.machine import api as machine_api
from app.maintenance.health import api as machine_health_api
from app.maintenance.alert import api as maintenance_alert_api
from app.maintenance.work_order import api as maintenance_work_order_api

from app.analytics.model_registry import api as analytics_registry_api
from app.analytics.insights import api as analytics_insights_api

from app.platform.search import api as search_api
from app.platform.logs import api as logs_api

from app.db.connection import Base, SessionLocal, engine
from app.db import model_registry  # noqa: F401 - importing registers every model on Base.metadata


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_iam_schema()
    Base.metadata.create_all(bind=engine)
    verify_route_security(app)
    verify_visitor_db_grants()
    db = SessionLocal()
    try:
        bootstrap_admin_if_empty(db)
        SandboxService(db).sweep_expired()
    finally:
        db.close()
    yield


_is_dev = settings.env.lower() == "dev"
app = FastAPI(
    title=settings.project_name,
    lifespan=lifespan,
    docs_url="/docs" if _is_dev else None,
    redoc_url="/redoc" if _is_dev else None,
    openapi_url="/openapi.json" if _is_dev else None,
)


@app.middleware("http")
async def _principal_context_cleanup(request: Request, call_next):
    token = set_current_principal(None)
    try:
        return await call_next(request)
    finally:
        reset_current_principal(token)


register_exception_handlers(app)

# iam / auth
app.include_router(auth_router, prefix=settings.api_v1_prefix)
app.include_router(admin_router, prefix=settings.api_v1_prefix)

# master_data
app.include_router(unit_api.router, prefix=settings.api_v1_prefix)
app.include_router(manufacturer_api.router, prefix=settings.api_v1_prefix)
app.include_router(product_api.router, prefix=settings.api_v1_prefix)

# procurement
app.include_router(supplier_api.router, prefix=settings.api_v1_prefix)
app.include_router(requisition_api.router, prefix=settings.api_v1_prefix)
app.include_router(rfq_api.router, prefix=settings.api_v1_prefix)
app.include_router(vendor_quotation_api.router, prefix=settings.api_v1_prefix)
app.include_router(purchase_order_api.router, prefix=settings.api_v1_prefix)
app.include_router(vendor_invoice_api.router, prefix=settings.api_v1_prefix)
app.include_router(procurement_dashboard_api.router, prefix=settings.api_v1_prefix)

# wms
app.include_router(warehouse_api.router, prefix=settings.api_v1_prefix)
app.include_router(inventory_api.router, prefix=settings.api_v1_prefix)
app.include_router(goods_receipt_api.router, prefix=settings.api_v1_prefix)

# quality
app.include_router(quality_inspection_api.router, prefix=settings.api_v1_prefix)
app.include_router(weld_screening_api.router, prefix=settings.api_v1_prefix)

# maintenance
app.include_router(machine_api.router, prefix=settings.api_v1_prefix)
app.include_router(machine_health_api.router, prefix=settings.api_v1_prefix)
app.include_router(maintenance_alert_api.router, prefix=settings.api_v1_prefix)
app.include_router(maintenance_work_order_api.router, prefix=settings.api_v1_prefix)

# analytics
app.include_router(analytics_registry_api.router, prefix=settings.api_v1_prefix)
app.include_router(analytics_insights_api.router, prefix=settings.api_v1_prefix)

# platform
app.include_router(search_api.router, prefix=settings.api_v1_prefix)
app.include_router(logs_api.router, prefix=settings.api_v1_prefix)


@app.get("/health", tags=["Health"])
def health_check():
    return {"status": "ok"}


def _resolve_dir(candidates: list[str]) -> str | None:
    for p in candidates:
        if os.path.isdir(p):
            return p
    return None


_assets_dir = _resolve_dir([
    "frontend/assets",
    "../frontend/assets",
    "../../frontend/assets",
    "/code/frontend/assets",
])
if _assets_dir:
    app.mount("/assets", StaticFiles(directory=_assets_dir), name="assets")

_dist_dir = _resolve_dir([
    "frontend/dist",
    "../frontend/dist",
    "../../frontend/dist",
    "/code/frontend/dist",
])
if _dist_dir:
    app.mount("/", StaticFiles(directory=_dist_dir, html=True), name="frontend")
