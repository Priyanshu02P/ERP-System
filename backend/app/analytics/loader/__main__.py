import argparse
import json
from pathlib import Path
import sys

from app.analytics.loader.service import (
    PackLoaderService,
    build_procurement_demo,
    build_weld_predictions,
    seed_p3_scenario,
)
from app.config import settings
from app.db.connection import Base, SessionLocal, engine
from app.db import model_registry  # noqa: F401
from app.iam.bootstrap import ensure_iam_schema


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analytics pack loader & demo builders")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_load = sub.add_parser("load", help="Validate and load a pre-run ml_artifacts pack")
    p_load.add_argument("--pack", default=settings.ml_artifacts_dir, help="Path to pack directory")
    p_load.add_argument("--only", default=None, help="Load only one model code")
    p_load.add_argument("--dry-run", action="store_true", help="Validate without writing to DB")

    p_weld = sub.add_parser("build-weld-predictions", help="Generate weld predictions.jsonl from images")
    p_weld.add_argument("--images", required=True, help="Directory of weld images")
    p_weld.add_argument("--config", default=None, help="Optional deployment_config.json")
    p_weld.add_argument("--out", default=None, help="Output predictions.jsonl path")
    p_weld.add_argument("--grn-number", default=None)
    p_weld.add_argument("--grn-item-ref", default=None)
    p_weld.add_argument("--seed", type=int, default=42)

    p_proc = sub.add_parser("build-procurement-demo", help="Generate synthetic procurement CSVs")
    p_proc.add_argument("--out", default=settings.ml_artifacts_dir, help="Pack root directory")
    p_proc.add_argument("--seed", type=int, default=42)

    sub.add_parser("seed-scenario", help="Seed Spec P3 preconditions via real ERP services")

    args = parser.parse_args(argv)
    ensure_iam_schema()
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        if args.cmd == "load":
            res = PackLoaderService(db).load_pack(
                args.pack, only=args.only, dry_run=args.dry_run
            )
            print(res.model_dump_json(indent=2))
            return 0
        if args.cmd == "build-weld-predictions":
            out = build_weld_predictions(
                Path(args.images),
                config_path=Path(args.config) if args.config else None,
                out_path=Path(args.out) if args.out else None,
                grn_number=args.grn_number,
                grn_item_ref=args.grn_item_ref,
                seed=args.seed,
            )
            print(f"Wrote {out}")
            return 0
        if args.cmd == "build-procurement-demo":
            written = build_procurement_demo(db, Path(args.out), seed=args.seed)
            print(json.dumps({k: str(v) for k, v in written.items()}, indent=2))
            return 0
        if args.cmd == "seed-scenario":
            res = seed_p3_scenario(db)
            print(json.dumps(res, indent=2))
            return 0
    finally:
        db.close()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
