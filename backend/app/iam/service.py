import secrets
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from sqlalchemy.orm import Session

from app.config import settings
from app.iam.models import ApiKey, User, UserRole, UserSession
from app.iam.repository import ApiKeyRepository, SessionRepository, UserRepository
from app.iam.sandbox_service import SandboxService, as_utc
from app.shared.exceptions import (
    AuthenticationError,
    ConflictError,
    NotFoundError,
    RateLimitError,
    ValidationError,
)
from app.shared.security.passwords import (
    dummy_verify,
    generate_csrf_token,
    generate_session_token,
    generate_temp_password,
    hash_password,
    hash_token,
    needs_rehash,
    normalize_and_validate_username,
    validate_password_policy,
    verify_password,
)
from app.shared.security.policy import (
    ALL_PERMISSIONS,
    API_KEY_FORBIDDEN_PERMISSIONS,
    Principal,
    Role,
)
from app.shared.security.rate_limit import SlidingWindowLimiter
from app.shared.transaction_logger import TransactionAction, log_security_event

login_ip_limiter = SlidingWindowLimiter(
    max_requests=settings.login_ip_throttle_per_min,
    window_seconds=60,
)
visitor_rate_limiter = SlidingWindowLimiter(
    max_requests=settings.visitor_rate_limit_per_min,
    window_seconds=60,
)


def _validate_roles(roles: list[str]) -> list[str]:
    cleaned: list[str] = []
    for r in roles:
        try:
            role = Role(r)
        except ValueError as exc:
            raise ValidationError(f"Unknown role: {r}") from exc
        if role.value not in cleaned:
            cleaned.append(role.value)
    if not cleaned:
        raise ValidationError("At least one role is required.")
    if Role.VISITOR.value in cleaned and len(cleaned) > 1:
        raise ValidationError("VISITOR role is exclusive and cannot be combined with other roles.")
    return cleaned


