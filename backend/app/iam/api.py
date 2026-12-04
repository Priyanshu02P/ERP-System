from typing import List

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from app.config import settings
from app.db.connection import get_iam_db
from app.iam.models import Sandbox, User
from app.iam.repository import SandboxRepository
from app.iam.sandbox_service import SandboxService
from app.iam.schemas import (
    ApiKeyCreate,
    ApiKeyCreateResponse,
    ApiKeyRead,
    AuthMeResponse,
    ChangePasswordRequest,
    LoginRequest,
    PasswordResetResponse,
    SandboxInfo,
    SandboxRead,
    SessionRead,
    UserCreate,
    UserRead,
    UserUpdate,
)
from app.iam.service import ApiKeyService, AuthService, UserAdminService
from app.shared.exceptions import PermissionDeniedError
from app.shared.security.dependencies import (
    _client_ip,
    authenticated_only,
    get_principal,
    public_route,
    require,
)
from app.shared.security.policy import Principal, Role

auth_router = APIRouter(prefix="/auth", tags=["Authentication"])
admin_router = APIRouter(prefix="/admin", tags=["IAM Administration"])


def _to_user_read(user: User) -> UserRead:
    return UserRead(
        id=user.id,
        username=user.username,
        display_name=user.display_name,
        is_active=user.is_active,
        must_change_password=user.must_change_password,
        failed_login_count=user.failed_login_count,
        locked_until=user.locked_until,
        account_expires_at=user.account_expires_at,
        roles=user.role_names,
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


def _to_sandbox_info(sb: Sandbox | None) -> SandboxInfo | None:
    if sb is None:
        return None
    return SandboxInfo(
        id=sb.id,
        schema_name=sb.schema_name,
        status=sb.status,
        source=sb.source,
        source_snapshot_at=sb.source_snapshot_at,
        expires_at=sb.expires_at,
        idle_expires_at=sb.idle_expires_at,
    )


@auth_router.post("/login", dependencies=[Depends(public_route)])
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_iam_db),
):
    ip = _client_ip(request)
    ua = request.headers.get("user-agent")
    raw_token, session, user = AuthService(db).login(
        payload.username,
        payload.password,
        ip_address=ip,
        user_agent=ua,
    )
    max_age = (
        settings.admin_session_abs_ttl_hours
        if Role.ADMIN.value in user.role_names
        else settings.session_abs_ttl_hours
    ) * 3600
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_token,
        httponly=True,
        secure=settings.use_secure_cookie,
        samesite="lax",
        path="/",
        max_age=max_age,
    )
    return {
        "user_id": user.id,
        "username": user.username,
        "display_name": user.display_name,
        "roles": user.role_names,
        "must_change_password": user.must_change_password,
        "csrf_token": session.csrf_token,
    }


@auth_router.post("/logout", status_code=204, dependencies=[Depends(authenticated_only)])
def logout(
    response: Response,
    me: Principal = Depends(get_principal),
    db: Session = Depends(get_iam_db),
):
    if me.session_id is not None:
        AuthService(db).logout(me.session_id, actor=me)
    response.delete_cookie(key=settings.session_cookie_name, path="/")


@auth_router.get("/me", response_model=AuthMeResponse, dependencies=[Depends(authenticated_only)])
def me_endpoint(
    me: Principal = Depends(get_principal),
    db: Session = Depends(get_iam_db),
):
    csrf_token = ""
    account_expires_at = None
    sandbox_info = None
    if me.session_id is not None:
        from app.iam.repository import SessionRepository
        sess = SessionRepository(db).get(me.session_id)
        if sess is not None:
            csrf_token = sess.csrf_token
    if me.user_id is not None:
        user = db.query(User).filter(User.id == me.user_id).first()
        if user is not None:
            account_expires_at = user.account_expires_at
        if me.is_visitor:
            sb = SandboxRepository(db).get_active_for_user(me.user_id)
            sandbox_info = _to_sandbox_info(sb)

    return AuthMeResponse(
        user_id=me.user_id or 0,
        username=me.username,
        display_name=me.display_name,
        roles=sorted(me.roles),
        permissions=sorted(me.permissions),
        own_permissions=sorted(me.own_permissions),
        must_change_password=me.must_change_password,
        account_expires_at=account_expires_at,
        csrf_token=csrf_token,
        sandbox=sandbox_info,
    )


