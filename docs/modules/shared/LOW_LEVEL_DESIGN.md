# Low-Level Design — Shared Kernel (`app/shared/`)

> Part of the module-wise low-level design set. See
> [`../../HIGH_LEVEL_ARCHITECTURE.md`](../../HIGH_LEVEL_ARCHITECTURE.md) for how this fits together,
> and [`../../BUSINESS_DECISIONS.md`](../../BUSINESS_DECISIONS.md) for the "why" behind these rules.
> Sibling modules: [master_data](../master_data/LOW_LEVEL_DESIGN.md),
> [procurement](../procurement/LOW_LEVEL_DESIGN.md), [wms](../wms/LOW_LEVEL_DESIGN.md),
> [quality](../quality/LOW_LEVEL_DESIGN.md), [platform](../platform/LOW_LEVEL_DESIGN.md).

`app/shared/` is not a business domain — it's the kernel every domain module depends on: base
classes, cross-cutting utilities, and the vocabulary of errors every service speaks. Nothing in
`app/shared/` imports from a domain package; the dependency arrow only ever points the other way.

| File | Purpose |
|---|---|
| `enums.py` | Every `str, enum.Enum` shared across domains (`ProductType`, `InventoryStatus`, `POStatus`, `PRStatus`, `RFQStatus`, `QuotationStatus`, `InvoiceStatus`, `GRNStatus`, `QCDisposition`, `QCItemDisposition`, `SupplierCategory`, `LocationCategory`, `SourceChannel`, plus Spec P3 enums `PredictionSource`, `WeldVerdict`, `WeldScreeningStatus`, `WeldHumanVerdict`, `HealthTier`, `ConfidenceTier`, `MaintAlertStatus`, `WorkOrderStatus`, `ReliabilityGrade`, `RiskBand`, `AnomalyDisposition`, ...) |
| `mixins.py` | `IDMixin`, `TimestampMixin`, `ActiveMixin` — give every model `id`/`created_at`/`updated_at`/`is_active` for free |
| `schemas_common.py` | Shared Pydantic base classes (e.g. `ORMBase`) reused by every domain's `schemas.py` |
| `base_repository.py` | `BaseRepository[ModelType]` |
| `base_service.py` | `BaseService[ModelType]` |
| `exceptions.py` | `ServiceError`, `NotFoundError`, `ConflictError`, `ValidationError`, `ReferencedEntityError`, `AuthenticationError`, `PermissionDeniedError`, `SandboxExpiredError`, `RateLimitError`, `SandboxUnavailableError` |
| `fuzzy_match.py` | Stdlib-only fuzzy text matcher used by the review-queue pattern |
| `transaction_logger.py` | Audit-trail writer (`log_transaction`, `log_security_event`) and reader (`read_audit_logs`, `read_transactions`) backed by `iam.audit_log` + `backend/transaction.log` |
| `error_handlers.py` | Maps all typed exceptions above to HTTP responses (with additive `code`), registered once in `app/main.py` |
| `security/` | `policy.py` (10 roles, 71 permissions, `Principal`, `ContextVar`), `passwords.py` (`argon2id`), `rate_limit.py`, `dependencies.py` (`get_principal`, `require`, `verify_route_security`), `identity.py` (`resolve_actor_identity`, `enforce_sod`) |

## `BaseService[ModelType]` (`base_service.py`)

Generic base every concrete service extends via `super().__init__(self.repository, entity_name=...)`.
Gives every module the same five operations for free, backed by whatever `BaseRepository` subclass the
concrete service constructs:

| Method | Purpose |
|---|---|
| `__init__(repository, entity_name="Entity")` | Stores the repository + a human-readable name used in `NotFoundError` messages |
| `get(id) -> ModelType` | Fetch by id or raise `NotFoundError(f"{entity_name} with id={id} not found")` |
| `get_all() -> List[ModelType]` | Unpaginated full list (small reference tables only) |
| `get_page(skip=0, limit=100) -> List[ModelType]` | Paginated list, used by every `GET /<resource>` list endpoint |
| `count() -> int` | Row count |
| `create(obj) -> ModelType` | Passthrough to `repository.create` |
| `update(obj) -> ModelType` | Passthrough to `repository.update` |
| `delete(id) -> None` | `get()` then `repository.delete()` — concrete services override this when a delete needs a business check first (e.g. `ReferencedEntityError`) |

