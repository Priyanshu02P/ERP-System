import re
from typing import Optional

from fastapi import Request
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from app.config import settings
from app.shared.exceptions import SandboxUnavailableError

_VALID_VISITOR_SCHEMA = re.compile(r"^vis_[0-9a-f]{16}$")


def _build_primary_engine():
    eng = create_engine(settings.database_url, pool_pre_ping=True, future=True)
    if settings.database_url.startswith("sqlite"):
        eng = eng.execution_options(schema_translate_map={"iam": None})
    return eng


def _build_visitor_engine():
    if not settings.visitor_database_url:
        return None
    return create_engine(settings.visitor_database_url, pool_pre_ping=True, future=True)


engine = _build_primary_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)

visitor_engine = _build_visitor_engine()
VisitorSessionLocal = (
    sessionmaker(autocommit=False, autoflush=False, bind=visitor_engine, future=True)
    if visitor_engine is not None
    else None
)

Base = declarative_base()

# Tracks whether startup self-check confirmed erp_visitor role privileges are safe.
_visitor_feature_enabled: bool = True


def is_postgres() -> bool:
    return not settings.database_url.startswith("sqlite")


def set_visitor_feature_enabled(enabled: bool) -> None:
    global _visitor_feature_enabled
    _visitor_feature_enabled = enabled


def is_visitor_feature_enabled() -> bool:
    return _visitor_feature_enabled and is_postgres() and VisitorSessionLocal is not None


def get_iam_db():
    """FastAPI dependency returning a privileged session (never routed to a visitor sandbox)."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _attach_sandbox_search_path(session: Session, schema_name: str) -> None:
    if not _VALID_VISITOR_SCHEMA.match(schema_name):
        raise SandboxUnavailableError("Invalid sandbox schema name.")

    @event.listens_for(session, "after_begin")
    def _route(sess, txn, conn):
        conn.exec_driver_sql(f'SET LOCAL search_path TO "{schema_name}", public')


def get_db(request: Request):
    """
    Principal-aware FastAPI dependency yielding a DB session.
    For VISITOR principals with an active sandbox, routes to `visitor_engine`
    with `SET LOCAL search_path TO "<vis_schema>", public` on every transaction begin.
    """
    principal = getattr(request.state, "principal", None)
    if principal is not None and principal.sandbox is not None:
        if VisitorSessionLocal is None or not _visitor_feature_enabled:
            raise SandboxUnavailableError("Visitor sandbox database role is not configured or disabled.")
        db = VisitorSessionLocal()
        _attach_sandbox_search_path(db, principal.sandbox.schema_name)
    else:
        db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
