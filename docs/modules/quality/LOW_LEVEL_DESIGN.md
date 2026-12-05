# Low-Level Design — Quality (`app/quality/`)

> Part of the module-wise low-level design set. See
> [`../../HIGH_LEVEL_ARCHITECTURE.md`](../../HIGH_LEVEL_ARCHITECTURE.md) for how this fits together,
> and [`../../BUSINESS_DECISIONS.md`](../../BUSINESS_DECISIONS.md) for the "why" behind these rules.
> Foundations these services build on: [shared kernel](../shared/LOW_LEVEL_DESIGN.md).
> Sibling modules: [master_data](../master_data/LOW_LEVEL_DESIGN.md),
> [procurement](../procurement/LOW_LEVEL_DESIGN.md), [wms](../wms/LOW_LEVEL_DESIGN.md),
> [platform](../platform/LOW_LEVEL_DESIGN.md).
>
> Convention used throughout: **public methods are the API a router calls** (one router function → one
> service method); **`_private` / `@staticmethod` helpers** are internal building blocks a public
> method composes, never called from a router.

One subdomain, but split out as its own top-level domain (rather than nested under `wms` or
`procurement`) because it's a distinct business capability with its own approval workflow, even though
it sits physically between Goods Receipt (`wms`) and Vendor Invoice (`procurement`) in the chain.

| Subdomain | Files |
|---|---|
| `inspection/` | `models.py`, `schemas.py`, `repository.py`, `service.py` (`QualityInspectionService`), `api.py` |
| `weld_screening/` | `models.py` (`WeldImage`, `WeldPrediction`, `WeldScreening`, `WeldReview`), `schemas.py`, `repository.py`, `service.py` (`WeldScreeningService`), `api.py` |

## `QualityInspectionService` (`app/quality/inspection/service.py`)

QC pass over a `GoodsReceipt` (see [wms](../wms/LOW_LEVEL_DESIGN.md#goods-receipt-appwmsgoods_receipt))
— **the seam into `InventoryService`** (see [wms](../wms/LOW_LEVEL_DESIGN.md)). One GRN has at most one
`QualityInspection` (DB-unique `grn_id` + service check, same belt-and-braces pattern as
`PurchaseOrder.quotation_id`). **Header state (`QCDisposition`):** resolved automatically from line
dispositions, not set directly.

| Method | Purpose |
|---|---|
| `_generate_qc_number()` | `QC-{year}-{00001}` |
| `_resolve_manufacturer_id(grn, explicit_manufacturer_id)` | Explicit value wins; else falls back to `grn.po.supplier.manufacturer_id` |
| `_validate_stock_line(line, manufacturer_id)` | For `ACCEPT`/`DEVIATION` lines: requires `accepted_quantity > 0`, a valid `putaway_location_id`, and a resolvable `manufacturer_id` (422 if the supplier has no manufacturer link and none was passed explicitly) |
| `_create_inventory_for_line(grn, grn_item, qc_item)` | **Calls `app.wms.inventory.service.InventoryService.create_inventory()`** with `batch_number = grn_item.vendor_batch_number or f"{grn.grn_number}-{grn_item.id}"`, `manufacturing_date = grn_item.manufacturing_date or date.today()`; stamps `qc_item.inventory_id` |
| `_resolve_overall_disposition(dispositions)` *(static)* | All `ACCEPT`→`ACCEPTED`; all `REJECT`→`REJECTED`; any `DEVIATION` with no `REJECT`→`ACCEPTED_WITH_DEVIATION`; any genuine mix→`PARTIAL` |
| `create_qc(data, actor)` | Requires GRN `PENDING_QC` and not already inspected; enforces SoD-3 (`grn.received_by_user_id != actor.user_id`); stamps server-derived `inspector`/`inspector_user_id`; when `line.screening_id` is passed, requires `REVIEWED` screening matching `grn_item_id`, appends `Weld visual inspection` row to `parameter_results`, blocks `ACCEPT` if any image is `NOT_OK` (`409 ai_evidence_conflict`, `QC_AI_CONFLICT_BLOCKED`), and stamps `weld_screenings.qc_item_id`; when omitted while a screening exists, enforces `QC_AI_ENFORCEMENT` (`off|warn|strict`, logging `QC_AI_SKIPPED` on `warn`); `ACCEPT` creates `Inventory` immediately; `REJECT` never does; `DEVIATION` only creates immediately if `qc:approve_deviation` is held and SoD-4 passes; sets `GoodsReceipt.status = QC_IN_PROGRESS`; logs `QC_INSPECT` |
| `approve_deviation(qc_id, approved_by, actor)` | Enforces SoD-4 (`qc.inspector_user_id != actor.user_id`); stamps server-derived `deviation_approved_by`/`deviation_approved_by_user_id`; creates `Inventory` for pending `DEVIATION` lines; logs `QC_DEVIATION_APPROVE` |
| `get_by_grn(grn_id)` | Lookup (also used internally to enforce the one-QC-per-GRN rule) |

## `WeldScreeningService` (`app/quality/weld_screening/service.py`)

Pre-run AI weld defect triage sitting between GRN (`PENDING_QC`) and `QualityInspection`. Never writes `QualityInspection` or `Inventory`.

| Method | Purpose |
|---|---|
| `ingest(payload, ...)` | Registers `WeldImage` + `WeldPrediction` rows; groups GRN-linked images into `WeldScreening` (`WS-{year}-{00001}`) in `PENDING_REVIEW`, sampling auto-`PASS` spot-checks (`weld_pass_spot_check_rate`, min 1); logs `WELD_SCREENING_INGEST` |
| `get_screening_detail(id)` | Returns risk-sorted images (`REVIEW` → `REJECT` → `PASS`) with predictions, spot-check flags, and human reviews |
| `review_image(id, image_id, payload, actor)` | Upserts `WeldReview`, computes `agrees_with_ai`, requires comment on disagreement or AI `REVIEW`, logs `WELD_REVIEW` |
| `complete_screening(id, actor)` | Enforces **SoD-8** (`grn.received_by_user_id != actor.user_id`), requires all non-`PASS` and spot-check images reviewed, transitions to `REVIEWED`, logs `WELD_SCREENING_COMPLETE` |
| `get_image_file_path(image_id)` | Path-traversal guarded resolution under `ML_ARTIFACTS_DIR` for authenticated streaming (`GET /weld-images/{id}/file`) |
| `get_stats()` / `get_feedback_jsonl()` | Live human-AI agreement counts (suppressing percentages when `n < 30`) and JSONL retraining export |

## Repository layer (brief)

`app/quality/inspection/repository.py` (`QualityInspectionRepository`) is a thin
`BaseRepository[ModelType]` subclass (see [shared kernel](../shared/LOW_LEVEL_DESIGN.md)) adding
`count_for_year` and `get_by_grn` beyond generic CRUD. No business rules live here — see
`QualityInspectionService` above for those.