## `BaseRepository[ModelType]` (`base_repository.py`)

Plain database access only — no business rules. Every concrete repository across every domain
subclasses this and adds only what its service actually needs beyond it:

`get`, `get_all`, `create`, `update`, `delete`, `exists`, `count`, `paginate`, `filter`, `bulk_create`.

## Exceptions (`exceptions.py`)

Four typed errors, all extending `ServiceError(message)`. See
`../../HIGH_LEVEL_ARCHITECTURE.md §4.1` for the HTTP status each maps to. Services never raise raw
`Exception`/`HTTPException` — this is the only vocabulary of failure the service layer speaks, which is
what lets `error_handlers.py` map them centrally instead of every router needing its own try/except.

## Fuzzy matching (`fuzzy_match.py`)

Stdlib-only (`difflib.SequenceMatcher`) first-pass text matcher, shared by
`procurement/vendor_quotation/service.py` and `procurement/vendor_invoice/service.py` to route
AI-parsed lines into "confidently mapped" vs. "needs human review".

| Symbol | Purpose |
|---|---|
| `ProductMatchCandidate(id, code, name)` | One thing a free-text description could match against — reused for both Products (quotations) and PurchaseOrderItems (invoices, keyed by `po_item.id` instead of a product id) |
| `ProductMatchResult(product_id, confidence)` | The outcome — `product_id` is `None` below threshold even though `confidence` is always populated, so a review UI can show "closest guess: 0.42" |
| `best_product_match(raw_description, candidates, threshold=0.55)` | Scores `raw_description` against every candidate's `name` and `code` (best of the two), returns the single best match; `product_id` only set if `confidence >= threshold` |

## Audit & transaction log (`transaction_logger.py`)

Writes structured `BUSINESS` and `SECURITY` entries to `iam.audit_log` via the privileged IAM
session factory (with `actor_kind`, `actor_user_id`, `actor_username`, `sandbox_id`, `ip_address`)
and appends a JSON line to `backend/transaction.log`. `read_audit_logs()` reads `iam.audit_log`
with category, sandbox, and search filtering for `GET /api/v1/logs`.

## Security kernel (`app/shared/security/`)

- `policy.py`: Single source of truth for `Role`, the 60-permission `PERMISSIONS` catalog, `ROLE_GRANTS`, `VISITOR_EXCLUDED_PERMISSIONS`, `API_KEY_FORBIDDEN_PERMISSIONS`, `Principal`, `SandboxRef`, and `_principal_ctx` (`ContextVar`).
- `passwords.py`: `argon2id` hashing (`argon2-cffi`), constant-time `dummy_verify`, password/username policy checks, SHA-256 token hashing.
- `dependencies.py`: `get_principal` (cookie session + Bearer API key + CSRF + forced password change + Visitor sandbox provisioning), `require(*perms, any_of=False)`, `authenticated_only`, `public_route`, and `verify_route_security(app)`.
- `identity.py`: `resolve_actor_identity` (derives `*_by` and `*_user_id` from `Principal`; logs `IDENTITY_OVERRIDE_IGNORED` on mismatched client input) and `enforce_sod` (SoD-1..6 under `SOD_ENFORCEMENT=strict|warn|off`).

## Error handling → HTTP status codes (`error_handlers.py`)

| Exception | HTTP status | Raised when |
|---|---|---|
| `NotFoundError` | 404 | `BaseService.get()` can't find the id (or `REQUESTER` accesses another user's PR) |
| `ValidationError` | 422 | A business rule about the *shape* of the request fails (unmapped line, missing FK, out-of-range value) |
| `ConflictError` | 409 | A business rule about *state* fails (wrong status for this transition, already-done action, sandbox quota exceeded) |
| `ReferencedEntityError` | 409 | A delete would orphan something that still points at it |
| `AuthenticationError` | 401 | Missing/invalid/expired/revoked session or API key (`code: unauthenticated`) |
| `PermissionDeniedError` | 403 | Missing permission (`forbidden`), CSRF (`csrf_failed`), `password_change_required`, or `sod_violation` |
| `SandboxExpiredError` | 410 | Visitor sandbox expired (`code: sandbox_expired`) |
| `RateLimitError` | 429 | Rate limit exceeded (`code: rate_limited` + `Retry-After`) |
| `SandboxUnavailableError` | 503 | Sandbox creation failed or cap reached (`code: sandbox_unavailable`) |
