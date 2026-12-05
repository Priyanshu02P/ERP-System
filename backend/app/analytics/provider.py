from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Optional, Protocol

from app.config import settings


@dataclass(frozen=True)
class WeldBoxData:
    cls: str
    conf: float
    xyxy_n: List[float]


@dataclass(frozen=True)
class WeldPredictionData:
    image_ref: str
    verdict: str
    p_notok: float
    verdict_confidence: float
    sent_to_human: bool
    s_any: float
    boxes: List[WeldBoxData]
    pipeline: str
    is_simulated: bool = True


@dataclass(frozen=True)
class HealthSnapshotData:
    cycle: int
    rul_pred: float
    rul_spread: float
    p_fail_30: float
    top_sensors: List[str]
    rul_true: Optional[float] = None
    is_simulated: bool = True


class InferenceProvider(Protocol):
    """Protocol seam between ERP services and pre-run replay or live ML serving."""

    def weld_predictions(self, image_refs: List[str]) -> List[WeldPredictionData]: ...

    def machine_snapshot(self, machine_code: str, cycle: int) -> HealthSnapshotData: ...


class ReplayProvider:
    """Reads pre-run outputs from the configured ml_artifacts directory."""

    def __init__(self, artifacts_dir: Optional[Path] = None):
        self.artifacts_dir = Path(artifacts_dir or settings.ml_artifacts_dir).resolve()

    def weld_predictions(self, image_refs: List[str]) -> List[WeldPredictionData]:
        import json

        pred_path = self.artifacts_dir / "weld" / "predictions.jsonl"
        if not pred_path.is_file():
            return []
        wanted = set(image_refs)
        results: List[WeldPredictionData] = []
        with open(pred_path, "r", encoding="utf-8") as f:
            for line in f:
                raw = line.strip()
                if not raw:
                    continue
                row = json.loads(raw)
                if not wanted or row.get("image") in wanted:
                    results.append(
                        WeldPredictionData(
                            image_ref=row["image"],
                            verdict=row["verdict"],
                            p_notok=float(row["p_notok"]),
                            verdict_confidence=float(row["verdict_confidence"]),
                            sent_to_human=bool(row.get("sent_to_human", row["verdict"] == "REVIEW")),
                            s_any=float(row.get("s_any", 0.0)),
                            boxes=[
                                WeldBoxData(cls=b["cls"], conf=float(b["conf"]), xyxy_n=list(b["xyxy_n"]))
                                for b in row.get("boxes", [])
                            ],
                            pipeline=row.get("pipeline", "P2_filt"),
                            is_simulated=bool(row.get("is_simulated", True)),
                        )
                    )
        return results

    def machine_snapshot(self, machine_code: str, cycle: int) -> HealthSnapshotData:
        import csv
        import json

        traj_path = self.artifacts_dir / "maintenance" / "trajectories" / f"{machine_code}.csv"
        if not traj_path.is_file():
            raise FileNotFoundError(f"Trajectory file not found for {machine_code}")
        chosen: Optional[dict[str, Any]] = None
        with open(traj_path, "r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                c = int(row["cycle"])
                if c == cycle:
                    chosen = row
                    break
                if c <= cycle:
                    chosen = row
        if chosen is None:
            raise ValueError(f"No trajectory row at or before cycle {cycle} for {machine_code}")
        return HealthSnapshotData(
            cycle=int(chosen["cycle"]),
            rul_pred=float(chosen["rul_pred"]),
            rul_spread=float(chosen["rul_spread"]),
            p_fail_30=float(chosen["p_fail_30"]),
            top_sensors=json.loads(chosen["top_sensors"]) if chosen.get("top_sensors") else [],
            rul_true=float(chosen["rul_true"]) if chosen.get("rul_true") not in (None, "") else None,
            is_simulated=True,
        )


class LiveProvider:
    """Placeholder for Phase 4 HTTP model serving."""

    def weld_predictions(self, image_refs: List[str]) -> List[WeldPredictionData]:
        raise NotImplementedError("Live inference provider is not configured in Spec P3 (use ML_PROVIDER=replay).")

    def machine_snapshot(self, machine_code: str, cycle: int) -> HealthSnapshotData:
        raise NotImplementedError("Live inference provider is not configured in Spec P3 (use ML_PROVIDER=replay).")


def get_inference_provider(artifacts_dir: Optional[Path] = None) -> InferenceProvider:
    mode = (settings.ml_provider or "replay").strip().lower()
    if mode == "live":
        return LiveProvider()
    return ReplayProvider(artifacts_dir=artifacts_dir)
