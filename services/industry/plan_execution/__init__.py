"""生产计划执行包的公开出口：重导出执行全链路符号与原单模块兼容语义。

生产计划执行 — 倒计时 / 材料校验扣减 / 蓝图绑定占用消耗 / 完成入库

把「生产计划」从静态排产升级为可执行产线追踪：
  pending ──启动──▶ in_progress ──倒计时到期──▶ ready ──完成──▶ completed
  本模块只做纯逻辑与参数化 SQL，不依赖任何 UI；DB 经 get_container().db 访问。
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

from core.constants import (
    PLAN_LOCKED_STATUSES,
    PLAN_RUNNING_STATUSES,
    PLAN_STATUS_PENDING,
    PLAN_TERMINAL_STATUSES,
)
from core.logger import log
from services.industry.plan_bp_binding import (
    _auto_bind_blueprints,
    _available_blueprint_options,
    _binding_hangar_mismatch,
    _binding_line_capacity,
    _binding_shortfall,
    _blueprint_capable,
    _blueprint_kind_violation,
    _bp_available_runs,
    _bp_per_copy_runs,
    _clear_plan_bindings,
    _load_plan_binding_context,
    _occupied_ids,
    _placeholders,
    _plan_activity,
    _split_bpc_consumption,
    bind_blueprint,
    bind_blueprints,
    bind_blueprints_many,
    binding_line_need,
    binding_shortfall,
    blueprint_line_capacity,
    consume_bpc_runs,
    ensure_plan_auto_bind,
    existing_blueprint_ids,
    find_available_blueprints,
    get_occupied_blueprint_ids,
    get_plan_binding_state,
    get_plan_blueprints,
    get_plan_runs_map,
    get_running_occupied_blueprint_ids,
    misplaced_bound_blueprints,
    move_bindings,
    plan_blueprint_ready,
    release_blueprint,
    resync_plan_bindings,
)
from services.industry.plan_execution.cancel import cancel_plan, reset_plan_for_reuse
from services.industry.plan_execution.complete import complete_plan
from services.industry.plan_execution.research_output import (
    _deposit_research_output,
    _expected_bpc_cost_per_run,
    _improve_bound_bpo_level,
    _input_blueprint_me_te,
    output_per_run,
)
from services.industry.plan_execution.runtime import (
    _TIME_FMT,
    _now_str,
    _snapshot_total,
    expire_overdue_plans,
    parse_cost_snapshot,
    remaining_seconds,
)
from services.industry.plan_execution.start import (
    _rollback_split,
    start_plan,
    start_plan_batch,
    start_plan_partial,
)
from services.industry.plan_execution.subitems import (
    _child_reference_mother_ids,
    _load_plan_row,
    _no_other_active_mother,
    _subitem_snapshot_entries,
    remove_completed_children,
    snapshot_subitem_costs,
)
from services.industry.plan_start_gate import (
    _MATERIAL_HANGAR_MISSING,
    _START_STATUS_REJECTIONS,
    MaterialRequirementError,
    _active_plans_for_material_check,
    _has_pending_children,
    _pending_children_output_by_type,
    _plan_status,
    aggregate_material_requirements,
    check_materials,
    deduct_materials,
    get_plans_for_mat_hangar,
    material_requirements,
    preview_partial_start,
)
from services.storage.blueprint_reader import get_blueprint_products

__all__ = [
    "MaterialRequirementError",
    "PLAN_LOCKED_STATUSES",
    "PLAN_RUNNING_STATUSES",
    "PLAN_STATUS_PENDING",
    "PLAN_TERMINAL_STATUSES",
    "UTC",
    "_MATERIAL_HANGAR_MISSING",
    "_START_STATUS_REJECTIONS",
    "_TIME_FMT",
    "_active_plans_for_material_check",
    "_auto_bind_blueprints",
    "_available_blueprint_options",
    "_binding_hangar_mismatch",
    "_binding_line_capacity",
    "_binding_shortfall",
    "_blueprint_capable",
    "_blueprint_kind_violation",
    "_bp_available_runs",
    "_bp_per_copy_runs",
    "_child_reference_mother_ids",
    "_clear_plan_bindings",
    "_container",
    "_deposit_research_output",
    "_expected_bpc_cost_per_run",
    "_has_pending_children",
    "_improve_bound_bpo_level",
    "_input_blueprint_me_te",
    "_load_plan_binding_context",
    "_load_plan_row",
    "_no_other_active_mother",
    "_now_str",
    "_occupied_ids",
    "_pending_children_output_by_type",
    "_placeholders",
    "_plan_activity",
    "_plan_status",
    "_rollback_split",
    "_snapshot_total",
    "_split_bpc_consumption",
    "_subitem_snapshot_entries",
    "aggregate_material_requirements",
    "bind_blueprint",
    "bind_blueprints",
    "bind_blueprints_many",
    "binding_line_need",
    "binding_shortfall",
    "blueprint_line_capacity",
    "cancel_plan",
    "check_materials",
    "complete_plan",
    "consume_bpc_runs",
    "datetime",
    "deduct_materials",
    "ensure_plan_auto_bind",
    "existing_blueprint_ids",
    "expire_overdue_plans",
    "find_available_blueprints",
    "get_blueprint_products",
    "get_occupied_blueprint_ids",
    "get_plan_binding_state",
    "get_plan_blueprints",
    "get_plan_runs_map",
    "get_plans_for_mat_hangar",
    "get_running_occupied_blueprint_ids",
    "json",
    "log",
    "material_requirements",
    "misplaced_bound_blueprints",
    "move_bindings",
    "output_per_run",
    "parse_cost_snapshot",
    "plan_blueprint_ready",
    "preview_partial_start",
    "release_blueprint",
    "remaining_seconds",
    "remove_completed_children",
    "reset_plan_for_reuse",
    "resync_plan_bindings",
    "snapshot_subitem_costs",
    "start_plan",
    "start_plan_batch",
    "start_plan_partial",
    "timedelta",
]


def _container():
    from core.container import get_container

    return get_container()
