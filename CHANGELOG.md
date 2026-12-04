# Changelog

All notable changes implementing `specs/p1.md` and `specs/p2.md` (Authentication, RBAC, Identity, Segregation of Duties, Visitor Sandbox, and Audit Trail) are documented here.

## 2026-12-04 — Authentication, RBAC, Identity, SoD & Visitor Sandbox

### Security Kernel (`backend/app/shared/`)
- Added `backend/app/shared/security/policy.py` defining the 8 roles (`ADMIN`, `VISITOR`, `PURCHASE_MANAGER`, `PURCHASE_OFFICER`, `WAREHOUSE`, `QC_INSPECTOR`, `QC_SUPERVISOR`, `REQUESTER`), all 60 `resource:action` permissions, the role-to-permission matrix, `VISITOR` exclusions (8 permissions), API-key forbidden permissions, `Principal`, `SandboxRef`, and request `ContextVar` helpers.
- Added `backend/app/shared/security/passwords.py` implementing `argon2id` (`argon2-cffi`) password hashing, constant-time dummy verification for unknown users, transparent re-hashing, password policy (12–128 chars, username/common-password rejection), and username validation.
- Added `backend/app/shared/security/rate_limit.py` implementing an in-process sliding-window rate limiter (10 login attempts/min/IP, 120 req/min/Visitor).
- Added `backend/app/shared/security/dependencies.py` implementing `get_principal` (cookie session + Bearer API key resolution, CSRF `X-CSRF-Token` + `Origin`/`Referer` host verification, `must_change_password` enforcement, Visitor sandbox routing/rate-limit/row-quota hooks), `require(...)`, `authenticated_only`, `public_route`, and the `verify_route_security(app)` deny-by-default startup guard.
- Added `backend/app/shared/security/identity.py` implementing `resolve_actor_identity` (server-derived `*_by` and `*_user_id` stamping with `IDENTITY_OVERRIDE_IGNORED` audit logging) and `enforce_sod` (SoD-1 through SoD-6 with `SOD_ENFORCEMENT=strict|warn|off`).
- Extended `backend/app/shared/exceptions.py` and `backend/app/shared/error_handlers.py` with `AuthenticationError` (401), `PermissionDeniedError` (403), `SandboxExpiredError` (410), `RateLimitError` (429 + `Retry-After`), and `SandboxUnavailableError` (503) with additive error `code` fields.
- Updated `backend/app/shared/transaction_logger.py` to write `BUSINESS` and `SECURITY` entries to `iam.audit_log` (via privileged engine) with actor/sandbox context alongside the JSONL sink.

### IAM & Visitor Sandbox (`backend/app/iam/`, `backend/app/db/`)
- Added IAM models in `backend/app/iam/models.py` (`iam.users`, `iam.user_roles`, `iam.sessions`, `iam.api_keys`, `iam.sandboxes`, `iam.audit_log`), registered in `backend/app/db/model_registry.py`.
- Updated `backend/app/db/connection.py` with `get_iam_db()` (privileged session) and principal-aware `get_db(request)` routing Visitor principals to `visitor_engine` (`VISITOR_DATABASE_URL`) with `SET LOCAL search_path TO "<vis_schema>", public` per transaction begin, plus SQLite `schema_translate_map={"iam": None}` for tests.
- Added `backend/app/iam/service.py` (`AuthService`, `UserAdminService`, `ApiKeyService`) with login lockout, session fixation prevention, last-admin protection, admin password reset, session revocation, and scoped API key issuance.
- Added `backend/app/iam/sandbox_service.py` (`SandboxService`, `verify_visitor_db_grants`, `enforce_sandbox_row_quota`) for per-visitor schema cloning (`snapshot` via `REPEATABLE READ` or `demo`), sequence resyncing, idle/hard TTL sweeps, orphan schema cleanup, and startup `erp_visitor` privilege verification.
- Added `backend/app/iam/api.py` (`/api/v1/auth/*` and `/api/v1/admin/*` endpoints) and `backend/app/iam/bootstrap.py` (`python -m app.iam.bootstrap create-admin` + `bootstrap_admin_if_empty`).
- Updated `backend/app/config.py`, `backend/requirements.txt`, and `backend/app/main.py` (lifespan hooks, ContextVar cleanup middleware, Swagger disabled unless `ENV=dev`).