@auth_router.post("/change-password", status_code=204, dependencies=[Depends(authenticated_only)])
def change_password(
    payload: ChangePasswordRequest,
    me: Principal = Depends(get_principal),
    db: Session = Depends(get_iam_db),
):
    if me.user_id is None:
        raise PermissionDeniedError("Service principals do not have passwords.")
    AuthService(db).change_password(
        user_id=me.user_id,
        current_password=payload.current_password,
        new_password=payload.new_password,
        current_session_id=me.session_id,
        actor=me,
    )


@auth_router.post("/sandbox/start", response_model=SandboxInfo, dependencies=[Depends(authenticated_only)])
def start_sandbox(
    me: Principal = Depends(get_principal),
    db: Session = Depends(get_iam_db),
):
    if not me.is_visitor or me.user_id is None:
        raise PermissionDeniedError("Only Visitor accounts use sandboxes.")
    user = db.query(User).filter(User.id == me.user_id).first()
    sb = SandboxService(db).get_or_create_active_for_user(user)
    return _to_sandbox_info(sb)


@auth_router.post("/sandbox/reset", response_model=SandboxInfo, dependencies=[Depends(authenticated_only)])
def reset_sandbox(
    me: Principal = Depends(get_principal),
    db: Session = Depends(get_iam_db),
):
    if not me.is_visitor or me.user_id is None:
        raise PermissionDeniedError("Only Visitor accounts use sandboxes.")
    user = db.query(User).filter(User.id == me.user_id).first()
    sb = SandboxService(db).reset_sandbox(user)
    return _to_sandbox_info(sb)


# ---------- Admin: Users ----------

@admin_router.get("/users", response_model=List[UserRead], dependencies=[Depends(require("user:manage"))])
def list_users(db: Session = Depends(get_iam_db)):
    return [_to_user_read(u) for u in UserAdminService(db).list_users()]


@admin_router.post("/users", response_model=UserRead, status_code=201, dependencies=[Depends(require("user:manage"))])
def create_user(
    payload: UserCreate,
    me: Principal = Depends(get_principal),
    db: Session = Depends(get_iam_db),
):
    u = UserAdminService(db).create_user(
        username=payload.username,
        display_name=payload.display_name,
        password=payload.password,
        roles=payload.roles,
        must_change_password=payload.must_change_password,
        account_expires_at=payload.account_expires_at,
        created_by_user_id=me.user_id,
    )
    return _to_user_read(u)


@admin_router.put("/users/{user_id}", response_model=UserRead, dependencies=[Depends(require("user:manage"))])
def update_user(
    user_id: int,
    payload: UserUpdate,
    db: Session = Depends(get_iam_db),
):
    u = UserAdminService(db).update_user(
        user_id,
        display_name=payload.display_name,
        roles=payload.roles,
        account_expires_at=payload.account_expires_at,
    )
    return _to_user_read(u)


@admin_router.post("/users/{user_id}/disable", response_model=UserRead, dependencies=[Depends(require("user:manage"))])
def disable_user(user_id: int, db: Session = Depends(get_iam_db)):
    return _to_user_read(UserAdminService(db).disable_user(user_id))


@admin_router.post("/users/{user_id}/enable", response_model=UserRead, dependencies=[Depends(require("user:manage"))])
def enable_user(user_id: int, db: Session = Depends(get_iam_db)):
    return _to_user_read(UserAdminService(db).enable_user(user_id))


@admin_router.post("/users/{user_id}/unlock", response_model=UserRead, dependencies=[Depends(require("user:manage"))])
def unlock_user(user_id: int, db: Session = Depends(get_iam_db)):
    return _to_user_read(UserAdminService(db).unlock_user(user_id))


@admin_router.post(
    "/users/{user_id}/reset-password",
    response_model=PasswordResetResponse,
    dependencies=[Depends(require("user:manage"))],
)
def reset_user_password(user_id: int, db: Session = Depends(get_iam_db)):
    user, temp_pw = UserAdminService(db).reset_password(user_id)
    return PasswordResetResponse(
        user_id=user.id,
        username=user.username,
        temporary_password=temp_pw,
        must_change_password=user.must_change_password,
    )


# ---------- Admin: Sessions ----------

@admin_router.get("/sessions", response_model=List[SessionRead], dependencies=[Depends(require("session:manage"))])
def list_sessions(db: Session = Depends(get_iam_db)):
    sessions = UserAdminService(db).list_sessions()
    users = {u.id: u.username for u in db.query(User).all()}
    return [
        SessionRead(
            id=s.id,
            user_id=s.user_id,
            username=users.get(s.user_id),
            created_at=s.created_at,
            last_seen_at=s.last_seen_at,
            expires_at=s.expires_at,
            revoked_at=s.revoked_at,
            ip_address=s.ip_address,
            user_agent=s.user_agent,
        )
        for s in sessions
    ]


