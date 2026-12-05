"""record Spec P3 role/permission catalog expansion

Revision ID: p3_04_iam_permissions
Revises: p3_03_insights
Create Date: 2026-12-05 06:34:00.000000

"""
from typing import Sequence, Union


revision: str = 'p3_04_iam_permissions'
down_revision: Union[str, None] = 'p3_03_insights'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Roles (MAINTENANCE_ENGINEER, MAINTENANCE_SUPERVISOR) and permissions
    # (qcai:*, machine:*, maint:*, insight:*) are code-defined in
    # app/shared/security/policy.py; iam.user_roles stores role names as String(50).
    pass


def downgrade() -> None:
    pass
