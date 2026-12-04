import os

# Ensure unit/API tests run in SQLite mode (and never attempt to connect to local Postgres).
os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.db.connection import Base
from app.db import model_registry  # noqa: F401  (registers all models on Base.metadata)
from app.shared.transaction_logger import set_audit_session_factory

settings.database_url = "sqlite:///:memory:"


@pytest.fixture()
def db_session():
    """
    Fresh in-memory SQLite database per test. Good enough for exercising the
    repository/service layers without needing a running Postgres instance.
    """
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    ).execution_options(schema_translate_map={"iam": None})
    Base.metadata.create_all(engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    set_audit_session_factory(TestingSessionLocal)
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        set_audit_session_factory(None)
        session.close()
        Base.metadata.drop_all(engine)
