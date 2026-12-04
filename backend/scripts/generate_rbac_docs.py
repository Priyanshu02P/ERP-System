"""
Generates the Role x Permission markdown matrix from `app/shared/security/policy.py`
and optionally verifies it matches `specs/p1.md` (spec section 6 / 18).

Usage:
    python -m scripts.generate_rbac_docs          # print markdown table
    python -m scripts.generate_rbac_docs --check  # exit non-zero if specs/p1.md drifted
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
    ("VIS", Role.VISITOR),
]


def render_matrix_rows() -> list[str]:
    lines = [
        "| Permission | ADM | MGR | OFF | WH | QCI | QCS | REQ | VIS | VIS excl. |",
        "|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|",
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate or check RBAC matrix markdown from policy.py")
    parser.add_argument("--check", action="store_true", help="Verify specs/p1.md matches policy.py")
    args = parser.parse_args(argv)

    generated = "\n".join(render_matrix_rows())
    if not args.check:
        print(generated)
        return 0

    spec_path = Path(__file__).resolve().parents[2] / "specs" / "p1.md"
    text = spec_path.read_text(encoding="utf-8")
    normalized_spec = "\n".join(line.strip() for line in text.splitlines())
    for line in generated.splitlines():
        if line not in normalized_spec:
            print(f"Drift detected in specs/p1.md for line:\n  {line}", file=sys.stderr)
            return 1
    print("OK: specs/p1.md role x permission matrix matches policy.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
