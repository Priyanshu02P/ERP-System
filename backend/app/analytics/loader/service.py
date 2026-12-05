import csv
import hashlib
import json
import random
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from pydantic import ValidationError as PydanticValidationError
from sqlalchemy.orm import Session

from app.analytics.insights.models import (
    MlDemandForecast,
    MlPoRisk,
    MlPriceAnomaly,
    MlReplenishment,
    MlSpendForecast,
    MlSupplierRisk,
)
from app.analytics.loader.schemas import (
    ForecastRowSchema,
    MachineManifestRowSchema,
    PackManifestSchema,
    PackRunEntry,
    PoRiskRowSchema,
    PriceAnomalyRowSchema,
    ReplenishmentRowSchema,
    SpendForecastRowSchema,
    SupplierRiskRowSchema,
    TrajectoryRowSchema,
    WeldPredictionRowSchema,
)
from app.analytics.model_registry.schemas import ModelLoadResult, PackLoadResponse
from app.analytics.model_registry.service import ModelRegistryService
from app.config import settings
from app.maintenance.alert.service import AlertService
from app.maintenance.health.service import HealthService
from app.maintenance.machine.models import Machine, MachineSparePart
from app.maintenance.machine.repository import MachineRepository
from app.master_data.manufacturer.models import Manufacturer
from app.master_data.product.models import Product
from app.master_data.product.repository import ProductRepository
from app.master_data.unit.models import Unit
from app.platform.seed.service import seed_synthetic_data
from app.procurement.purchase_order.models import PurchaseOrder
from app.procurement.purchase_order.schemas import PurchaseOrderCreate, PurchaseOrderItemCreate
from app.procurement.purchase_order.service import PurchaseOrderService
from app.procurement.supplier.models import Supplier
from app.procurement.supplier.repository import SupplierRepository
from app.quality.weld_screening.schemas import WeldBoxSchema, WeldIngestItem, WeldIngestRequest
from app.quality.weld_screening.service import WeldScreeningService
from app.shared.enums import (
    PredictionSource,
    ProductType,
    RiskBand,
    SupplierCategory,
)
from app.shared.exceptions import ValidationError
from app.shared.security.policy import Principal
from app.shared.transaction_logger import TransactionAction, log_transaction
from app.wms.goods_receipt.models import GoodsReceipt
from app.wms.goods_receipt.schemas import GoodsReceiptCreate, GoodsReceiptItemCreate
from app.wms.goods_receipt.service import GoodsReceiptService


def resolve_pack_subpath(root: Path, rel: str) -> Path:
    """Resolve a manifest-referenced path strictly inside `root`."""
    raw = (rel or "").strip().replace("\\", "/")
    if not raw or raw.startswith("/") or (len(raw) >= 2 and raw[1] == ":"):
        raise ValidationError(f"Unsafe path in pack: {rel!r}")
    if ".." in Path(raw).parts:
        raise ValidationError(f"Path traversal rejected in pack: {rel!r}")
    resolved = (root / raw).resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ValidationError(f"Symlink/path escapes pack root: {rel!r}")
    return resolved