@admin_router.post(
    "/sessions/{session_id}/revoke",
    response_model=SessionRead,
    dependencies=[Depends(require("session:manage"))],
)
def revoke_session(session_id: int, db: Session = Depends(get_iam_db)):
    s = UserAdminService(db).revoke_session(session_id)
    return SessionRead(
        id=s.id,
        user_id=s.user_id,
        created_at=s.created_at,
        last_seen_at=s.last_seen_at,
        expires_at=s.expires_at,
        revoked_at=s.revoked_at,
        ip_address=s.ip_address,
        user_agent=s.user_agent,
    )


@admin_router.post(
    "/users/{user_id}/revoke-sessions",
    dependencies=[Depends(require("session:manage"))],
)
def revoke_user_sessions(user_id: int, db: Session = Depends(get_iam_db)):
    count = UserAdminService(db).revoke_user_sessions(user_id)
    return {"revoked_count": count}


# ---------- Admin: API Keys ----------

@admin_router.get("/api-keys", response_model=List[ApiKeyRead], dependencies=[Depends(require("apikey:manage"))])
def list_api_keys(db: Session = Depends(get_iam_db)):
    return ApiKeyService(db).list_keys()


@admin_router.post(
    "/api-keys",
    response_model=ApiKeyCreateResponse,
    status_code=201,
    dependencies=[Depends(require("apikey:manage"))],
)
def create_api_key(
    payload: ApiKeyCreate,
    me: Principal = Depends(get_principal),
    db: Session = Depends(get_iam_db),
):
    row, raw_key = ApiKeyService(db).create_key(
        name=payload.name,
        permissions=payload.permissions,
        allowed_ips=payload.allowed_ips,
        expires_at=payload.expires_at,
        created_by_user_id=me.user_id,
    )
    return ApiKeyCreateResponse(
        id=row.id,
        name=row.name,
        key_prefix=row.key_prefix,
        permissions=row.permissions,
        allowed_ips=row.allowed_ips,
        expires_at=row.expires_at,
        revoked_at=row.revoked_at,
        last_used_at=row.last_used_at,
        created_by_user_id=row.created_by_user_id,
        created_at=row.created_at,
        raw_key=raw_key,
    )


@admin_router.post(
    "/api-keys/{key_id}/revoke",
    response_model=ApiKeyRead,
    dependencies=[Depends(require("apikey:manage"))],
)
def revoke_api_key(key_id: int, db: Session = Depends(get_iam_db)):
    return ApiKeyService(db).revoke_key(key_id)


# ---------- Admin: Sandboxes ----------

@admin_router.get("/sandboxes", response_model=List[SandboxRead], dependencies=[Depends(require("sandbox:manage"))])
def list_sandboxes(db: Session = Depends(get_iam_db)):
    rows = SandboxService(db).list_sandboxes()
    users = {u.id: u.username for u in db.query(User).all()}
    return [
        SandboxRead(
            id=sb.id,
            user_id=sb.user_id,
            username=users.get(sb.user_id),
            schema_name=sb.schema_name,
            status=sb.status,
            source=sb.source,
            source_snapshot_at=sb.source_snapshot_at,
            created_at=sb.created_at,
            last_activity_at=sb.last_activity_at,
            idle_expires_at=sb.idle_expires_at,
            expires_at=sb.expires_at,
            dropped_at=sb.dropped_at,
        )
        for sb in rows
    ]


@admin_router.post("/sandboxes/sweep", dependencies=[Depends(require("sandbox:manage"))])
def sweep_sandboxes(db: Session = Depends(get_iam_db)):
    return SandboxService(db).sweep_expired()


@admin_router.delete(
    "/sandboxes/{sandbox_id}",
    response_model=SandboxRead,
    dependencies=[Depends(require("sandbox:manage"))],
)
def purge_sandbox(sandbox_id: int, db: Session = Depends(get_iam_db)):
    sb = SandboxService(db).purge_sandbox_by_id(sandbox_id)
    return SandboxRead(
        id=sb.id,
        user_id=sb.user_id,
        schema_name=sb.schema_name,
        status=sb.status,
        source=sb.source,
        source_snapshot_at=sb.source_snapshot_at,
        created_at=sb.created_at,
        last_activity_at=sb.last_activity_at,
        idle_expires_at=sb.idle_expires_at,
        expires_at=sb.expires_at,
        dropped_at=sb.dropped_at,
    )
