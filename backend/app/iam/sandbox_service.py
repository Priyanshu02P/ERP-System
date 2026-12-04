import logging
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import Column, Enum as SAEnum, MetaData, Table, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import settings
from app.db.connection import (
    Base,
    engine,
    is_postgres,
    is_visitor_feature_enabled,
    set_visitor_feature_enabled,
)
from app.iam.models import Sandbox, User
from app.iam.repository import SandboxRepository
from app.platform.seed.service import seed_synthetic_data
from app.shared.exceptions import ConflictError, NotFoundError, SandboxUnavailableError
from app.shared.transaction_logger import TransactionAction, log_security_event

logger = logging.getLogger(__name__)

_VALID_SCHEMA_RE = re.compile(r"^vis_[0-9a-f]{16}$")


def as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _validate_schema_name(schema_name: str) -> None:
    if not _VALID_SCHEMA_RE.match(schema_name):
        raise SandboxUnavailableError("Invalid visitor schema identifier.")


def _clone_business_metadata(target_schema: str) -> MetaData:
    """
    Build a MetaData containing every business table (table.schema is None)
    targeted at `target_schema`, while keeping native PostgreSQL Enum types
    bound to `public` with `create_type=False` so enums are reused, not duplicated.
    """
    cloned = MetaData(schema=target_schema)
    for orig_table in Base.metadata.sorted_tables:
        if orig_table.schema is not None:
            continue
        new_table = orig_table.to_metadata(cloned, schema=target_schema)
        for col in new_table.columns:
            if isinstance(col.type, SAEnum):
                col.type = col.type.copy()
                col.type.schema = "public"
                col.type.create_type = False
    return cloned


def verify_visitor_db_grants() -> bool:
    """
    Startup self-check (spec section 9.5 Layer 4).
    Verifies on PostgreSQL that `erp_visitor` has NO write privileges on `public`
    and NO privileges on `iam`. Disables visitor feature if unsafe.
    """
    if not is_postgres():
        set_visitor_feature_enabled(False)
        return False

    if not settings.visitor_database_url:
        logger.warning("VISITOR_DATABASE_URL is not set; visitor sandboxes are disabled.")
        set_visitor_feature_enabled(False)
        return False

    try:
        with engine.connect() as conn:
            role_exists = conn.execute(
                text("SELECT 1 FROM pg_roles WHERE rolname = 'erp_visitor'")
            ).scalar()
            if not role_exists:
                logger.warning("Database role 'erp_visitor' does not exist; visitor sandboxes disabled.")
                set_visitor_feature_enabled(False)
                return False

            # Check for any write privilege on public tables
            public_writes = conn.execute(
                text(
                    """
                    SELECT table_name, privilege_type
                    FROM information_schema.role_table_grants
                    WHERE grantee = 'erp_visitor'
                      AND table_schema = 'public'
                      AND privilege_type IN ('INSERT', 'UPDATE', 'DELETE', 'TRUNCATE', 'REFERENCES', 'TRIGGER')
                    """
                )
            ).fetchall()
            if public_writes:
                logger.error(
                    "SECURITY: erp_visitor has write privileges on public tables %s; disabling Visitor mode.",
                    public_writes,
                )
                set_visitor_feature_enabled(False)
                return False

            # Check for any privilege on iam schema or iam tables
            iam_table_privs = conn.execute(
                text(
                    """
                    SELECT table_name, privilege_type
                    FROM information_schema.role_table_grants
                    WHERE grantee = 'erp_visitor'
                      AND table_schema = 'iam'
                    """
                )
            ).fetchall()
            iam_schema_priv = conn.execute(
                text("SELECT has_schema_privilege('erp_visitor', 'iam', 'USAGE')")
            ).scalar()
            if iam_table_privs or iam_schema_priv:
                logger.error(
                    "SECURITY: erp_visitor has privileges on iam schema/tables; disabling Visitor mode."
                )
                set_visitor_feature_enabled(False)
                return False

        set_visitor_feature_enabled(True)
        return True
    except Exception as exc:
        logger.warning("Could not verify erp_visitor grants (%s); disabling Visitor mode.", exc)
        set_visitor_feature_enabled(False)
        return False


