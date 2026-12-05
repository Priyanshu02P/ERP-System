# Low-Level Design — Analytics (`app/analytics/`)

> Part of the module-wise low-level design set. See
> [`../../HIGH_LEVEL_ARCHITECTURE.md`](../../HIGH_LEVEL_ARCHITECTURE.md) for how this fits together,
> and [`../../BUSINESS_DECISIONS.md`](../../BUSINESS_DECISIONS.md) §12 ("Models advise, humans decide")
> for the reasoning behind replay tagging, staleness gating, and provider separation.

Provides model-run tracking, pre-run pack ingestion, the `InferenceProvider` protocol seam, and
read-only WMS/Procurement insight queries (Spec P3).

| Subdomain | Files |
|---|---|
| `provider.py` | `InferenceProvider` protocol, `ReplayProvider`, `LiveProvider` (P4 placeholder), `get_inference_provider()` |
| `model_registry/` | `models.py` (`MlModel`, `MlModelRun`), `schemas.py`, `repository.py`, `service.py` (`ModelRegistryService`), `api.py` |
| `loader/` | `schemas.py` (manifest + per-line Pydantic validators), `service.py` (`PackLoaderService`, `build_weld_predictions`, `build_procurement_demo`, `seed_p3_scenario`), `__main__.py` CLI |
| `insights/` | `models.py` (`MlDemandForecast`, `MlReplenishment`, `MlPoRisk`, `MlSupplierRisk`, `MlSpendForecast`, `MlPriceAnomaly`), `schemas.py`, `repository.py`, `service.py` (`InsightService`), `api.py` |

## `ModelRegistryService` (`app/analytics/model_registry/service.py`)

| Method | Purpose |
|---|---|
| `ensure_catalog()` | Seeds the 10 model catalog entries (`qa-weld`, `pm-rul`, `wms-demand`, `wms-replenish`, `proc-*`) |
| `list_models()` / `get_by_code(code)` | Catalog queries |
| `register_run(...)` | Idempotent on `(model_id, run_id, pack_checksum)`; supersedes any prior `ACTIVE` run while preserving old predictions |
| `get_active_run(model_code)` | Returns current `ACTIVE` `MlModelRun` for a model |

## `PackLoaderService` (`app/analytics/loader/service.py`)

| Symbol | Purpose |
|---|---|
| `load_pack(pack_dir, only, dry_run, actor)` | Validates `pack.json` + all referenced files with Pydantic before mutating DB; enforces path-traversal containment; idempotent on `(model, run_id, pack_checksum)`; logs `ML_RUN_LOAD` |
| `build_weld_predictions(...)` | Generates `weld/predictions.jsonl` from YOLO `.txt` labels if present or deterministic filename hash, respecting `deployment_config.json` thresholds |
| `build_procurement_demo(db, out_dir, seed)` | Generates synthetic `procurement/*.csv` files over live PO/Supplier rows |
| `seed_p3_scenario(db)` | Drives real services (`PurchaseOrderService`, `GoodsReceiptService`) to create Spec P3 demo preconditions (welded products, spare parts, `PENDING_QC` GRN) |

## `InsightService` (`app/analytics/insights/service.py`)

| Method | Purpose |
|---|---|
| `get_replenishment(grade)` | Computes live staleness (`(today - data_through) > insight_stale_days`) and open-PO netting (`max(0, order_up_to - (available_stock + open_po_qty))`) |
| `get_demand_forecast(product_id)` | Returns 12-month forecast vs plan series for one product |
| `create_replenishment_draft_pr(payload, actor)` | Requires `acknowledge_stale=True` when stale, blocks grade-C SKUs (`422`), raises `DRAFT` PR via `PurchaseRequisitionService` using netted quantities, logs `INSIGHT_PR_CREATE` |
| `get_po_risk(po_id)` / `list_po_risks()` | Read-only simulated lead-time, defect, and compliance breach insights |
| `get_supplier_risks()` / `get_spend_forecast()` | Read-only simulated supplier risk bands (`GREEN`/`AMBER`/`RED`) and 3-month spend forecast |
| `list_price_anomalies(disposition)` / `dispose_price_anomaly(...)` / `export_price_anomalies_jsonl()` | Ranked price anomaly queue, analyst `CONFIRMED`/`FALSE_POSITIVE` labeling (`ANOMALY_DISPOSITION`), and JSONL export |