class PackLoaderService:
    """Validates and idempotently loads pre-run analytics packs into ERP tables."""

    def __init__(self, db: Session):
        self.db = db
        self.registry = ModelRegistryService(db)

    def load_pack(
        self,
        pack_dir: Optional[str | Path] = None,
        *,
        only: Optional[str] = None,
        dry_run: bool = False,
        actor: Optional[Principal] = None,
    ) -> PackLoadResponse:
        root = Path(pack_dir or settings.ml_artifacts_dir).resolve()
        manifest_path = resolve_pack_subpath(root, "pack.json")
        if not manifest_path.is_file():
            raise ValidationError(f"pack.json not found in {root}")

        manifest_bytes = manifest_path.read_bytes()
        pack_checksum = hashlib.sha256(manifest_bytes).hexdigest()
        try:
            manifest = PackManifestSchema.model_validate_json(manifest_bytes)
        except PydanticValidationError as exc:
            raise ValidationError(f"Invalid pack.json: {exc}") from exc

        self.registry.ensure_catalog()

        results: List[ModelLoadResult] = []
        for entry in manifest.runs:
            if only and entry.model != only:
                continue

            existing = self.registry.find_idempotent_run(entry.model, entry.run_id, pack_checksum)
            if existing is not None:
                results.append(
                    ModelLoadResult(
                        model=entry.model,
                        run_id=entry.run_id,
                        status="skipped_idempotent",
                        rows_loaded=0,
                    )
                )
                continue

            res = self._load_one_model(
                root=root,
                entry=entry,
                pack_checksum=pack_checksum,
                dry_run=dry_run,
                actor=actor,
            )
            results.append(res)

        return PackLoadResponse(
            pack_version=manifest.pack_version,
            pack_checksum=pack_checksum,
            dry_run=dry_run,
            results=results,
        )

    def _load_one_model(
        self,
        *,
        root: Path,
        entry: PackRunEntry,
        pack_checksum: str,
        dry_run: bool,
        actor: Optional[Principal],
    ) -> ModelLoadResult:
        if entry.model == "qa-weld":
            return self._load_weld(root, entry, pack_checksum, dry_run, actor)
        if entry.model == "pm-rul":
            return self._load_maintenance(root, entry, pack_checksum, dry_run, actor)
        if entry.model == "wms-demand":
            return self._load_wms_demand(root, entry, pack_checksum, dry_run, actor)
        if entry.model == "wms-replenish":
            return self._load_wms_replenish(root, entry, pack_checksum, dry_run, actor)
        if entry.model.startswith("proc-"):
            return self._load_procurement_model(root, entry, pack_checksum, dry_run, actor)
        raise ValidationError(f"Unknown model code in pack.json: {entry.model}")

    def _finalize_run(
        self,
        entry: PackRunEntry,
        pack_checksum: str,
        source_uri: str,
        metadata_json: Optional[dict[str, Any]],
        actor: Optional[Principal],
        rows_loaded: int,
    ) -> ModelLoadResult:
        run = self.registry.register_run(
            model_code=entry.model,
            run_id=entry.run_id,
            run_date=entry.run_date,
            data_through=entry.data_through,
            is_simulated=entry.is_simulated,
            prediction_source=PredictionSource.REPLAY,
            source_uri=source_uri,
            pack_checksum=pack_checksum,
            metadata_json=metadata_json,
            actor=actor,
        )
        self.db.commit()
        log_transaction(
            TransactionAction.ML_RUN_LOAD,
            "MlModelRun",
            run.id,
            {
                "model": entry.model,
                "run_id": entry.run_id,
                "pack_checksum": pack_checksum,
                "rows_loaded": rows_loaded,
                "is_simulated": entry.is_simulated,
            },
        )
        return ModelLoadResult(
            model=entry.model,
            run_id=entry.run_id,
            status="loaded",
            rows_loaded=rows_loaded,
        )

    def _load_weld(
        self,
        root: Path,
        entry: PackRunEntry,
        pack_checksum: str,
        dry_run: bool,
        actor: Optional[Principal],
    ) -> ModelLoadResult:
        pred_path = resolve_pack_subpath(root, "weld/predictions.jsonl")
        if not pred_path.is_file():
            raise ValidationError("weld/predictions.jsonl not found")

        cfg_path = resolve_pack_subpath(root, "weld/deployment_config.json")
        cfg_meta: Optional[dict[str, Any]] = None
        policy_hash: Optional[str] = None
        if cfg_path.is_file():
            cfg_bytes = cfg_path.read_bytes()
            cfg_meta = json.loads(cfg_bytes.decode("utf-8"))
            policy_hash = hashlib.sha256(cfg_bytes).hexdigest()[:16]

        parsed_rows: List[WeldPredictionRowSchema] = []
        errors: List[str] = []
        with open(pred_path, "r", encoding="utf-8") as f:
            for line_no, raw in enumerate(f, start=1):
                s = raw.strip()
                if not s:
                    continue
                try:
                    obj = json.loads(s)
                    row = WeldPredictionRowSchema.model_validate(obj)
                    # Verify image path stays inside root (under weld/ or root)
                    img_rel = row.image if row.image.startswith("weld/") else f"weld/{row.image}"
                    resolve_pack_subpath(root, img_rel)
                    parsed_rows.append(row)
                except Exception as exc:
                    errors.append(f"weld/predictions.jsonl:{line_no}: {exc}")

        if errors:
            raise ValidationError("Weld pack validation failed:\n" + "\n".join(errors))
        if not parsed_rows:
            raise ValidationError("weld/predictions.jsonl contains zero rows")

        if dry_run:
            return ModelLoadResult(
                model=entry.model,
                run_id=entry.run_id,
                status="dry_run",
                rows_loaded=len(parsed_rows),
            )

        self.registry.register_run(
            model_code=entry.model,
            run_id=entry.run_id,
            run_date=entry.run_date,
            data_through=entry.data_through,
            is_simulated=entry.is_simulated,
            prediction_source=PredictionSource.REPLAY,
            source_uri="weld/predictions.jsonl",
            pack_checksum=pack_checksum,
            metadata_json=cfg_meta,
            actor=actor,
        )
        self.db.flush()

        ingest_items = []
        for r in parsed_rows:
            img_ref = r.image if r.image.startswith("weld/") else f"weld/{r.image}"
            ingest_items.append(
                WeldIngestItem(
                    image=img_ref,
                    grn_number=r.grn_number,
                    grn_item_ref=r.grn_item_ref,
                    verdict=r.verdict,
                    p_notok=r.p_notok,
                    verdict_confidence=r.verdict_confidence,
                    sent_to_human=r.sent_to_human,
                    s_any=r.s_any,
                    boxes=[WeldBoxSchema(**b.model_dump()) for b in r.boxes],
                    pipeline=r.pipeline,
                    gt_label=r.gt_label,
                    is_simulated=entry.is_simulated,
                )
            )
        WeldScreeningService(self.db).ingest(
            WeldIngestRequest(run_id=entry.run_id, policy_hash=policy_hash, items=ingest_items),
            artifacts_dir=root,
            actor=actor,
            source=PredictionSource.REPLAY,
        )
        run = self.registry.get_active_run(entry.model)
        log_transaction(
            TransactionAction.ML_RUN_LOAD,
            "MlModelRun",
            run.id if run else None,
            {"model": entry.model, "run_id": entry.run_id, "rows_loaded": len(parsed_rows)},
        )
        return ModelLoadResult(
            model=entry.model,
            run_id=entry.run_id,
            status="loaded",
            rows_loaded=len(parsed_rows),
        )

    def _load_maintenance(
        self,
        root: Path,
        entry: PackRunEntry,
        pack_checksum: str,
        dry_run: bool,
        actor: Optional[Principal],
    ) -> ModelLoadResult:
        machines_path = resolve_pack_subpath(root, "maintenance/machines.json")
        if not machines_path.is_file():
            raise ValidationError("maintenance/machines.json not found")

        raw_machines = json.loads(machines_path.read_text(encoding="utf-8"))
        if not isinstance(raw_machines, list):
            raise ValidationError("maintenance/machines.json must be a JSON array")

        parsed_machines: List[tuple[MachineManifestRowSchema, TrajectoryRowSchema]] = []
        errors: List[str] = []
        for idx, item in enumerate(raw_machines, start=1):
            try:
                m_row = MachineManifestRowSchema.model_validate(item)
                traj_rel = (
                    m_row.trajectory_file
                    if m_row.trajectory_file.startswith("maintenance/")
                    else f"maintenance/{m_row.trajectory_file}"
                )
                traj_path = resolve_pack_subpath(root, traj_rel)
                if not traj_path.is_file():
                    raise ValueError(f"Missing trajectory file {traj_rel}")
                if m_row.post_service_trajectory_file:
                    ps_rel = (
                        m_row.post_service_trajectory_file
                        if m_row.post_service_trajectory_file.startswith("maintenance/")
                        else f"maintenance/{m_row.post_service_trajectory_file}"
                    )
                    if not resolve_pack_subpath(root, ps_rel).is_file():
                        raise ValueError(f"Missing post_service_trajectory_file {ps_rel}")

                chosen_snap: Optional[TrajectoryRowSchema] = None
                with open(traj_path, "r", encoding="utf-8", newline="") as tf:
                    for line_no, crow in enumerate(csv.DictReader(tf), start=2):
                        try:
                            t_row = TrajectoryRowSchema(
                                cycle=int(crow["cycle"]),
                                rul_pred=float(crow["rul_pred"]),
                                rul_spread=float(crow["rul_spread"]),
                                p_fail_30=float(crow["p_fail_30"]),
                                top_sensors=json.loads(crow["top_sensors"]) if crow.get("top_sensors") else [],
                                rul_true=float(crow["rul_true"]) if crow.get("rul_true") not in (None, "") else None,
                            )
                        except Exception as exc:
                            raise ValueError(f"{traj_rel}:{line_no}: {exc}") from exc
                        if t_row.cycle <= m_row.initial_cycle or chosen_snap is None:
                            chosen_snap = t_row
                if chosen_snap is None:
                    raise ValueError(f"{traj_rel} is empty")
                parsed_machines.append((m_row, chosen_snap))
            except Exception as exc:
                errors.append(f"maintenance/machines.json[{idx}]: {exc}")

        if errors:
            raise ValidationError("Maintenance pack validation failed:\n" + "\n".join(errors))

        if dry_run:
            return ModelLoadResult(
                model=entry.model,
                run_id=entry.run_id,
                status="dry_run",
                rows_loaded=len(parsed_machines),
            )

        machine_repo = MachineRepository(self.db)
        product_repo = ProductRepository(self.db)
        health_svc = HealthService(self.db)
        alert_svc = AlertService(self.db)

        for m_row, init_snap in parsed_machines:
            traj_rel = (
                m_row.trajectory_file
                if m_row.trajectory_file.startswith("maintenance/")
                else f"maintenance/{m_row.trajectory_file}"
            )
            ps_rel = None
            if m_row.post_service_trajectory_file:
                ps_rel = (
                    m_row.post_service_trajectory_file
                    if m_row.post_service_trajectory_file.startswith("maintenance/")
                    else f"maintenance/{m_row.post_service_trajectory_file}"
                )

            mach = machine_repo.get_by_code(m_row.code)
            if mach is None:
                mach = Machine(
                    code=m_row.code,
                    name=m_row.name,
                    plant=m_row.plant,
                    cycle_unit=m_row.cycle_unit,
                    provider=PredictionSource.REPLAY,
                    engine_unit=m_row.engine_unit,
                    trajectory_ref=traj_rel,
                    post_service_trajectory_ref=ps_rel,
                    sensor_labels=m_row.sensor_labels,
                    replay_cursor=init_snap.cycle,
                )
                self.db.add(mach)
                self.db.flush()
            else:
                mach.trajectory_ref = traj_rel
                mach.post_service_trajectory_ref = ps_rel
                mach.sensor_labels = m_row.sensor_labels
                mach.replay_cursor = init_snap.cycle
                self.db.add(mach)
                self.db.flush()

            # Attach spare parts by product_code if products exist
            if m_row.spare_parts and not mach.spare_parts:
                for sp in m_row.spare_parts:
                    prod = product_repo.get_by_code(sp["product_code"])
                    if prod is not None:
                        self.db.add(
                            MachineSparePart(
                                machine_id=mach.id,
                                product_id=prod.id,
                                qty_per_service=float(sp["qty_per_service"]),
                            )
                        )
                self.db.flush()

            snap = health_svc.record_snapshot(
                mach.id,
                cycle=init_snap.cycle,
                rul_pred=init_snap.rul_pred,
                rul_spread=init_snap.rul_spread,
                p_fail_30=init_snap.p_fail_30,
                top_sensors=init_snap.top_sensors,
                rul_true=init_snap.rul_true,
                run_id=entry.run_id,
                is_simulated=entry.is_simulated,
                source=PredictionSource.REPLAY,
            )
            alert_svc.evaluate_snapshot(mach, snap)

        return self._finalize_run(
            entry,
            pack_checksum,
            "maintenance/machines.json",
            {"machine_count": len(parsed_machines)},
            actor,
            len(parsed_machines),
        )

    def _load_sku_map(self, root: Path) -> Dict[str, str]:
        map_path = resolve_pack_subpath(root, "wms/sku_map.json")
        if not map_path.is_file():
            raise ValidationError("wms/sku_map.json not found")
        raw = json.loads(map_path.read_text(encoding="utf-8"))
        # Supports {"PROD-001": "SKU_001"} or {"SKU_001": "PROD-001"} — normalize to sku_code -> product_code
        sku_to_prod: Dict[str, str] = {}
        for k, v in raw.items():
            if k.startswith("PROD-"):
                sku_to_prod[str(v)] = str(k)
            else:
                sku_to_prod[str(k)] = str(v)
        return sku_to_prod

    def _load_wms_demand(
        self,
        root: Path,
        entry: PackRunEntry,
        pack_checksum: str,
        dry_run: bool,
        actor: Optional[Principal],
    ) -> ModelLoadResult:
        sku_to_prod = self._load_sku_map(root)
        fc_path = resolve_pack_subpath(root, "wms/forecast.csv")
        if not fc_path.is_file():
            raise ValidationError("wms/forecast.csv not found")

        parsed: List[ForecastRowSchema] = []
        errors: List[str] = []
        with open(fc_path, "r", encoding="utf-8", newline="") as f:
            for line_no, crow in enumerate(csv.DictReader(f), start=2):
                try:
                    parsed.append(ForecastRowSchema.model_validate(crow))
                except Exception as exc:
                    errors.append(f"wms/forecast.csv:{line_no}: {exc}")
        if errors:
            raise ValidationError("WMS forecast validation failed:\n" + "\n".join(errors))

        prod_repo = ProductRepository(self.db)
        matched_rows: List[tuple[Product, ForecastRowSchema]] = []
        for r in parsed:
            pcode = sku_to_prod.get(r.sku_code)
            if not pcode:
                continue
            prod = prod_repo.get_by_code(pcode)
            if prod is None:
                continue
            matched_rows.append((prod, r))

        if dry_run:
            return ModelLoadResult(
                model=entry.model,
                run_id=entry.run_id,
                status="dry_run",
                rows_loaded=len(matched_rows),
            )

        for prod, r in matched_rows:
            self.db.add(
                MlDemandForecast(
                    product_id=prod.id,
                    run_id=entry.run_id,
                    month=r.month,
                    forecast_units=r.forecast_units,
                    plan_units=r.plan_units,
                    reliability_grade=r.reliability_grade,
                    grade_reason=r.grade_reason,
                    currency=r.currency,
                    is_simulated=entry.is_simulated,
                    prediction_source=PredictionSource.REPLAY,
                )
            )
        return self._finalize_run(
            entry, pack_checksum, "wms/forecast.csv", None, actor, len(matched_rows)
        )

    def _load_wms_replenish(
        self,
        root: Path,
        entry: PackRunEntry,
        pack_checksum: str,
        dry_run: bool,
        actor: Optional[Principal],
    ) -> ModelLoadResult:
        sku_to_prod = self._load_sku_map(root)
        rep_path = resolve_pack_subpath(root, "wms/replenishment.csv")
        if not rep_path.is_file():
            raise ValidationError("wms/replenishment.csv not found")

        parsed: List[ReplenishmentRowSchema] = []
        errors: List[str] = []
        with open(rep_path, "r", encoding="utf-8", newline="") as f:
            for line_no, crow in enumerate(csv.DictReader(f), start=2):
                try:
                    parsed.append(ReplenishmentRowSchema.model_validate(crow))
                except Exception as exc:
                    errors.append(f"wms/replenishment.csv:{line_no}: {exc}")
        if errors:
            raise ValidationError("WMS replenishment validation failed:\n" + "\n".join(errors))

        prod_repo = ProductRepository(self.db)
        matched_rows: List[tuple[Product, ReplenishmentRowSchema]] = []
        for r in parsed:
            pcode = sku_to_prod.get(r.sku_code)
            if not pcode:
                continue
            prod = prod_repo.get_by_code(pcode)
            if prod is None:
                continue
            matched_rows.append((prod, r))

        if dry_run:
            return ModelLoadResult(
                model=entry.model,
                run_id=entry.run_id,
                status="dry_run",
                rows_loaded=len(matched_rows),
            )

        for prod, r in matched_rows:
            self.db.add(
                MlReplenishment(
                    product_id=prod.id,
                    run_id=entry.run_id,
                    order_up_to=r.order_up_to,
                    safety_stock=r.safety_stock,
                    recommended_order_qty=r.recommended_order_qty,
                    as_of=r.as_of,
                    reliability_grade=r.reliability_grade,
                    grade_reason=r.grade_reason,
                    currency=r.currency,
                    order_value_pln=r.order_value_pln,
                    is_simulated=entry.is_simulated,
                    prediction_source=PredictionSource.REPLAY,
                )
            )
        return self._finalize_run(
            entry, pack_checksum, "wms/replenishment.csv", None, actor, len(matched_rows)
        )

    def _load_procurement_model(
        self,
        root: Path,
        entry: PackRunEntry,
        pack_checksum: str,
        dry_run: bool,
        actor: Optional[Principal],
    ) -> ModelLoadResult:
        if entry.model in ("proc-leadtime", "proc-defect", "proc-compliance"):
            path = resolve_pack_subpath(root, "procurement/lead_time.csv")
            if not path.is_file():
                raise ValidationError("procurement/lead_time.csv not found")
            parsed: List[PoRiskRowSchema] = []
            errors: List[str] = []
            with open(path, "r", encoding="utf-8", newline="") as f:
                for line_no, crow in enumerate(csv.DictReader(f), start=2):
                    try:
                        parsed.append(PoRiskRowSchema.model_validate(crow))
                    except Exception as exc:
                        errors.append(f"procurement/lead_time.csv:{line_no}: {exc}")
            if errors:
                raise ValidationError("Procurement PO risk validation failed:\n" + "\n".join(errors))

            if dry_run:
                return ModelLoadResult(
                    model=entry.model, run_id=entry.run_id, status="dry_run", rows_loaded=len(parsed)
                )

            loaded = 0
            # Only insert MlPoRisk rows once (on proc-leadtime or if none exist for this run_id)
            if self.db.query(MlPoRisk).filter(MlPoRisk.run_id == entry.run_id).count() == 0:
                for r in parsed:
                    po = self.db.query(PurchaseOrder).filter(PurchaseOrder.po_number == r.po_number).first()
                    if po is None:
                        continue
                    self.db.add(
                        MlPoRisk(
                            po_id=po.id,
                            run_id=entry.run_id,
                            expected_lead_days=r.expected_lead_days,
                            p50_lead_days=r.p50_lead_days,
                            p90_lead_days=r.p90_lead_days,
                            p_late=r.p_late,
                            expected_defect_rate=r.expected_defect_rate,
                            expected_defect_units=r.expected_defect_units,
                            p_breach=r.p_breach,
                            is_simulated=True,
                            prediction_source=PredictionSource.REPLAY,
                        )
                    )
                    loaded += 1
            return self._finalize_run(
                entry, pack_checksum, "procurement/lead_time.csv", None, actor, loaded
            )

        if entry.model == "proc-supplier-risk":
            path = resolve_pack_subpath(root, "procurement/supplier_risk.csv")
            if not path.is_file():
                raise ValidationError("procurement/supplier_risk.csv not found")
            parsed_sr: List[SupplierRiskRowSchema] = []
            errors = []
            with open(path, "r", encoding="utf-8", newline="") as f:
                for line_no, crow in enumerate(csv.DictReader(f), start=2):
                    try:
                        crow_copy = dict(crow)
                        crow_copy["contributions"] = json.loads(crow["contributions"]) if crow.get("contributions") else {}
                        crow_copy["trend"] = json.loads(crow["trend"]) if crow.get("trend") else []
                        parsed_sr.append(SupplierRiskRowSchema.model_validate(crow_copy))
                    except Exception as exc:
                        errors.append(f"procurement/supplier_risk.csv:{line_no}: {exc}")
            if errors:
                raise ValidationError("Supplier risk validation failed:\n" + "\n".join(errors))
            if dry_run:
                return ModelLoadResult(
                    model=entry.model, run_id=entry.run_id, status="dry_run", rows_loaded=len(parsed_sr)
                )
            sup_repo = SupplierRepository(self.db)
            loaded = 0
            for r in parsed_sr:
                sup = sup_repo.get_by_code(r.supplier_code)
                if sup is None:
                    continue
                self.db.add(
                    MlSupplierRisk(
                        supplier_id=sup.id,
                        run_id=entry.run_id,
                        risk_percentile=r.risk_percentile,
                        band=r.band,
                        contributions=r.contributions,
                        trend=r.trend,
                        is_simulated=True,
                        prediction_source=PredictionSource.REPLAY,
                    )
                )
                loaded += 1
            return self._finalize_run(
                entry, pack_checksum, "procurement/supplier_risk.csv", None, actor, loaded
            )

        if entry.model == "proc-spend":
            path = resolve_pack_subpath(root, "procurement/spend_forecast.csv")
            if not path.is_file():
                raise ValidationError("procurement/spend_forecast.csv not found")
            parsed_sp: List[SpendForecastRowSchema] = []
            errors = []
            with open(path, "r", encoding="utf-8", newline="") as f:
                for line_no, crow in enumerate(csv.DictReader(f), start=2):
                    try:
                        parsed_sp.append(SpendForecastRowSchema.model_validate(crow))
                    except Exception as exc:
                        errors.append(f"procurement/spend_forecast.csv:{line_no}: {exc}")
            if errors:
                raise ValidationError("Spend forecast validation failed:\n" + "\n".join(errors))
            if dry_run:
                return ModelLoadResult(
                    model=entry.model, run_id=entry.run_id, status="dry_run", rows_loaded=len(parsed_sp)
                )
            for r in parsed_sp:
                self.db.add(
                    MlSpendForecast(
                        run_id=entry.run_id,
                        month=r.month,
                        category=r.category,
                        forecast_spend=r.forecast_spend,
                        ci_low=r.ci_low,
                        ci_high=r.ci_high,
                        currency=r.currency,
                        is_simulated=True,
                        prediction_source=PredictionSource.REPLAY,
                    )
                )
            return self._finalize_run(
                entry, pack_checksum, "procurement/spend_forecast.csv", None, actor, len(parsed_sp)
            )

        if entry.model == "proc-price":
            path = resolve_pack_subpath(root, "procurement/price_anomalies.csv")
            if not path.is_file():
                raise ValidationError("procurement/price_anomalies.csv not found")
            parsed_pa: List[PriceAnomalyRowSchema] = []
            errors = []
            with open(path, "r", encoding="utf-8", newline="") as f:
                for line_no, crow in enumerate(csv.DictReader(f), start=2):
                    try:
                        parsed_pa.append(PriceAnomalyRowSchema.model_validate(crow))
                    except Exception as exc:
                        errors.append(f"procurement/price_anomalies.csv:{line_no}: {exc}")
            if errors:
                raise ValidationError("Price anomalies validation failed:\n" + "\n".join(errors))
            if dry_run:
                return ModelLoadResult(
                    model=entry.model, run_id=entry.run_id, status="dry_run", rows_loaded=len(parsed_pa)
                )
            loaded = 0
            for r in parsed_pa:
                po = self.db.query(PurchaseOrder).filter(PurchaseOrder.po_number == r.po_number).first()
                if po is None:
                    continue
                po_item_id = None
                if r.product_code:
                    for item in po.items:
                        if item.product and item.product.code == r.product_code:
                            po_item_id = item.id
                            break
                elif po.items:
                    po_item_id = po.items[0].id
                self.db.add(
                    MlPriceAnomaly(
                        po_id=po.id,
                        po_item_id=po_item_id,
                        run_id=entry.run_id,
                        anomaly_score=r.anomaly_score,
                        reason=r.reason,
                        unit_price=r.unit_price,
                        reference_price=r.reference_price,
                        quantity=r.quantity,
                        disposition=r.disposition,
                        is_simulated=True,
                        prediction_source=PredictionSource.REPLAY,
                    )
                )
                loaded += 1
            return self._finalize_run(
                entry, pack_checksum, "procurement/price_anomalies.csv", None, actor, loaded
            )

        raise ValidationError(f"Unsupported procurement model: {entry.model}")