### Business Domains (RBAC, Ownership, Identity & SoD)
- Applied `require(...)` permissions to every endpoint across `master_data`, `procurement`, `wms`, `quality`, and `platform`.
- Updated `GET /api/v1/logs` (`backend/app/platform/logs/api.py`) to read from `iam.audit_log`, filter Visitor logs to their own `sandbox_id`, hide sandbox entries from default views unless `include_sandbox=true`, and gate `SECURITY` logs on `user:manage`.
- Added soft nullable `*_user_id` columns and server-derived actor stamping across `PurchaseRequisition`, `VendorQuotation`, `PurchaseOrder` (including `created_by` / `created_by_user_id`), `GoodsReceipt`, `QualityInspection`, and `VendorInvoice`.
- Implemented `REQUESTER` ownership filtering on `PurchaseRequisitionService` (list query filtering + 404 on single-record access to another user's PR).
- Enforced SoD-1 through SoD-6 across `PurchaseRequisitionService`, `PurchaseOrderService`, `QualityInspectionService`, and `VendorInvoiceService`.

### Frontend (`frontend/web/`, `frontend/dist/`)
- Updated `frontend/web/src/api.js` to store `csrf_token` in memory only, send `X-CSRF-Token` on unsafe methods, and surface `401`/`403 password_change_required`/`410 sandbox_expired` events.
- Added `frontend/web/src/state/AuthContext.jsx`, `frontend/web/src/pages/Login.jsx` (Sign in + forced/voluntary password change), `frontend/web/src/components/SandboxBanner.jsx` (countdown, snapshot timestamp, Reset, and Expiry modal), and `frontend/web/src/pages/AdminIAM.jsx` (Users, Sessions, API Keys, Sandboxes).
- Updated `AppDataContext.jsx`, `Sidebar.jsx`, `App.jsx`, `Logs.jsx`, `styles.css`, and procurement/WMS/QC modals (`Requisitions.jsx`, `PurchaseOrders.jsx`, `Quotations.jsx`, `GoodsReceipts.jsx`, `QualityInspections.jsx`, `VendorInvoices.jsx`) for permission-aware loading/navigation and server-derived identity.
- Rebuilt production bundle into `frontend/dist/`.

### Database Migrations, Infrastructure, Automation & Docs
- Added Alembic revision `backend/alembic/versions/9d4c2a1b8e01_add_iam_and_actor_user_ids.py` creating `iam` schema/tables, `*_user_id` columns, and the `erp_visitor` PostgreSQL role/grants.
- Added `postgres/init/02-create-visitor-role.sql` and updated `docker-compose.yml` environment configuration.
- Added `backend/scripts/generate_rbac_docs.py` to generate and verify the Role x Permission matrix against `specs/p1.md`.
- Updated `n8n/workflows/*.json` and `n8n/workflows/README.md` with per-workflow `Authorization: Bearer` headers.
- Updated `backend/tests/conftest.py`, `backend/tests/test_search.py`, and added `backend/tests/test_iam_rbac.py`.

### Documentation
- Updated `README.md`, `docs/HIGH_LEVEL_ARCHITECTURE.md`, `docs/API.md`, and `docs/BUSINESS_DECISIONS.md` to reflect Authentication, RBAC, SoD, `iam.audit_log`, Visitor sandboxes, and scoped n8n API keys.
- Added `docs/modules/iam/LOW_LEVEL_DESIGN.md` and updated `docs/modules/{shared,platform,procurement,wms,quality}/LOW_LEVEL_DESIGN.md`.