class AuthService:
    def __init__(self, db: Session):
        self.db = db
        self.users = UserRepository(db)
        self.sessions = SessionRepository(db)

    def login(
        self,
        username: str,
        password: str,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> tuple[str, UserSession, User]:
        ip_key = ip_address or "unknown"
        allowed, retry_after = login_ip_limiter.check_and_record(ip_key)
        if not allowed:
            log_security_event(
                TransactionAction.LOGIN_FAILURE,
                "User",
                None,
                {"username": username, "reason": "ip_throttled"},
                ip_address=ip_address,
            )
            raise RateLimitError("Too many login attempts. Please wait and try again.", retry_after=retry_after)

        normalized = (username or "").strip().lower()
        user = self.users.get_by_username(normalized) if normalized else None
        now = datetime.now(timezone.utc)

        if user is None:
            dummy_verify(password)
            log_security_event(
                TransactionAction.LOGIN_FAILURE,
                "User",
                None,
                {"username": normalized, "reason": "unknown_user"},
                ip_address=ip_address,
            )
            raise AuthenticationError("Invalid username or password")

        locked_until = as_utc(user.locked_until)
        if locked_until is not None and now < locked_until:
            dummy_verify(password)
            log_security_event(
                TransactionAction.LOGIN_FAILURE,
                "User",
                user.id,
                {"username": user.username, "reason": "account_locked"},
                ip_address=ip_address,
            )
            raise AuthenticationError("Invalid username or password")

        if not verify_password(user.password_hash, password):
            user.failed_login_count += 1
            if user.failed_login_count >= 5:
                user.lockout_count += 1
                lock_minutes = min(60, 15 * (2 ** (user.lockout_count - 1)))
                user.locked_until = now + timedelta(minutes=lock_minutes)
                user.failed_login_count = 0
            self.db.commit()
            log_security_event(
                TransactionAction.LOGIN_FAILURE,
                "User",
                user.id,
                {"username": user.username, "reason": "bad_password"},
                ip_address=ip_address,
            )
            raise AuthenticationError("Invalid username or password")

        if not user.is_active:
            log_security_event(
                TransactionAction.LOGIN_FAILURE,
                "User",
                user.id,
                {"username": user.username, "reason": "inactive"},
                ip_address=ip_address,
            )
            raise AuthenticationError("Invalid username or password")

        expires_at = as_utc(user.account_expires_at)
        if expires_at is not None and now >= expires_at:
            log_security_event(
                TransactionAction.LOGIN_FAILURE,
                "User",
                user.id,
                {"username": user.username, "reason": "account_expired"},
                ip_address=ip_address,
            )
            raise AuthenticationError("Invalid username or password")

        # Success
        user.failed_login_count = 0
        user.lockout_count = 0
        user.locked_until = None
        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)

        raw_token = generate_session_token()
        abs_hours = (
            settings.admin_session_abs_ttl_hours
            if Role.ADMIN.value in user.role_names
            else settings.session_abs_ttl_hours
        )
        session = UserSession(
            token_hash=hash_token(raw_token),
            csrf_token=generate_csrf_token(),
            user_id=user.id,
            created_at=now,
            last_seen_at=now,
            expires_at=now + timedelta(hours=abs_hours),
            ip_address=ip_address,
            user_agent=(user_agent or "")[:255] or None,
        )
        self.db.add(session)
        self.db.commit()
        self.db.refresh(session)

        if Role.VISITOR.value in user.role_names:
            try:
                SandboxService(self.db).sweep_expired()
            except Exception:
                pass

        log_security_event(
            TransactionAction.LOGIN_SUCCESS,
            "User",
            user.id,
            {"username": user.username, "session_id": session.id},
            actor=Principal(
                kind="user",
                user_id=user.id,
                username=user.username,
                display_name=user.display_name,
                roles=frozenset(user.role_names),
                permissions=frozenset(),
                session_id=session.id,
                ip_address=ip_address,
            ),
            ip_address=ip_address,
        )
        return raw_token, session, user

    def logout(self, session_id: int, actor: Principal) -> None:
        sess = self.sessions.get(session_id)
        if sess is not None and sess.revoked_at is None:
            sess.revoked_at = datetime.now(timezone.utc)
            self.db.commit()
        log_security_event(
            TransactionAction.LOGOUT,
            "UserSession",
            session_id,
            {"username": actor.username},
            actor=actor,
        )

    def change_password(self, user_id: int, current_password: str, new_password: str, current_session_id: Optional[int], actor: Principal) -> None:
        user = self.users.get(user_id)
        if user is None:
            raise NotFoundError(f"User with id={user_id} not found")
        if not verify_password(user.password_hash, current_password):
            raise ValidationError("Current password is incorrect.")
        validate_password_policy(new_password, user.username)
        user.password_hash = hash_password(new_password)
        user.must_change_password = False
        self.db.commit()

        self.sessions.revoke_all_for_user(
            user.id,
            revoked_at=datetime.now(timezone.utc),
            exclude_session_id=current_session_id,
        )
        log_security_event(
            TransactionAction.PASSWORD_CHANGE,
            "User",
            user.id,
            {"username": user.username},
            actor=actor,
        )


