"""
Generates the Role x Permission markdown matrix from `app/shared/security/policy.py`
and writes/verifies `docs/RBAC_MATRIX.md`.

Usage:
    python -m scripts.generate_rbac_docs          # print markdown table
    python -m scripts.generate_rbac_docs --write  # write docs/RBAC_MATRIX.md
    python -m scripts.generate_rbac_docs --check  # exit non-zero if docs/RBAC_MATRIX.md drifted
"""

import argparse
from pathlib import Path
import sys

from app.shared.security.policy import (
    PERMISSIONS,
    ROLE_GRANTS,
    Role,
    VISITOR_EXCLUDED_PERMISSIONS,
)

COLUMNS: list[tuple[str, Role]] = [
    ("ADM", Role.ADMIN),
    ("MGR", Role.PURCHASE_MANAGER),
    ("OFF", Role.PURCHASE_OFFICER),
    ("WH", Role.WAREHOUSE),
    ("QCI", Role.QC_INSPECTOR),
    ("QCS", Role.QC_SUPERVISOR),
    ("REQ", Role.REQUESTER),
    ("ME", Role.MAINTENANCE_ENGINEER),
    ("MS", Role.MAINTENANCE_SUPERVISOR),
    ("VIS", Role.VISITOR),
]


def render_matrix_rows() -> list[str]:
    lines = [
        "| Permission | ADM | MGR | OFF | WH | QCI | QCS | REQ | ME | MS | VIS | VIS excl. |",
        "|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|",
    ]
    for perm in PERMISSIONS:
        cells = []
        for _, role in COLUMNS:
            grant = ROLE_GRANTS.get(role, {}).get(perm)
            if grant == "full":
                cells.append("✓")
            elif grant == "own":
                cells.append("own")
            else:
                cells.append("")
        excl = "✗" if perm in VISITOR_EXCLUDED_PERMISSIONS else ""
        cells.append(excl)
        formatted = " | ".join(cells)
        row = f"| {perm} | {formatted} |".replace("  ", " ")
        lines.append(row)
    return lines


def render_document() -> str:
    header = [
        "# RBAC Role × Permission Matrix",
        "",
        f"Generated from `backend/app/shared/security/policy.py` ({len(COLUMNS)} roles, {len(PERMISSIONS)} permissions).",
        "",
        "Columns: `ADM` = ADMIN, `MGR` = PURCHASE_MANAGER, `OFF` = PURCHASE_OFFICER, `WH` = WAREHOUSE, "
        "`QCI` = QC_INSPECTOR, `QCS` = QC_SUPERVISOR, `REQ` = REQUESTER, `ME` = MAINTENANCE_ENGINEER, "
        "`MS` = MAINTENANCE_SUPERVISOR, `VIS` = VISITOR.",
        "",
    ]
    return "\n".join(header + render_matrix_rows()) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate or check RBAC matrix markdown from policy.py")
    parser.add_argument("--check", action="store_true", help="Verify docs/RBAC_MATRIX.md matches policy.py")
    parser.add_argument("--write", action="store_true", help="Write docs/RBAC_MATRIX.md")
    args = parser.parse_args(argv)

    generated = "\n".join(render_matrix_rows())
    doc_path = Path(__file__).resolve().parents[2] / "docs" / "RBAC_MATRIX.md"

    if args.write:
        doc_path.write_text(render_document(), encoding="utf-8")
        print(f"Wrote {doc_path}")
        return 0

    if not args.check:
        print(generated)
        return 0

    if not doc_path.exists():
        print(f"Missing RBAC matrix doc: {doc_path}", file=sys.stderr)
        return 1

    text = doc_path.read_text(encoding="utf-8")
    normalized_doc = "\n".join(line.strip() for line in text.splitlines())
    for line in generated.splitlines():
        if line not in normalized_doc:
            print(f"Drift detected in {doc_path} for line:\n  {line}", file=sys.stderr)
            return 1
    print("OK: docs/RBAC_MATRIX.md role x permission matrix matches policy.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
