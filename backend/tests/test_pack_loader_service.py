import json
from pathlib import Path

import pytest

from app.analytics.loader.service import (
    PackLoaderService,
    build_procurement_demo,
    build_weld_predictions,
    seed_p3_scenario,
)
from app.analytics.model_registry.models import MlModelRun
from app.shared.exceptions import ValidationError


def test_loader_dry_run_idempotency_and_bad_jsonl(db_session, tmp_path):
    # Prepare a minimal valid pack in tmp_path
    img_dir = tmp_path / "weld" / "images"
    img_dir.mkdir(parents=True)
    (img_dir / "img1.png").write_bytes(b"fake-png-1")
    (tmp_path / "weld" / "predictions.jsonl").write_text(
        json.dumps(
            {
                "image": "images/img1.png",
                "verdict": "PASS",
                "p_notok": 0.10,
                "verdict_confidence": 0.90,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (tmp_path / "pack.json").write_text(
        json.dumps(
            {
                "pack_version": "1",
                "created": "2026-12-05",
                "runs": [
                    {
                        "model": "qa-weld",
                        "run_id": "test-run-1",
                        "run_date": "2026-12-05",
                        "data_through": None,
                        "is_simulated": True,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    svc = PackLoaderService(db_session)
    dry = svc.load_pack(tmp_path, dry_run=True)
    assert dry.results[0].status == "dry_run"
    assert db_session.query(MlModelRun).count() == 0

    first = svc.load_pack(tmp_path)
    assert first.results[0].status == "loaded"
    assert first.results[0].rows_loaded == 1
    assert db_session.query(MlModelRun).count() == 1

    # Idempotent re-run
    second = svc.load_pack(tmp_path)
    assert second.results[0].status == "skipped_idempotent"
    assert db_session.query(MlModelRun).count() == 1


def test_loader_rejects_malformed_jsonl_with_line_numbers(db_session, tmp_path):
    (tmp_path / "weld" / "images").mkdir(parents=True)
    (tmp_path / "weld" / "images" / "a.png").write_bytes(b"png")
    (tmp_path / "weld" / "predictions.jsonl").write_text(
        json.dumps({"image": "images/a.png", "verdict": "PASS", "p_notok": 0.1, "verdict_confidence": 0.9})
        + "\n{broken json\n"
        + json.dumps({"image": "images/a.png", "verdict": "INVALID", "p_notok": 2.0, "verdict_confidence": 0.9})
        + "\n",
        encoding="utf-8",
    )
    (tmp_path / "pack.json").write_text(
        json.dumps(
            {
                "pack_version": "1",
                "created": "2026-12-05",
                "runs": [{"model": "qa-weld", "run_id": "bad-run", "run_date": "2026-12-05", "is_simulated": True}],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError) as exc:
        PackLoaderService(db_session).load_pack(tmp_path)
    msg = str(exc.value)
    assert "weld/predictions.jsonl:2" in msg
    assert "weld/predictions.jsonl:3" in msg
    assert db_session.query(MlModelRun).count() == 0


def test_loader_rejects_path_traversal(db_session, tmp_path):
    (tmp_path / "weld").mkdir(parents=True)
    (tmp_path / "weld" / "predictions.jsonl").write_text(
        json.dumps(
            {
                "image": "../../etc/passwd",
                "verdict": "REVIEW",
                "p_notok": 0.5,
                "verdict_confidence": 0.5,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (tmp_path / "pack.json").write_text(
        json.dumps(
            {
                "pack_version": "1",
                "created": "2026-12-05",
                "runs": [{"model": "qa-weld", "run_id": "trav-run", "run_date": "2026-12-05", "is_simulated": True}],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):
        PackLoaderService(db_session).load_pack(tmp_path)


def test_build_weld_predictions_and_full_demo_pack(db_session, tmp_path):
    img_dir = tmp_path / "imgs"
    img_dir.mkdir()
    for name in ("w1.png", "w2.png", "w3.png", "w4.png"):
        (img_dir / name).write_bytes(b"png")
    (img_dir / "w1.txt").write_text("0 0.5 0.5 0.2 0.2\n", encoding="utf-8")
    out = build_weld_predictions(img_dir, out_path=tmp_path / "pred.jsonl")
    lines = [json.loads(l) for l in out.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 4
    assert all(row["is_simulated"] is True for row in lines)

    scenario = seed_p3_scenario(db_session)
    assert scenario["grn_number"] is not None
    written = build_procurement_demo(db_session, tmp_path / "proc_out", seed=42)
    assert written["lead_time"].is_file()
    assert written["price_anomalies"].is_file()

    # Load the bundled ml_artifacts pack against the seeded scenario
    repo_pack = Path(__file__).resolve().parents[2] / "ml_artifacts"
    res = PackLoaderService(db_session).load_pack(repo_pack)
    assert len(res.results) == 10
    assert all(r.status == "loaded" for r in res.results)