class UserAdminService:
    def __init__(self, db: Session):
        self.db = db
        self.users = UserRepository(db)
        self.sessions = SessionRepository(db)

    def _validate_visitor_expiry(self, roles: list[str], account_expires_at: Optional[datetime]) -> Optional[datetime]:
        if Role.VISITOR.value not in roles:
            return account_expires_at
        now = datetime.now(timezone.utc)
        if account_expires_at is None:
            return now + timedelta(days=settings.visitor_account_default_days)
        exp = as_utc(account_expires_at)
        if exp <= now:
            raise ValidationError("Visitor account_expires_at must be in the future.")
        max_exp = now + timedelta(days=settings.visitor_account_max_days)
        if exp > max_exp:
            raise ValidationError(
                f"Visitor account_expires_at cannot exceed {settings.visitor_account_max_days} days."
            )
        return exp

    def _ensure_not_last_admin(self, target_user: User, removing_admin: bool = False) -> None:
        if Role.ADMIN.value not in target_user.role_names or not target_user.is_active:
            return
        if removing_admin and self.users.count_active_admins() <= 1:
            raise ConflictError("Cannot disable or remove ADMIN role from the last active administrator.")

    def list_users(self, skip: int = 0, limit: int = 200) -> List[User]:
        return self.users.paginate(skip=skip, limit=limit)

    def create_user(
        self,
        *,
        username: str,
        display_name: str,
        password: str,
        roles: list[str],
        must_change_password: bool = False,
        account_expires_at: Optional[datetime] = None,
        created_by_user_id: Optional[int] = None,
    ) -> User:
        normalized = normalize_and_validate_username(username)
        if self.users.get_by_username(normalized) is not None:
            raise ConflictError(f"Username '{normalized}' already exists.")
        cleaned_roles = _validate_roles(roles)
        validate_password_policy(password, normalized)
        resolved_expiry = self._validate_visitor_expiry(cleaned_roles, account_expires_at)

        user = User(
            username=normalized,
            display_name=display_name.strip(),
            password_hash=hash_password(password),
            is_active=True,
            must_change_password=must_change_password,
            account_expires_at=resolved_expiry,
            created_by_user_id=created_by_user_id,
        )
        for r in cleaned_roles:
            user.roles.append(UserRole(role=r))
        self.db.add(user)
        self.db.commit()
        self.db.refresh(user)

        log_security_event(
            TransactionAction.USER_CREATE,
            "User",
            user.id,
            {"username": user.username, "roles": cleaned_roles},
        )
        return user

    def update_user(
        self,
        user_id: int,
        *,
        display_name: Optional[str] = None,
        roles: Optional[list[str]] = None,
        account_expires_at: Optional[datetime] = None,
    ) -> User:
        user = self.users.get(user_id)
        if user is None:
            raise NotFoundError(f"User with id={user_id} not found")

        if display_name is not None:
            user.display_name = display_name.strip()

        effective_roles = user.role_names
        if roles is not None:
            cleaned_roles = _validate_roles(roles)
            if Role.ADMIN.value in user.role_names and Role.ADMIN.value not in cleaned_roles:
                self._ensure_not_last_admin(user, removing_admin=True)
            user.roles.clear()
            self.db.flush()
            for r in cleaned_roles:
                user.roles.append(UserRole(role=r))
            effective_roles = cleaned_roles

        if account_expires_at is not None or Role.VISITOR.value in effective_roles:
            target_exp = account_expires_at if account_expires_at is not None else user.account_expires_at
            user.account_expires_at = self._validate_visitor_expiry(effective_roles, target_exp)

        self.db.commit()
        self.db.refresh(user)

        log_security_event(
            TransactionAction.USER_UPDATE,
            "User",
            user.id,
            {"username": user.username, "roles": user.role_names},
        )
        return user

    def disable_user(self, user_id: int) -> User:
        user = self.users.get(user_id)
        if user is None:
            raise NotFoundError(f"User with id={user_id} not found")
        self._ensure_not_last_admin(user, removing_admin=True)
        user.is_active = False
        self.db.commit()
        self.db.refresh(user)
        self.sessions.revoke_all_for_user(user.id, revoked_at=datetime.now(timezone.utc))
        SandboxService(self.db).drop_for_user(user.id, reason_status="DROPPED")
        log_security_event(TransactionAction.USER_DISABLE, "User", user.id, {"username": user.username})
        return user

    def enable_user(self, user_id: int) -> User:
        user = self.users.get(user_id)
        if user is None:
            raise NotFoundError(f"User with id={user_id} not found")
        user.is_active = True
        self.db.commit()
        self.db.refresh(user)
        log_security_event(TransactionAction.USER_ENABLE, "User", user.id, {"username": user.username})
        return user

    def unlock_user(self, user_id: int) -> User:
        user = self.users.get(user_id)
        if user is None:
            raise NotFoundError(f"User with id={user_id} not found")
        user.failed_login_count = 0
        user.lockout_count = 0
        user.locked_until = None
        self.db.commit()
        self.db.refresh(user)
        log_security_event(TransactionAction.USER_UNLOCK, "User", user.id, {"username": user.username})
        return user

    def reset_password(self, user_id: int) -> tuple[User, str]:
        user = self.users.get(user_id)
        if user is None:
            raise NotFoundError(f"User with id={user_id} not found")
        temp_password = generate_temp_password()
        user.password_hash = hash_password(temp_password)
        user.must_change_password = True
        user.failed_login_count = 0
        user.locked_until = None
        self.db.commit()
        self.db.refresh(user)
        self.sessions.revoke_all_for_user(user.id, revoked_at=datetime.now(timezone.utc))
        log_security_event(TransactionAction.PASSWORD_RESET, "User", user.id, {"username": user.username})
        return user, temp_password

    def list_sessions(self) -> List[UserSession]:
        return self.sessions.list_active()

    def revoke_session(self, session_id: int) -> UserSession:
        sess = self.sessions.get(session_id)
        if sess is None:
            raise NotFoundError(f"Session with id={session_id} not found")
        if sess.revoked_at is None:
            sess.revoked_at = datetime.now(timezone.utc)
            self.db.commit()
            self.db.refresh(sess)
        log_security_event(TransactionAction.SESSION_REVOKE, "UserSession", session_id, {"user_id": sess.user_id})
        return sess

    def revoke_user_sessions(self, user_id: int) -> int:
        user = self.users.get(user_id)
        if user is None:
            raise NotFoundError(f"User with id={user_id} not found")
        count = self.sessions.revoke_all_for_user(user_id, revoked_at=datetime.now(timezone.utc))
        log_security_event(TransactionAction.SESSION_REVOKE, "User", user_id, {"count": count})
        return count


