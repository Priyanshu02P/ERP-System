from datetime import datetime, timedelta, timezone
import hmac
import ipaddress
from typing import Callable, Iterable, Optional
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, Request
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session

from app.config import settings
from app.db.connection import engine, get_iam_db, is_postgres
from app.iam.models import ApiKey, User, UserSession
from app.iam.repository import ApiKeyRepository, SandboxRepository, SessionRepository
from app.iam.sandbox_service import SandboxService, as_utc, enforce_sandbox_row_quota
from app.iam.service import visitor_rate_limiter
from app.shared.exceptions import (
    AuthenticationError,
    PermissionDeniedError,
    RateLimitError,
)
from app.shared.security.passwords import hash_token
from app.shared.security.policy import (
    Principal,
    Role,
    SandboxRef,
    resolve_role_permissions,
    set_current_principal,
)
from app.shared.transaction_logger import TransactionAction, log_security_event

_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_PASSWORD_CHANGE_EXEMPT_PATHS = frozenset({
    f"{settings.api_v1_prefix}/auth/me",
    f"{settings.api_v1_prefix}/auth/logout",
    f"{settings.api_v1_prefix}/auth/change-password",
})


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
    return "unknown"


def _check_origin_host(request: Request) -> None:
    host = (request.headers.get("host") or "").strip().lower()
    if not host:
        return
    origin = request.headers.get("origin")
    if origin:
        parsed = urlparse(origin)
        if parsed.netloc and parsed.netloc.lower() != host:
            raise PermissionDeniedError("Cross-origin unsafe request rejected.", code="csrf_failed")
        return
    referer = request.headers.get("referer")
    if referer:
        parsed = urlparse(referer)
        if parsed.netloc and parsed.netloc.lower() != host:
            raise PermissionDeniedError("Cross-origin unsafe request rejected.", code="csrf_failed")


def _ip_allowed(client_ip: str, allowed_ips: Optional[list[str]]) -> bool:
    if not allowed_ips:
        return True
    try:
        addr = ipaddress.ip_address(client_ip)
    except ValueError:
        return client_ip in allowed_ips
    for entry in allowed_ips:
        try:
            if "/" in entry:
                if addr in ipaddress.ip_network(entry, strict=False):
                    return True
            else:
                if addr == ipaddress.ip_address(entry):
                    return True
        except ValueError:
            if client_ip == entry:
                return True
    return False


def _authenticate_api_key(
    raw_key: str,
    request: Request,
    iam_db: Session,
) -> Principal:
    repo = ApiKeyRepository(iam_db)
    key_row: Optional[ApiKey] = repo.get_by_key_hash(hash_token(raw_key))
    now = datetime.now(timezone.utc)
    if key_row is None or key_row.revoked_at is not None:
        raise AuthenticationError("Invalid or revoked API key")
    if key_row.expires_at is not None and now >= as_utc(key_row.expires_at):
        raise AuthenticationError("API key expired")

    ip = _client_ip(request)
    if not _ip_allowed(ip, key_row.allowed_ips):
        raise PermissionDeniedError("Client IP not allowed for this API key", code="forbidden")

    last_used = as_utc(key_row.last_used_at)
    if last_used is None or (now - last_used).total_seconds() >= 60:
        key_row.last_used_at = now
        iam_db.commit()

    perms = frozenset(key_row.permissions or [])
    return Principal(
        kind="service",
        user_id=None,
        username=f"svc:{key_row.name}",
        display_name=key_row.name,
        roles=frozenset(),
        permissions=perms,
        own_permissions=frozenset(),
        session_id=None,
        sandbox=None,
        must_change_password=False,
        ip_address=ip,
    )