def build_weld_predictions(
    images_dir: Path,
    *,
    config_path: Optional[Path] = None,
    out_path: Optional[Path] = None,
    grn_number: Optional[str] = None,
    grn_item_ref: Optional[str] = None,
    seed: int = 42,
) -> Path:
    """Generate predictions.jsonl from an image directory (YOLO labels if present, else deterministic hash)."""
    t_pass = 0.25
    t_reject = 0.80
    if config_path and config_path.is_file():
        cfg = json.loads(config_path.read_text(encoding="utf-8"))
        selected = cfg.get("selected", "P2_filt")
        pol = cfg.get("policy", {}).get(selected, {})
        t_pass = float(pol.get("t_pass", t_pass))
        t_reject = float(pol.get("t_reject", t_reject))

    cls_map = {0: "Bad Weld", 1: "Good Weld", 2: "Defect"}
    img_files = sorted(
        p for p in images_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png"}
    )
    out = out_path or (images_dir.parent / "predictions.jsonl")
    out.parent.mkdir(parents=True, exist_ok=True)
    lines: List[str] = []
    for idx, img_path in enumerate(img_files):
        rel = f"images/{img_path.relative_to(images_dir).as_posix()}"
        label_path = img_path.with_suffix(".txt")
        boxes = []
        if label_path.is_file():
            rng = random.Random(f"{seed}:{img_path.name}")
            has_bad = False
            for raw in label_path.read_text(encoding="utf-8").splitlines():
                parts = raw.strip().split()
                if len(parts) >= 5:
                    cid = int(parts[0])
                    xc, yc, w, h = (float(x) for x in parts[1:5])
                    boxes.append(
                        {
                            "cls": cls_map.get(cid, "Good Weld"),
                            "conf": round(rng.uniform(0.65, 0.96), 3),
                            "xyxy_n": [
                                round(max(0.0, xc - w / 2), 3),
                                round(max(0.0, yc - h / 2), 3),
                                round(min(1.0, xc + w / 2), 3),
                                round(min(1.0, yc + h / 2), 3),
                            ],
                        }
                    )
                    if cid in (0, 2):
                        has_bad = True
            p_notok = round(rng.uniform(0.55, 0.93) if has_bad else rng.uniform(0.04, 0.24), 3)
            gt_label = "NOT_OK" if has_bad else "OK"
        else:
            # Deterministic filename-hash generator aiming ~45% PASS / 25% REJECT / 30% REVIEW
            h_int = int(hashlib.sha256(f"{seed}:{img_path.name}".encode("utf-8")).hexdigest()[:8], 16)
            bucket = (h_int % 100) / 100.0
            rng = random.Random(h_int)
            if bucket < 0.45:
                p_notok = round(rng.uniform(0.03, max(0.05, t_pass * 0.9)), 3)
                boxes = [{"cls": "Good Weld", "conf": round(rng.uniform(0.78, 0.96), 3), "xyxy_n": [0.22, 0.32, 0.78, 0.68]}]
                gt_label = "OK"
            elif bucket < 0.70:
                p_notok = round(rng.uniform(min(0.95, t_reject * 1.02), 0.97), 3)
                boxes = [{"cls": "Bad Weld", "conf": round(rng.uniform(0.72, 0.94), 3), "xyxy_n": [0.18, 0.28, 0.56, 0.62]}]
                gt_label = "NOT_OK"
            else:
                p_notok = round(rng.uniform(t_pass + 0.05, t_reject - 0.05), 3)
                boxes = [{"cls": "Defect", "conf": round(rng.uniform(0.51, 0.74), 3), "xyxy_n": [0.30, 0.36, 0.64, 0.66]}]
                gt_label = "NOT_OK" if (idx % 2 == 0) else "OK"

        if p_notok <= t_pass:
            verdict = "PASS"
            conf = round(1.0 - p_notok, 3)
        elif p_notok >= t_reject:
            verdict = "REJECT"
            conf = round(p_notok, 3)
        else:
            verdict = "REVIEW"
            conf = round(max(p_notok, 1.0 - p_notok), 3)

        row: Dict[str, Any] = {
            "image": rel,
            "verdict": verdict,
            "p_notok": p_notok,
            "verdict_confidence": conf,
            "sent_to_human": verdict != "PASS",
            "s_any": 0.93,
            "boxes": boxes,
            "pipeline": "P2_filt",
            "gt_label": gt_label,
            "is_simulated": True,
        }
        if grn_number:
            row["grn_number"] = grn_number
        if grn_item_ref:
            row["grn_item_ref"] = grn_item_ref
        lines.append(json.dumps(row))
    out.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return out