class ApiKeyService:
    def __init__(self, db: Session):
        self.db = db
        self.repo = ApiKeyRepository(db)

    def list_keys(self) -> List[ApiKey]:
        return self.db.query(ApiKey).order_by(ApiKey.id.desc()).all()

    def create_key(
        self,
        *,
        name: str,
        permissions: list[str],
        allowed_ips: Optional[list[str]] = None,
        expires_at: Optional[datetime] = None,
        created_by_user_id: Optional[int] = None,
    ) -> tuple[ApiKey, str]:
        cleaned_name = name.strip()
        if self.repo.get_by_name(cleaned_name) is not None:
            raise ConflictError(f"API key named '{cleaned_name}' already exists.")

        unique_perms: list[str] = []
        for p in permissions:
            if p not in ALL_PERMISSIONS:
                raise ValidationError(f"Unknown permission: {p}")
            if p in API_KEY_FORBIDDEN_PERMISSIONS:
                raise ValidationError(f"API keys are not allowed to hold permission '{p}'.")
            if p not in unique_perms:
                unique_perms.append(p)
        if not unique_perms:
            raise ValidationError("At least one permission is required.")

        env_tag = "prod" if settings.is_prod else "dev"
        prefix8 = secrets.token_hex(4)
        secret_part = secrets.token_urlsafe(32)
        raw_key = f"erp_{env_tag}_{prefix8}_{secret_part}"

        row = ApiKey(
            name=cleaned_name,
            key_prefix=f"erp_{env_tag}_{prefix8}",
            key_hash=hash_token(raw_key),
            permissions=unique_perms,
            allowed_ips=allowed_ips,
            expires_at=expires_at,
            created_by_user_id=created_by_user_id,
        )
        self.db.add(row)
        self.db.commit()
        self.db.refresh(row)

        log_security_event(
            TransactionAction.API_KEY_CREATE,
            "ApiKey",
            row.id,
            {"name": row.name, "permissions": unique_perms},
        )
        return row, raw_key

    def revoke_key(self, key_id: int) -> ApiKey:
        row = self.repo.get(key_id)
        if row is None:
            raise NotFoundError(f"API key with id={key_id} not found")
        if row.revoked_at is None:
            row.revoked_at = datetime.now(timezone.utc)
            self.db.commit()
            self.db.refresh(row)
        log_security_event(TransactionAction.API_KEY_REVOKE, "ApiKey", row.id, {"name": row.name})
        return row
