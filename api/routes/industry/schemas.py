"""工业生产路由共享的常量、Pydantic 模型与跨路由 helper。"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from core.constants import (
    PLAN_AWAITING_STATUSES,
    PLAN_RUNNING_STATUSES,
    PLAN_STATUS_PENDING,
    PLAN_TERMINAL_STATUSES,
)
from services.industry import (
    plan_job_kinds,
)

from .._i18n_text import is_english
from .._i18n_text import text as t
from .schemas_helpers import (
    _collect_group_plans_for_ids,
    _compute_occupancy_payload,
    _compute_subitem_costs,
    _display_procurement_name,
    _estimate_total_char_mfg_slots,
    _load_plan_or_404,
    _material_needs_map,
    _recalculate_active_plans,
    _recalculate_plan_metrics_safe,
)

_STATUS_FILTERS: dict[str, frozenset[str]] = {
    "待排": frozenset({PLAN_STATUS_PENDING}),
    "运行中": frozenset(PLAN_RUNNING_STATUSES),
    "待下线": frozenset(PLAN_AWAITING_STATUSES),
    "已完成": frozenset(PLAN_TERMINAL_STATUSES),
}


_RESEARCH_ACTIVITY_MAP: dict[str, str] = {
    "copying": "copying",
    "invention": "invention",
    "research_material": "researching_material_efficiency",
    "research_time": "researching_time_efficiency",
    "researching_material_efficiency": "researching_material_efficiency",
    "researching_time_efficiency": "researching_time_efficiency",
}


_ACTIVITY_LABELS: dict[str, str] = {
    "manufacturing": "制造",
    "reaction": "反应",
    "copying": "拷贝",
    "invention": "发明",
    "researching_material_efficiency": "ME研究",
    "researching_time_efficiency": "TE研究",
}

_ACTIVITY_LABELS_EN: dict[str, str] = {
    "manufacturing": "Manufacturing",
    "reaction": "Reaction",
    "copying": "Copying",
    "invention": "Invention",
    "researching_material_efficiency": "ME research",
    "researching_time_efficiency": "TE research",
}


_PRICE_TYPES: tuple[dict[str, str], ...] = (
    {"value": "sell", "label": "卖单"},
    {"value": "buy", "label": "买单"},
)

_PRICE_TYPES_EN: tuple[dict[str, str], ...] = (
    {"value": "sell", "label": "Sell order"},
    {"value": "buy", "label": "Buy order"},
)


_LOCKED_EDIT_FIELDS: frozenset[str] = frozenset(
    {
        "runs",
        "parallels",
        "me_level",
        "te_level",
        "char_name",
        "facility",
        "mat_hub",
        "sell_hub",
        "mat_hangar_id",
        "decryptor_type_id",
        "success_rate",
    }
)


_ZERO_COST_STATUSES: frozenset[str] = frozenset({"no_price", "no_blueprint", "no_materials"})


_LAUNCHER_STATUS_LABELS: dict[str, str] = {
    "pending": "待生产",
    "in_progress": "生产中",
    "running": "生产中",
    "ready": "待下线",
    "completed": "已完成",
    "done": "已完成",
}

_LAUNCHER_STATUS_LABELS_EN: dict[str, str] = {
    "pending": "Pending",
    "in_progress": "In production",
    "running": "In production",
    "ready": "Ready to deliver",
    "completed": "Completed",
    "done": "Completed",
}


_LAUNCHER_BLOCK_SHORT_LABELS: dict[str, str] = {
    "status_running": "生产中",
    "status_done": "已完成",
    "status_other": "不可启动",
    "no_mat_hangar": "未设材料库",
    "material_short": "材料不够",
    "blueprint_missing": "缺蓝图",
    "blueprint_short": "缺蓝图",
    "children_running": "子项运行中",
    "waiting_children": "等子项",
}

_LAUNCHER_BLOCK_SHORT_LABELS_EN: dict[str, str] = {
    "status_running": "In production",
    "status_done": "Completed",
    "status_other": "Cannot start",
    "no_mat_hangar": "No material hangar",
    "material_short": "Not enough materials",
    "blueprint_missing": "Missing blueprint",
    "blueprint_short": "Missing blueprint",
    "children_running": "Child plans running",
    "waiting_children": "Waiting for children",
}


_BP_NEED_KIND_TEXT: dict[str, str] = {
    plan_job_kinds.RULE_BPC_RUNS: "蓝图拷贝",
    plan_job_kinds.RULE_BPO_ONLY: "蓝图原本",
}

_BP_NEED_KIND_TEXT_EN: dict[str, str] = {
    plan_job_kinds.RULE_BPC_RUNS: "Blueprint copy",
    plan_job_kinds.RULE_BPO_ONLY: "Blueprint original",
}


_BP_EMPTY_KIND_TEXT: dict[str, str] = {
    plan_job_kinds.RULE_BPC_RUNS: "（BPC 拷贝）",
    plan_job_kinds.RULE_BPO_ONLY: "（BPO 原本）",
}

_BP_EMPTY_KIND_TEXT_EN: dict[str, str] = {
    plan_job_kinds.RULE_BPC_RUNS: " (BPC copy)",
    plan_job_kinds.RULE_BPO_ONLY: " (BPO original)",
}


def _activity_label(activity: str) -> str:
    """作业类型显示名（按当前语言）。"""
    labels = _ACTIVITY_LABELS_EN if is_english() else _ACTIVITY_LABELS
    return labels.get(activity, activity)


def _price_types() -> tuple[dict[str, str], ...]:
    """价格类型选项（按当前语言）。"""
    return _PRICE_TYPES_EN if is_english() else _PRICE_TYPES


def _launcher_status_label(status: str) -> str:
    """启动器状态短标签（按当前语言）。"""
    labels = _LAUNCHER_STATUS_LABELS_EN if is_english() else _LAUNCHER_STATUS_LABELS
    return labels.get(status, "")


def _launcher_block_short_label(code: str | None) -> str:
    """启动器阻塞原因短标签（按当前语言）。"""
    labels = _LAUNCHER_BLOCK_SHORT_LABELS_EN if is_english() else _LAUNCHER_BLOCK_SHORT_LABELS
    return labels.get(code or "", "")


def _bp_need_kind_text(rule: str) -> str:
    """蓝图缺口所需类型文案（按当前语言）。"""
    labels = _BP_NEED_KIND_TEXT_EN if is_english() else _BP_NEED_KIND_TEXT
    return labels.get(rule, t("蓝图", "Blueprint"))


def _bp_empty_kind_text(rule: str) -> str:
    """蓝图库为空时的类型后缀（按当前语言）。"""
    labels = _BP_EMPTY_KIND_TEXT_EN if is_english() else _BP_EMPTY_KIND_TEXT
    return labels.get(rule, "")


_BIG_INFINITY = 10**15


class PlanCreateRequest(BaseModel):
    product_type_id: int = Field(gt=0)
    product_name: str = ""
    blueprint_type_id: int | None = None
    activity: str = "manufacturing"
    runs: int = Field(default=1, ge=1, le=100000)
    parallels: int = Field(default=1, ge=1, le=1000)
    me_level: int = Field(default=0, ge=0, le=10)
    te_level: int = Field(default=0, ge=0, le=20)
    char_name: str = ""
    mat_hub: str = "Jita"
    sell_hub: str = "Jita"
    facility: str = ""
    hangar_id: int | None = None
    mat_hangar_id: int | None = None
    deposit_hangar_id: int | None = None
    solar_system_id: int | None = None
    decryptor_type_id: int | None = None
    success_rate: float | None = None
    research_target_level: int = 0
    current_level: int = 0
    notes: str = ""


class PlanPatchRequest(BaseModel):
    runs: int | None = Field(default=None, ge=1, le=100000)
    parallels: int | None = Field(default=None, ge=1, le=1000)
    me_level: int | None = Field(default=None, ge=0, le=10)
    te_level: int | None = Field(default=None, ge=0, le=20)
    char_name: str | None = None
    facility: str | None = None
    mat_hub: str | None = None
    sell_hub: str | None = None
    mat_hangar_id: int | None = None
    deposit_hangar_id: int | None = None
    materials_ready: bool | int | None = None
    decryptor_type_id: int | None = None
    success_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    notes: str | None = None


class PlanStatusRequest(BaseModel):
    action: Literal["start", "revert", "complete", "finish", "partial_start", "reset_for_reuse"]
    lines: int | None = Field(default=None, ge=1, le=1000)
    mat_hangar_id: int | None = None
    deposit_hangar_id: int | None = None
    char_name: str | None = None
    facility: str | None = None
    allow_short: bool = False
    allow_bp_short: bool = False
    actual_output_runs: int | None = Field(default=None, ge=0)
    actual_bpc_count: int | None = Field(default=None, ge=0)


class StartableFillItem(BaseModel):
    product_type_id: int = Field(gt=0)
    name: str = ""
    blueprint_type_id: int | None = None
    me_level: int = Field(default=0, ge=0, le=10)
    te_level: int = Field(default=0, ge=0, le=20)
    runs: int = Field(ge=1, le=100000)
    parallels: int = Field(default=1, ge=1, le=1000)


class StartableFillRequest(BaseModel):
    items: list[StartableFillItem] = Field(default_factory=list)
    hangar_id: int | None = None
    deposit_hangar_id: int | None = None
    char_name: str = ""


class PriceSettingsPatchRequest(BaseModel):
    mat_hub: str | None = None
    mat_price_type: Literal["sell", "buy", "tiered"] | None = None
    mat_mult: float | None = Field(default=None, gt=0, le=100)
    prod_hub: str | None = None
    prod_price_type: Literal["sell", "buy"] | None = None
    prod_mult: float | None = Field(default=None, gt=0, le=100)
    buy_order_broker_pct: float | None = Field(default=None, ge=0, le=10)
    min_buy_net_save_pct: float | None = Field(default=None, ge=0, le=50)
    min_buy_net_save_isk: float | None = Field(default=None, ge=0, le=1_000_000_000)
    min_make_save_pct: float | None = Field(default=None, ge=0, le=50)
    min_make_save_isk: float | None = Field(default=None, ge=0, le=1_000_000_000)
    target_child_hours: float | None = Field(default=None, ge=0, le=720)
    bp_reuse_strategy: Literal["slot_saver", "speed", "clear_scraps"] | None = None
    recalculate: bool = True


class RefreshPricesRequest(BaseModel):
    fetch_remote: bool = False
    regions: list[str] | None = None


class BlueprintBindingRequest(BaseModel):
    blueprint_ids: list[int] = Field(default_factory=list)
    force_reclaim: bool = False
    runs_by_bp: dict[str, int] | None = None
    sync_parallels: bool = False


class ScheduleLinesRequest(BaseModel):
    mode: Literal["manual", "by_blueprints", "by_hours"] = "manual"
    parallels: int | None = Field(default=None, ge=1, le=1000)
    runs: int | None = Field(default=None, ge=1, le=100000)
    target_hours: float | None = Field(default=None, ge=0.0, le=8760.0)
    auto_bind: bool = True


class TargetChildHoursPatchRequest(BaseModel):
    target_child_hours: float = Field(ge=0.0, le=8760.0)


class DecomposePreviewRequest(BaseModel):
    mat_hangar_id: int | None = None


class DecomposeApplyRequest(BaseModel):
    group_number: int | None = Field(default=None, ge=1)
    removed_type_ids: list[int] = Field(default_factory=list)


class DecomposeBatchPreviewRequest(BaseModel):
    plan_ids: list[int] = Field(default_factory=list)


class DecomposeBatchApplyRequest(BaseModel):
    plan_ids: list[int] = Field(default_factory=list)
    removed_type_ids: list[int] = Field(default_factory=list)


class ChildParallelOverrideItem(BaseModel):
    plan_id: int = Field(gt=0)
    parallels: int = Field(ge=1, le=1000)


class ChildParallelPreviewRequest(BaseModel):
    overrides: list[ChildParallelOverrideItem] = Field(default_factory=list)
    plan_ids: list[int] = Field(default_factory=list)


class ChildParallelApplyRequest(BaseModel):
    updates: list[ChildParallelOverrideItem] = Field(default_factory=list)
    plan_ids: list[int] = Field(default_factory=list)


class MassParallelRequest(BaseModel):
    plan_ids: list[int] = Field(default_factory=list)
    mode: Literal["lines", "duration", "days"] = "lines"
    param: int = Field(default=10, ge=1, le=3650)
    scope: Literal["children", "mothers", "all"] = "children"
    respect_blueprints: bool = False
    auto_bind: bool = True
    slot_cap_mode: Literal["none", "free_running", "total_slots"] = "none"
    auto_assign_chars: bool = False
    overrides: dict[str, int] | None = None


class AutoAssignCharsRequest(BaseModel):
    plan_ids: list[int] = Field(default_factory=list)
    only_unassigned: bool = True


class BpStrategyPatchRequest(BaseModel):
    bp_reuse_strategy: Literal["slot_saver", "speed", "clear_scraps"] | None = None
    ignore_tiny_scraps: bool | None = None


class CompletePreflightRequest(BaseModel):
    plan_ids: list[int] = Field(default_factory=list)


class CompleteBatchItem(BaseModel):
    plan_id: int = Field(gt=0)
    deposit_hangar_id: int | None = None


class InventionOutcomePayload(BaseModel):
    actual_bpc_count: int = Field(ge=0)
    actual_output_runs: int = Field(ge=0)


class CompleteBatchRequest(BaseModel):
    items: list[CompleteBatchItem] = Field(default_factory=list)
    plan_ids: list[int] = Field(default_factory=list)
    default_deposit_hangar_id: int | None = None
    deposit_hangar_id: int | None = None
    allow_bp_short: bool = False
    outcomes: dict[str, InventionOutcomePayload] = Field(default_factory=dict)


class ProcurementWalletImportRequest(BaseModel):
    text: str = ""
    hangar_id: int | None = None
    items: list[dict[str, Any]] | None = None


class PricingOverrideRequest(BaseModel):
    type_id: int
    order_type: str | None = None


class DecisionApplyRequest(BaseModel):
    make_type_ids: list[int] = Field(default_factory=list)
    is_manual: bool = True


class MinSavePctRequest(BaseModel):
    min_save_pct: float = Field(ge=0.0, le=50.0)


__all__ = [
    "_collect_group_plans_for_ids",
    "_compute_occupancy_payload",
    "_compute_subitem_costs",
    "_display_procurement_name",
    "_estimate_total_char_mfg_slots",
    "_load_plan_or_404",
    "_material_needs_map",
    "_recalculate_active_plans",
    "_recalculate_plan_metrics_safe",
]