def _authenticate_session(
    raw_token: str,
    request: Request,
    iam_db: Session,
) -> Principal:
    sess_repo = SessionRepository(iam_db)
    sess: Optional[UserSession] = sess_repo.get_by_token_hash(hash_token(raw_token))
    now = datetime.now(timezone.utc)

    if sess is None or sess.revoked_at is not None:
        raise AuthenticationError("Not authenticated")

    if now >= as_utc(sess.expires_at):
        raise AuthenticationError("Session expired")

    idle_deadline = as_utc(sess.last_seen_at) + timedelta(minutes=settings.session_idle_ttl_minutes)
    if now >= idle_deadline:
        raise AuthenticationError("Session idle timeout")

    user: Optional[User] = iam_db.query(User).filter(User.id == sess.user_id).first()
    if user is None or not user.is_active:
        raise AuthenticationError("User account is inactive")

    if user.account_expires_at is not None and now >= as_utc(user.account_expires_at):
        raise AuthenticationError("User account has expired")

    # CSRF check for cookie-authenticated unsafe methods
    if request.method in _UNSAFE_METHODS:
        _check_origin_host(request)
        header_csrf = request.headers.get("x-csrf-token") or ""
        if not header_csrf or not hmac.compare_digest(header_csrf, sess.csrf_token):
            raise PermissionDeniedError("Invalid or missing CSRF token.", code="csrf_failed")

    # Sliding idle window update (at most once per 60s)
    if (now - as_utc(sess.last_seen_at)).total_seconds() >= 60:
        sess.last_seen_at = now
        iam_db.commit()

    role_names = frozenset(user.role_names)
    perms, own_perms = resolve_role_permissions(role_names)
    ip = _client_ip(request)

    if user.must_change_password and request.url.path not in _PASSWORD_CHANGE_EXEMPT_PATHS:
        raise PermissionDeniedError(
            "Password change required before accessing this resource.",
            code="password_change_required",
        )

    sandbox_ref: Optional[SandboxRef] = None
    if Role.VISITOR.value in role_names:
        is_auth_route = request.url.path.startswith(f"{settings.api_v1_prefix}/auth")
        sb_service = SandboxService(iam_db)
        if not is_auth_route:
            allowed, retry_after = visitor_rate_limiter.check_and_record(f"vis:{user.id}")
            if not allowed:
                raise RateLimitError("Visitor request rate limit exceeded.", retry_after=retry_after)
            sb = sb_service.get_or_create_active_for_user(user)
            if request.method == "POST" and is_postgres():
                with engine.connect() as conn:
                    enforce_sandbox_row_quota(conn, sb.schema_name)
        else:
            sb = SandboxRepository(iam_db).get_active_for_user(user.id)
            if sb is not None and sb_service.is_expired(sb, now=now):
                sb_service.drop_sandbox(sb, reason_status="EXPIRED")
                sb = None

        if sb is not None:
            sandbox_ref = SandboxRef(
                id=sb.id,
                schema_name=sb.schema_name,
                expires_at=sb.expires_at,
                idle_expires_at=sb.idle_expires_at,
                source_snapshot_at=sb.source_snapshot_at,
                source=sb.source,
            )

    return Principal(
        kind="user",
        user_id=user.id,
        username=user.username,
        display_name=user.display_name,
        roles=role_names,
        permissions=perms,
        own_permissions=own_perms,
        session_id=sess.id,
        sandbox=sandbox_ref,
        must_change_password=user.must_change_password,
        ip_address=ip,
    )


def get_principal(
    request: Request,
    iam_db: Session = Depends(get_iam_db),
) -> Principal:
    """Resolve authenticated Principal from cookie session OR Bearer API key."""
    cached = getattr(request.state, "principal", None)
    if cached is not None:
        return cached

    auth_header = request.headers.get("authorization") or ""
    session_cookie = request.cookies.get(settings.session_cookie_name)

    has_bearer = auth_header.lower().startswith("bearer ")
    if has_bearer and session_cookie:
        # Spec §7.4: API-key requests must not also carry a session cookie
        raise AuthenticationError("Cannot send both a Bearer API key and a session cookie")

    if has_bearer:
        raw_key = auth_header[7:].strip()
        if not raw_key:
            raise AuthenticationError("Not authenticated")
        principal = _authenticate_api_key(raw_key, request, iam_db)
    elif session_cookie:
        principal = _authenticate_session(session_cookie, request, iam_db)
    else:
        raise AuthenticationError("Not authenticated")

    request.state.principal = principal
    set_current_principal(principal)
    return principal


def require(*perms: str, any_of: bool = False) -> Callable[..., Principal]:
    """FastAPI dependency enforcing that the authenticated Principal holds `perms`."""

    def _dependency(
        request: Request,
        principal: Principal = Depends(get_principal),
    ) -> Principal:
        if any_of:
            ok = any(principal.has_perm(p) for p in perms)
        else:
            ok = all(principal.has_perm(p) for p in perms)

        if not ok:
            missing = [p for p in perms if not principal.has_perm(p)]
            log_security_event(
                TransactionAction.PERMISSION_DENIED,
                "Route",
                None,
                {
                    "path": request.url.path,
                    "method": request.method,
                    "required": list(perms),
                    "missing": missing,
                },
                actor=principal,
            )
            label = " or ".join(perms) if any_of else ", ".join(missing)
            raise PermissionDeniedError(f"Missing permission: {label}", code="forbidden")
        return principal

    _dependency._rbac_policy = ("require", perms, any_of)
    return _dependency


def authenticated_only(principal: Principal = Depends(get_principal)) -> Principal:
    """Marker dependency for routes requiring login without a specific catalog permission."""
    return principal


authenticated_only._rbac_policy = ("authenticated", (), False)


def public_route() -> None:
    """Marker dependency for explicitly public `/api/v1` routes (e.g. POST /auth/login)."""
    return None


public_route._rbac_policy = ("public", (), False)


def _iter_dependants(dependant) -> Iterable:
    yield dependant
    for sub in getattr(dependant, "dependencies", ()) or ():
        yield from _iter_dependants(sub)


def verify_route_security(app: FastAPI) -> list[str]:
    """
    Deny-by-default guard (spec section 8.2).
    Walks every `/api/v1` route; raises RuntimeError if any route lacks an
    explicit `require(...)`, `authenticated_only`, or `public_route` marker.
    """
    unprotected: list[str] = []
    prefix = settings.api_v1_prefix
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        if not route.path.startswith(prefix):
            continue
        has_marker = any(
            getattr(dep.call, "_rbac_policy", None) is not None
            for dep in _iter_dependants(route.dependant)
        )
        if not has_marker:
            methods = ",".join(sorted(route.methods or []))
            unprotected.append(f"{methods} {route.path}")
    if unprotected:
        raise RuntimeError(
            "Unprotected /api/v1 routes detected (deny-by-default guard): "
            + ", ".join(unprotected)
        )
    return []