def build_procurement_demo(db: Session, out_dir: Path, *, seed: int = 42) -> Dict[str, Path]:
    """Generate synthetic procurement insight CSVs over existing PO and Supplier rows."""
    rng = random.Random(seed)
    proc_dir = out_dir / "procurement"
    proc_dir.mkdir(parents=True, exist_ok=True)

    pos = db.query(PurchaseOrder).order_by(PurchaseOrder.id.asc()).all()
    suppliers = db.query(Supplier).order_by(Supplier.id.asc()).all()

    lead_path = proc_dir / "lead_time.csv"
    with open(lead_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "po_number",
                "expected_lead_days",
                "p50_lead_days",
                "p90_lead_days",
                "p_late",
                "expected_defect_rate",
                "expected_defect_units",
                "p_breach",
            ],
        )
        w.writeheader()
        for po in pos:
            total_qty = sum(float(i.quantity) for i in po.items) or 10.0
            exp_days = round(rng.uniform(5.0, 18.0), 1)
            def_rate = round(rng.uniform(0.01, 0.08), 4)
            w.writerow(
                {
                    "po_number": po.po_number,
                    "expected_lead_days": exp_days,
                    "p50_lead_days": round(exp_days * 0.95, 1),
                    "p90_lead_days": round(exp_days * 1.45, 1),
                    "p_late": round(rng.uniform(0.08, 0.65), 3),
                    "expected_defect_rate": def_rate,
                    "expected_defect_units": round(total_qty * def_rate, 2),
                    "p_breach": round(rng.uniform(0.03, 0.42), 3),
                }
            )

    sup_path = proc_dir / "supplier_risk.csv"
    with open(sup_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(
            f, fieldnames=["supplier_code", "risk_percentile", "band", "contributions", "trend"]
        )
        w.writeheader()
        for idx, sup in enumerate(suppliers):
            pct = round([28.0, 66.0, 84.0][idx % 3] + rng.uniform(-4.0, 4.0), 1)
            pct = max(1.0, min(99.0, pct))
            band = RiskBand.GREEN.value if pct <= 50 else (RiskBand.AMBER.value if pct <= 80 else RiskBand.RED.value)
            contribs = {
                "defect_rate": round(pct * 0.35, 1),
                "non_compliance": round(pct * 0.25, 1),
                "avg_lead_time": round(pct * 0.15, 1),
                "lead_time_var": round(pct * 0.15, 1),
                "cancellation_rate": round(pct * 0.10, 1),
            }
            trend = [
                {"quarter": "2026-Q1", "percentile": round(max(5.0, pct - 8.0), 1)},
                {"quarter": "2026-Q2", "percentile": round(max(5.0, pct - 4.0), 1)},
                {"quarter": "2026-Q3", "percentile": round(max(5.0, pct - 1.5), 1)},
                {"quarter": "2026-Q4", "percentile": pct},
            ]
            w.writerow(
                {
                    "supplier_code": sup.code,
                    "risk_percentile": pct,
                    "band": band,
                    "contributions": json.dumps(contribs),
                    "trend": json.dumps(trend),
                }
            )

    spend_path = proc_dir / "spend_forecast.csv"
    with open(spend_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["month", "category", "forecast_spend", "ci_low", "ci_high", "currency"])
        w.writeheader()
        today = date.today()
        base = max(45000.0, sum(float(po.total_amount) for po in pos) / max(1, len(pos)) * 2.0)
        for m_offset in range(1, 4):
            y = today.year + ((today.month + m_offset - 1) // 12)
            m = ((today.month + m_offset - 1) % 12) + 1
            fc = round(base * (1.0 + 0.06 * m_offset + rng.uniform(-0.04, 0.05)), 2)
            w.writerow(
                {
                    "month": f"{y:04d}-{m:02d}",
                    "category": "ALL",
                    "forecast_spend": fc,
                    "ci_low": round(fc * 0.84, 2),
                    "ci_high": round(fc * 1.18, 2),
                    "currency": "INR",
                }
            )

    anom_path = proc_dir / "price_anomalies.csv"
    with open(anom_path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(
            f,
            fieldnames=[
                "po_number",
                "product_code",
                "anomaly_score",
                "reason",
                "unit_price",
                "reference_price",
                "quantity",
                "disposition",
            ],
        )
        w.writeheader()
        for idx, po in enumerate(pos):
            if not po.items:
                continue
            item = po.items[0]
            rate = float(item.rate)
            if idx % 2 == 0:
                ref_price = round(rate * 0.72, 2)
                reason = "overpay (+38% vs quotation reference)"
                score = round(rng.uniform(0.82, 0.96), 3)
            else:
                ref_price = round(rate * 1.35, 2)
                reason = "underpay / qty_spike"
                score = round(rng.uniform(0.68, 0.84), 3)
            w.writerow(
                {
                    "po_number": po.po_number,
                    "product_code": item.product.code if item.product else "",
                    "anomaly_score": score,
                    "reason": reason,
                    "unit_price": rate,
                    "reference_price": ref_price,
                    "quantity": float(item.quantity),
                    "disposition": "PENDING",
                }
            )

    return {
        "lead_time": lead_path,
        "supplier_risk": sup_path,
        "spend_forecast": spend_path,
        "price_anomalies": anom_path,
    }


def seed_p3_scenario(db: Session) -> Dict[str, Any]:
    """
    Drive real ERP services (never raw business-state inserts) to establish
    preconditions for Spec P3:
      - 2 welded-fabrication products (PROD-008, PROD-009)
      - Spare-parts set (PROD-010, PROD-011, PROD-012)
      - Suppliers (SUP-001, SUP-002, SUP-003)
      - Confirmed PO -> GRN in PENDING_QC for PROD-008 (welded frame)
      - Additional POs so Procurement insights have live PO rows
    """
    # Base data only: this scenario builds its own suppliers/POs through the real services.
    seed_synthetic_data(db, clean=False, include_procurement=False)

    pcs = db.query(Unit).filter(Unit.code == "PCS").first()
    mfg = db.query(Manufacturer).filter(Manufacturer.code == "MFG-001").first()
    if pcs is None or mfg is None:
        raise ValidationError("Base seed_synthetic_data did not populate PCS unit / MFG-001")

    extra_products = [
        ("PROD-008", "Welded Support Frame", ProductType.WIP, "WSF-800"),
        ("PROD-009", "Welded Bracket Assembly", ProductType.WIP, "WBA-450"),
        ("PROD-010", "Bearing Assembly SKF-6205", ProductType.RAW, "BRG-6205"),
        ("PROD-011", "Compressor Seal Kit", ProductType.RAW, "CSK-110"),
        ("PROD-012", "Intake Filter Element", ProductType.RAW, "IFE-204"),
    ]
    prod_map: Dict[str, Product] = {}
    for code, name, ptype, part_no in extra_products:
        p = db.query(Product).filter(Product.code == code).first()
        if p is None:
            p = Product(
                code=code,
                name=name,
                description=f"{name} (Spec P3 demo item)",
                product_type=ptype,
                part_number=part_no,
                unit_id=pcs.id,
                is_active=True,
            )
            db.add(p)
            db.flush()
        prod_map[code] = p

    suppliers_spec = [
        ("SUP-001", "Apex Steel & Fabrication Co.", SupplierCategory.STEEL),
        ("SUP-002", "Precision Bearings & Seals Ltd.", SupplierCategory.HARDWARE),
        ("SUP-003", "Metro Industrial Consumables", SupplierCategory.CONSUMABLES),
    ]
    sup_map: Dict[str, Supplier] = {}
    for code, name, cat in suppliers_spec:
        s = db.query(Supplier).filter(Supplier.code == code).first()
        if s is None:
            s = Supplier(
                code=code,
                name=name,
                category=cat,
                manufacturer_id=mfg.id,
                is_active=True,
            )
            db.add(s)
            db.flush()
        sup_map[code] = s
    db.commit()

    # Create a confirmed PO + PENDING_QC GRN for PROD-008 via real services if none exists yet
    po_svc = PurchaseOrderService(db)
    grn_svc = GoodsReceiptService(db)

    existing_grn = (
        db.query(GoodsReceipt)
        .filter(GoodsReceipt.vendor_invoice_ref == "INV-WELD-DEMO-01")
        .first()
    )
    grn_number = existing_grn.grn_number if existing_grn else None

    if existing_grn is None:
        po1 = po_svc.create_po(
            PurchaseOrderCreate(
                supplier_id=sup_map["SUP-001"].id,
                order_date=date.today(),
                expected_delivery_date=date.today() + timedelta(days=5),
                payment_terms="Net 30",
                items=[
                    PurchaseOrderItemCreate(
                        product_id=prod_map["PROD-008"].id,
                        quantity=24,
                        rate=1450.0,
                        gst_rate=18.0,
                    )
                ],
            )
        )
        po1 = po_svc.send(po1.id, approved_by="purchase_manager")
        po1 = po_svc.confirm(po1.id)
        grn1 = grn_svc.create_grn(
            GoodsReceiptCreate(
                po_id=po1.id,
                vendor_invoice_ref="INV-WELD-DEMO-01",
                vehicle_number="MH-12-WF-4091",
                received_by="warehouse_ops",
                overall_condition="Good physical condition; weld photos captured at bay",
                items=[
                    GoodsReceiptItemCreate(
                        po_item_id=po1.items[0].id,
                        received_quantity=24,
                        vendor_batch_number="BATCH-WSF-2026-01",
                        manufacturing_date=date.today() - timedelta(days=3),
                    )
                ],
            )
        )
        grn_number = grn1.grn_number

        # Also create a second PO for supplier/PO risk & price anomaly insights
        po2 = po_svc.create_po(
            PurchaseOrderCreate(
                supplier_id=sup_map["SUP-002"].id,
                order_date=date.today(),
                expected_delivery_date=date.today() + timedelta(days=7),
                payment_terms="Net 45",
                items=[
                    PurchaseOrderItemCreate(
                        product_id=prod_map["PROD-010"].id,
                        quantity=40,
                        rate=620.0,
                        gst_rate=18.0,
                    )
                ],
            )
        )
        po2 = po_svc.send(po2.id, approved_by="purchase_manager")
        po_svc.confirm(po2.id)

    return {
        "status": "ok",
        "grn_number": grn_number,
        "welded_products": ["PROD-008", "PROD-009"],
        "spare_parts": ["PROD-010", "PROD-011", "PROD-012"],
    }
