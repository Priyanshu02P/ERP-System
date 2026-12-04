# Low-Level Design — IAM (`app/iam/`)

> Part of the module-wise low-level design set. See
> [`../../HIGH_LEVEL_ARCHITECTURE.md`](../../HIGH_LEVEL_ARCHITECTURE.md) for how this fits together,
> and [`../../BUSINESS_DECISIONS.md`](../../BUSINESS_DECISIONS.md) for the "why" behind these rules.
> Foundations these services build on: [shared kernel](../shared/LOW_LEVEL_DESIGN.md).
> Sibling modules: [master_data](../master_data/LOW_LEVEL_DESIGN.md),
> [procurement](../procurement/LOW_LEVEL_DESIGN.md), [wms](../wms/LOW_LEVEL_DESIGN.md),
> [quality](../quality/LOW_LEVEL_DESIGN.md), [platform](../platform/LOW_LEVEL_DESIGN.md).

Identity & Access Management, API key management, audit log persistence, and Visitor sandbox
lifecycle. All tables live in the PostgreSQL **`iam` schema** (translated to `None` on SQLite in tests
via `schema_translate_map`).

| File | Purpose |
|---|---|
| `models.py` | `User`, `UserRole`, `UserSession` (`iam.sessions`), `ApiKey` (`iam.api_keys`), `Sandbox` (`iam.sandboxes`), `AuditLog` (`iam.audit_log`) |
| `schemas.py` | Auth (`LoginRequest`, `AuthMeResponse`, `ChangePasswordRequest`, `SandboxInfo`) and Admin (`UserCreate/Update/Read`, `PasswordResetResponse`, `SessionRead`, `ApiKeyCreate/Read/CreateResponse`, `SandboxRead`) schemas |
| `repository.py` | `UserRepository`, `SessionRepository`, `ApiKeyRepository`, `SandboxRepository` |
| `service.py` | `AuthService`, `UserAdminService`, `ApiKeyService`, plus sliding-window limiters (`login_ip_limiter`, `visitor_rate_limiter`) |
| `sandbox_service.py` | `SandboxService`, `verify_visitor_db_grants()`, `enforce_sandbox_row_quota()`, `_clone_business_metadata()` |
| `bootstrap.py` | CLI (`python -m app.iam.bootstrap create-admin --username <name>`) and `bootstrap_admin_if_empty()` startup hook |
| `api.py` | `auth_router` (`/api/v1/auth/*`) and `admin_router` (`/api/v1/admin/*`) |

## `AuthService` (`app/iam/service.py`)

| Method | Purpose |
|---|---|
| `login(username, password, ip_address, user_agent)` | Enforces 10/min/IP throttle (`429`), runs constant-time `dummy_verify` on unknown/locked users, locks for 15–60 min after 5 failures, checks `is_active` and `account_expires_at`, rehashes argon2id if needed, issues a fresh session + CSRF token, triggers lazy sandbox sweep for Visitors, logs `LOGIN_SUCCESS`/`LOGIN_FAILURE` |
| `logout(session_id, actor)` | Sets `revoked_at` on the session, logs `LOGOUT` |
| `change_password(user_id, current_password, new_password, current_session_id, actor)` | Verifies current password, enforces 12–128 char policy, clears `must_change_password`, revokes all other sessions of the user, logs `PASSWORD_CHANGE` |

## `UserAdminService` (`app/iam/service.py`)

| Method | Purpose |
|---|---|
| `create_user(...)` | Validates username (`^[a-z0-9._-]{3,50}$`), password policy, role rules (`VISITOR` is exclusive and requires `account_expires_at`, default 7d, max 30d), creates user + roles |
| `update_user(...)` | Updates `display_name`, `roles`, and `account_expires_at`; blocks removing `ADMIN` from the last active admin (`409`) |
| `disable_user(user_id)` / `enable_user(user_id)` | Toggles `is_active` (with last-admin guard); disabling revokes all active sessions and drops any active Visitor sandbox |
| `unlock_user(user_id)` | Clears `failed_login_count`, `lockout_count`, `locked_until` |
| `reset_password(user_id)` | Generates a one-time 16-char temp password, sets `must_change_password=True`, revokes all active sessions |
| `list_sessions()` / `revoke_session(id)` / `revoke_user_sessions(user_id)` | Active session inspection and immediate revocation |

## `ApiKeyService` (`app/iam/service.py`)

| Method | Purpose |
|---|---|
| `create_key(name, permissions, allowed_ips, expires_at, created_by_user_id)` | Rejects unknown or forbidden permissions (`API_KEY_FORBIDDEN_PERMISSIONS` — no approvals, GRN, QC, deletes, or IAM admin), issues `erp_<env>_<prefix8>_<secret>`, stores SHA-256 hash, returns raw key once |
| `revoke_key(key_id)` | Sets `revoked_at`, logs `API_KEY_REVOKE` |

## `SandboxService` (`app/iam/sandbox_service.py`)

| Symbol | Purpose |
|---|---|
| `verify_visitor_db_grants()` | Startup self-check querying `information_schema.role_table_grants` & `has_schema_privilege` on Postgres; disables Visitor mode if `erp_visitor` has any write privilege on `public` or any privilege on `iam` |
| `get_or_create_active_for_user(user)` | Returns valid active sandbox (extending `idle_expires_at` at most once/30s), drops expired sandbox and raises `SandboxExpiredError` (`410`), or provisions a new sandbox |
| `create_sandbox(user)` | Runs `sweep_expired()`, enforces `VISITOR_MAX_CONCURRENT` (`503`), creates `vis_<16 hex>` schema, clones business tables (enums kept in `public`), copies `REPEATABLE READ` snapshot or runs `demo` seed, resyncs serial sequences, grants privileges to `erp_visitor` |
| `reset_sandbox(user)` / `purge_sandbox_by_id(id)` | Drops schema (`DROP SCHEMA ... CASCADE`) and marks `DROPPED`; `reset_sandbox` provisions a fresh replacement |
| `sweep_expired()` | Drops sandboxes past `idle_expires_at`/`expires_at` or owned by inactive/expired users, plus any orphaned `vis_*` schemas |
| `enforce_sandbox_row_quota(db, schema_name)` | Checks `pg_stat_user_tables.n_live_tup` against `VISITOR_SANDBOX_ROW_QUOTA` (`409` when exceeded) |