class SandboxService:
    def __init__(self, iam_db: Session):
        self.db = iam_db
        self.repo = SandboxRepository(iam_db)

    @staticmethod
    def _drop_pg_schema(schema_name: str) -> None:
        _validate_schema_name(schema_name)
        if not is_postgres():
            return
        with engine.begin() as conn:
            conn.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE')

    def is_expired(self, sandbox: Sandbox, now: Optional[datetime] = None) -> bool:
        now = now or datetime.now(timezone.utc)
        if sandbox.status != "ACTIVE":
            return True
        if now >= as_utc(sandbox.expires_at):
            return True
        if now >= as_utc(sandbox.idle_expires_at):
            return True
        return False

    def touch_activity(self, sandbox: Sandbox) -> Sandbox:
        now = datetime.now(timezone.utc)
        last = as_utc(sandbox.last_activity_at)
        # Throttle idle-TTL DB writes to at most once every 30s
        if last is None or (now - last).total_seconds() >= 30:
            sandbox.last_activity_at = now
            sandbox.idle_expires_at = min(
                as_utc(sandbox.expires_at),
                now + timedelta(minutes=settings.visitor_sandbox_idle_ttl_minutes),
            )
            self.db.commit()
            self.db.refresh(sandbox)
        return sandbox

    def drop_sandbox(self, sandbox: Sandbox, reason_status: str = "DROPPED") -> Sandbox:
        if sandbox.status in {"DROPPED", "EXPIRED"} and sandbox.dropped_at is not None:
            return sandbox
        try:
            self._drop_pg_schema(sandbox.schema_name)
        except Exception as exc:
            logger.warning("Failed to drop schema %s: %s", sandbox.schema_name, exc)
        sandbox.status = reason_status
        sandbox.dropped_at = datetime.now(timezone.utc)
        self.db.commit()
        self.db.refresh(sandbox)
        log_security_event(
            TransactionAction.SANDBOX_DROP,
            "Sandbox",
            sandbox.id,
            {"schema_name": sandbox.schema_name, "status": reason_status, "user_id": sandbox.user_id},
        )
        return sandbox

    def drop_for_user(self, user_id: int, reason_status: str = "DROPPED") -> None:
        active = self.repo.get_active_for_user(user_id)
        if active is not None:
            self.drop_sandbox(active, reason_status=reason_status)

    def sweep_expired(self) -> dict[str, int]:
        """Drop expired/inactive-owner sandboxes and any orphaned `vis_*` Postgres schemas."""
        now = datetime.now(timezone.utc)
        dropped_rows = 0
        for sb in self.repo.list_active():
            owner = self.db.query(User).filter(User.id == sb.user_id).first()
            owner_invalid = (
                owner is None
                or not owner.is_active
                or (owner.account_expires_at is not None and now >= as_utc(owner.account_expires_at))
            )
            if owner_invalid:
                self.drop_sandbox(sb, reason_status="DROPPED")
                dropped_rows += 1
            elif now >= as_utc(sb.expires_at) or now >= as_utc(sb.idle_expires_at):
                self.drop_sandbox(sb, reason_status="EXPIRED")
                dropped_rows += 1

        dropped_orphans = 0
        if is_postgres():
            active_schemas = {sb.schema_name for sb in self.repo.list_active()}
            with engine.begin() as conn:
                rows = conn.execute(
                    text(
                        "SELECT schema_name FROM information_schema.schemata "
                        "WHERE schema_name LIKE 'vis\\_%' ESCAPE '\\'"
                    )
                ).fetchall()
                for (schema_name,) in rows:
                    if _VALID_SCHEMA_RE.match(schema_name) and schema_name not in active_schemas:
                        conn.exec_driver_sql(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE')
                        dropped_orphans += 1

        return {"dropped_sandboxes": dropped_rows, "dropped_orphan_schemas": dropped_orphans}

    def get_or_create_active_for_user(self, user: User) -> Sandbox:
        now = datetime.now(timezone.utc)
        active = self.repo.get_active_for_user(user.id)
        if active is not None:
            if not self.is_expired(active, now=now):
                return self.touch_activity(active)
            # Expired sandbox found: drop and tell caller via 410 so UI prompts "Start new sandbox"
            self.drop_sandbox(active, reason_status="EXPIRED")
            from app.shared.exceptions import SandboxExpiredError
            raise SandboxExpiredError("Your sandbox session has expired. Start a new sandbox to continue.")

        return self.create_sandbox(user)

    def create_sandbox(self, user: User) -> Sandbox:
        self.sweep_expired()
        if not is_visitor_feature_enabled():
            raise SandboxUnavailableError("Visitor sandbox feature is not available in this environment.")

        if self.repo.count_active() >= settings.visitor_max_concurrent:
            raise SandboxUnavailableError("Maximum concurrent visitor sandboxes reached. Please try again later.")

        now = datetime.now(timezone.utc)
        schema_name = f"vis_{secrets.token_hex(8)}"
        _validate_schema_name(schema_name)

        source = settings.visitor_sandbox_source
        if source not in {"snapshot", "demo"}:
            source = "snapshot"

        sandbox = Sandbox(
            user_id=user.id,
            schema_name=schema_name,
            status="CREATING",
            source=source,
            created_at=now,
            last_activity_at=now,
            idle_expires_at=now + timedelta(minutes=settings.visitor_sandbox_idle_ttl_minutes),
            expires_at=now + timedelta(hours=settings.visitor_sandbox_hard_cap_hours),
        )
        self.db.add(sandbox)
        self.db.commit()
        self.db.refresh(sandbox)

        try:
            self._provision_pg_schema(schema_name, source=source)
            sandbox.status = "ACTIVE"
            sandbox.source_snapshot_at = datetime.now(timezone.utc)
            self.db.commit()
            self.db.refresh(sandbox)
            log_security_event(
                TransactionAction.SANDBOX_CREATE,
                "Sandbox",
                sandbox.id,
                {"schema_name": schema_name, "source": source, "user_id": user.id},
            )
            return sandbox
        except Exception as exc:
            logger.exception("Failed to provision visitor sandbox %s: %s", schema_name, exc)
            try:
                self._drop_pg_schema(schema_name)
            except Exception:
                pass
            sandbox.status = "FAILED"
            sandbox.dropped_at = datetime.now(timezone.utc)
            self.db.commit()
            raise SandboxUnavailableError("Failed to create visitor sandbox.") from exc

    def reset_sandbox(self, user: User) -> Sandbox:
        active = self.repo.get_active_for_user(user.id)
        if active is not None:
            self.drop_sandbox(active, reason_status="DROPPED")
        sb = self.create_sandbox(user)
        log_security_event(
            TransactionAction.SANDBOX_RESET,
            "Sandbox",
            sb.id,
            {"schema_name": sb.schema_name, "user_id": user.id},
        )
        return sb

    def purge_sandbox_by_id(self, sandbox_id: int) -> Sandbox:
        sb = self.repo.get(sandbox_id)
        if sb is None:
            raise NotFoundError(f"Sandbox with id={sandbox_id} not found")
        return self.drop_sandbox(sb, reason_status="DROPPED")

    def list_sandboxes(self, limit: int = 100) -> list[Sandbox]:
        return self.db.query(Sandbox).order_by(Sandbox.id.desc()).limit(limit).all()

    def _provision_pg_schema(self, schema_name: str, source: str) -> None:
        _validate_schema_name(schema_name)
        cloned_meta = _clone_business_metadata(schema_name)
        business_tables = [t for t in Base.metadata.sorted_tables if t.schema is None]

        # 1. Create schema & business tables
        with engine.begin() as conn:
            conn.exec_driver_sql(f'CREATE SCHEMA "{schema_name}"')
            cloned_meta.create_all(conn)

        # 2. Populate either from REPEATABLE READ snapshot of public or demo seed
        if source == "snapshot":
            snap_conn = engine.connect().execution_options(isolation_level="REPEATABLE READ")
            try:
                with snap_conn.begin():
                    for t in business_tables:
                        col_list = ", ".join(f'"{c.name}"' for c in t.columns)
                        snap_conn.exec_driver_sql(
                            f'INSERT INTO "{schema_name}"."{t.name}" ({col_list}) '
                            f'SELECT {col_list} FROM public."{t.name}"'
                        )
            finally:
                snap_conn.close()
        else:
            # Demo mode: run seed_synthetic_data inside the new schema
            LocalSession = sessionmaker(autocommit=False, autoflush=False, bind=engine)
            sess = LocalSession()
            try:
                sess.execute(text(f'SET search_path TO "{schema_name}", public'))
                seed_synthetic_data(sess, clean=False)
            finally:
                sess.close()

        # 3. Resync serial sequences & grant privileges to erp_visitor
        with engine.begin() as conn:
            for t in business_tables:
                if "id" in t.c:
                    conn.exec_driver_sql(
                        f"SELECT setval("
                        f"pg_get_serial_sequence('\"{schema_name}\".\"{t.name}\"', 'id'), "
                        f"COALESCE((SELECT MAX(id) FROM \"{schema_name}\".\"{t.name}\"), 1), "
                        f"(SELECT MAX(id) IS NOT NULL FROM \"{schema_name}\".\"{t.name}\")"
                        f")"
                    )
            conn.exec_driver_sql(f'GRANT USAGE ON SCHEMA "{schema_name}" TO erp_visitor')
            conn.exec_driver_sql(f'GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA "{schema_name}" TO erp_visitor')
            conn.exec_driver_sql(f'GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA "{schema_name}" TO erp_visitor')


def enforce_sandbox_row_quota(db: Session, schema_name: str) -> None:
    """Check total rows in visitor sandbox schema against configured quota."""
    if not is_postgres():
        return
    _validate_schema_name(schema_name)
    total = db.execute(
        text(
            """
            SELECT COALESCE(SUM(n_live_tup), 0)
            FROM pg_stat_user_tables
            WHERE schemaname = :schema_name
            """
        ),
        {"schema_name": schema_name},
    ).scalar() or 0
    if int(total) >= settings.visitor_sandbox_row_quota:
        raise ConflictError(
            f"Sandbox row quota ({settings.visitor_sandbox_row_quota}) exceeded.",
            code="sandbox_quota_exceeded",
        )
