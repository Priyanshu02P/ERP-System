"""
Admin bootstrap CLI and startup convenience hook (spec section 7.6).

Usage:
    python -m app.iam.bootstrap create-admin --username admin
"""

import argparse
import getpass
import logging
import sys

from sqlalchemy.orm import Session

from app.config import settings
from app.db.connection import Base, SessionLocal, engine, is_postgres
from app.db import model_registry  # noqa: F401
from app.iam.models import User
from app.iam.service import UserAdminService
from app.shared.exceptions import ServiceError
from app.shared.security.policy import Role

logger = logging.getLogger(__name__)


def ensure_iam_schema() -> None:
    if is_postgres():
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE SCHEMA IF NOT EXISTS iam")


def bootstrap_admin_if_empty(db: Session) -> bool:
    """
    Compose convenience: if iam.users is empty at startup and
    BOOTSTRAP_ADMIN_USERNAME / BOOTSTRAP_ADMIN_PASSWORD are set, create that
    Admin once with `must_change_password=True`.
    """
    if db.query(User).first() is not None:
        return False

    username = settings.bootstrap_admin_username
    password = settings.bootstrap_admin_password
    if username and password:
        svc = UserAdminService(db)
        svc.create_user(
            username=username,
            display_name=username,
            password=password,
            roles=[Role.ADMIN.value],
            must_change_password=True,
        )
        logger.warning(
            "Bootstrapped initial ADMIN user '%s' with must_change_password=true.",
            username,
        )
        return True

    logger.warning(
        "No users exist in iam.users. Run `python -m app.iam.bootstrap create-admin --username <name>` "
        "to create the first administrator."
    )
    return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="ERP IAM bootstrap utility")
    sub = parser.add_subparsers(dest="command", required=True)

    create_cmd = sub.add_parser("create-admin", help="Create an administrator user")
    create_cmd.add_argument("--username", required=True, help="Admin username (lowercase a-z0-9._-)")
    create_cmd.add_argument("--display-name", default=None, help="Display name (defaults to username)")
    create_cmd.add_argument("--password", default=None, help="Password (omit to prompt interactively)")

    args = parser.parse_args(argv)
    ensure_iam_schema()
    Base.metadata.create_all(bind=engine)

    if args.command == "create-admin":
        password = args.password
        if not password:
            pw1 = getpass.getpass("Password (min 12 chars): ")
            pw2 = getpass.getpass("Confirm password: ")
            if pw1 != pw2:
                print("Error: passwords do not match.", file=sys.stderr)
                return 1
            password = pw1

        db = SessionLocal()
        try:
            user = UserAdminService(db).create_user(
                username=args.username,
                display_name=args.display_name or args.username,
                password=password,
                roles=[Role.ADMIN.value],
                must_change_password=False,
            )
            print(f"Created ADMIN user '{user.username}' (id={user.id}).")
            return 0
        except ServiceError as exc:
            print(f"Error: {exc.message}", file=sys.stderr)
            return 1
        finally:
            db.close()

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
