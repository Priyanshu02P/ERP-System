# Low-Level Design — Maintenance (`app/maintenance/`)

> Part of the module-wise low-level design set. See
> [`../../HIGH_LEVEL_ARCHITECTURE.md`](../../HIGH_LEVEL_ARCHITECTURE.md) for how this fits together,
> and [`../../BUSINESS_DECISIONS.md`](../../BUSINESS_DECISIONS.md) §12 for why alerts are
> deduplicated, confidence-gated, and wired into Procurement spare-part PRs without auto-approval.

Small predictive-maintenance domain added by Spec P3: **Machine → Health Snapshot → Alert → Work Order → Spare-Part Draft PR**.

| Subdomain | Files |
|---|---|
| `machine/` | `models.py` (`Machine`, `MachineSparePart`), `schemas.py`, `repository.py`, `service.py` (`MachineService`), `api.py` |
| `health/` | `models.py` (`MachineHealthSnapshot`), `schemas.py`, `repository.py`, `service.py` (`HealthService`), `api.py` |
| `alert/` | `models.py` (`MaintenanceAlert`), `schemas.py`, `repository.py`, `service.py` (`AlertService`), `api.py` |
| `work_order/` | `models.py` (`MaintenanceWorkOrder`), `schemas.py`, `repository.py`, `service.py` (`WorkOrderService`), `api.py` |

## `MachineService` (`app/maintenance/machine/service.py`)

| Method | Purpose |
|---|---|
| `list_machines()` / `get_machine(id)` | Returns machines enriched with latest snapshot metrics and active alert status |
| `create_machine(...)` / `update_machine(...)` | Master CRUD (`machine:write`) |
| `get_spare_parts(id)` / `set_spare_parts(id, items)` | Configures `MachineSparePart` BOM quantities linked to `Product` |
| `advance_replay(id, cycles, actor)` | Requires `provider=REPLAY`, caps step at `maint_replay_max_step`, reads trajectory CSV row safely under `ML_ARTIFACTS_DIR`, records snapshot, evaluates alert, logs `MACHINE_REPLAY_ADVANCE` |
| `reset_post_service_health(id)` | Swaps to `post_service_trajectory_ref` at cycle 1 and records a healthy `LOW` snapshot on work order completion |

## `HealthService` (`app/maintenance/health/service.py`)

| Method | Purpose |
|---|---|
| `compute_tier(rul_pred, p_fail_30)` *(static)* | Inclusive thresholds: `CRITICAL` (`p >= 0.75` or `RUL <= 15`), `HIGH` (`p >= 0.40` or `RUL <= 30`), `MODERATE` (`p >= 0.15` or `RUL <= 60`), else `LOW` |
| `compute_confidence(rul_spread)` *(static)* | `HIGH` (`spread <= 10`), `MEDIUM` (`<= 20`), `LOW` (`> 20`) |
| `record_snapshot(...)` | Persists `MachineHealthSnapshot` with derived tier/confidence and `is_simulated` |
| `get_latest(...)` / `get_history(...)` | Masks `rul_true` unless `reveal_ground_truth=True` and `machine:write` is held |

## `AlertService` (`app/maintenance/alert/service.py`)

| Method | Purpose |
|---|---|
| `evaluate_snapshot(machine, snapshot)` | Opens `MA-{year}-{00001}` when tier >= `maint_alert_min_tier`; deduplicates to at most one non-terminal alert per machine; escalates in place; **low confidence sets `needs_verification=True` and never auto-escalates to `CRITICAL`** |
| `acknowledge(alert_id, actor)` | `OPEN -> ACKNOWLEDGED`, server-derived actor, logs `MAINT_ALERT_ACK` |
| `dismiss(alert_id, reason, actor)` | Requires descriptive reason; `CRITICAL` transitions to `DISMISSAL_PROPOSED` (`MAINT_ALERT_DISMISS_PROPOSE`), others to `DISMISSED` |
| `approve_dismissal(alert_id, actor)` | Enforces **SoD-7** (`dismiss_proposed_by_user_id != actor.user_id`), transitions `DISMISSAL_PROPOSED -> DISMISSED`, logs `MAINT_ALERT_DISMISS_APPROVE` |

## `WorkOrderService` (`app/maintenance/work_order/service.py`)

| Method | Purpose |
|---|---|
| `create_work_order(data, actor)` | Creates `MWO-{year}-{00001}` in `PLANNED` (`MWO_CREATE`); moves linked alert to `WO_CREATED` |
| `start_work_order(wo_id, actor)` | `PLANNED -> IN_PROGRESS`, sets machine `MAINTENANCE`, logs `MWO_START` |
| `complete_work_order(wo_id, notes, actor)` | Marks WO `COMPLETED`, resolves active alert, sets machine `ACTIVE`, calls `MachineService.reset_post_service_health()`, logs `MWO_COMPLETE` |
| `create_spare_parts_requisition(wo_id, actor)` | Computes `max(0, qty_per_service - available_ok_stock)` per spare part and calls `PurchaseRequisitionService.create_pr()` (`DRAFT` status; **SoD-9** enforced on PR approval) |
| `get_kpis()` | Aggregates open alerts by tier, machines at `HIGH+`, mean RUL of `HIGH+`, open/overdue WOs |
