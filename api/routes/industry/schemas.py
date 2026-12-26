"""工业生产路由共享的常量、Pydantic 模型与跨路由 helper。"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from core.constants import (
    PLAN_AWAITING_STATUSES,
    PLAN_RUNNING_STATUSES,
    PLAN_STATUS_PENDING,
    PLAN_TERMINAL_STATUSES,
)
from core.container import get_container
from core.logger import log
from services.industry import (
    industry_dialog_queries,
    launcher_service,
    plan_decompose,
    plan_job_kinds,
    plan_service,
)
from services.infra import name_resolver, user_settings
from services.storage import inventory_manager

from .._i18n_text import is_english
from .._i18n_text import text as t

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


def _display_procurement_name(row: dict[str, Any]) -> str:
    return str(row.get("name") or row.get("type_name") or row.get("type_id") or "")


def _load_plan_or_404(plan_id: int) -> dict[str, Any]:
    plan = get_container().plan_repo.get_by_id(plan_id)
    if not plan:
        raise HTTPException(
            status_code=404,
            detail=t(f"计划 #{plan_id} 不存在", f"Plan #{plan_id} not found"),
        )
    row = dict(plan)
    with get_container().db.connect("ref") as ref_conn:
        name_resolver.localize_stored_item_names(ref_conn, [row], id_key="product_type_id", name_key="product_name")
    return row


def _compute_occupancy_payload(plans: list[dict[str, Any]], *, planned: bool = False) -> dict[str, Any]:
    from services.esi.char_capacity import (
        CAPACITY_LINE_MANUFACTURING as CAPACITY_LINE_MFG,
    )
    from services.esi.char_capacity import (
        CAPACITY_LINE_REACTION,
        CAPACITY_LINE_RESEARCH,
        LINE_TYPES,
        PLANNED_STATUSES,
        capacity_line_for_category,
        char_line_usage,
        line_label,
    )
    from services.esi.char_config_resolver import get_character_list

    if planned:
        per_char, line_caps = char_line_usage(plans, statuses=PLANNED_STATUSES)
        ready_counts: dict[tuple[str, str], int] = {}
        for p in plans:
            if str(p.get("status") or "").lower() == "ready":
                cname = str(p.get("char_name") or "").strip()
                lkey = capacity_line_for_category(str(p.get("category") or ""))
                ready_counts[(cname, lkey)] = ready_counts.get((cname, lkey), 0) + 1
        max_cap = max((int(v) for v in (line_caps or {}).values()), default=0)
        rows: list[dict[str, Any]] = []
        usage: dict[str, dict[str, list[int]]] = {}
        active_total = 0
        max_total = 0
        ready_total = 0
        for cname, per_line in per_char:
            lines_list: list[dict[str, Any]] = []
            usage[cname] = {}
            char_ready = 0
            char_active = 0
            char_over = 0
            for lkey in LINE_TYPES:
                active, maximum = per_line.get(lkey, (0, 0))
                active_i = int(active)
                maximum_i = int(maximum)
                r_cnt = int(ready_counts.get((cname or "", lkey), 0))
                active_total += active_i
                max_total += maximum_i
                char_active += active_i
                char_ready += r_cnt
                ready_total += r_cnt
                if maximum_i > 0 and active_i > maximum_i:
                    char_over += active_i - maximum_i
                if maximum_i > max_cap:
                    max_cap = maximum_i
                usage[cname][lkey] = [active_i, maximum_i]
                lines_list.append(
                    {
                        "line": lkey,
                        "label": line_label(lkey),
                        "active": active_i,
                        "max": maximum_i,
                        "free": max(maximum_i - active_i, 0),
                        "ready": r_cnt,
                    }
                )
            if char_over > 0:
                status_text = t(f"超员 +{char_over}", f"Over capacity +{char_over}")
                status_token = "ACCENT_RED"
            elif char_active == 0:
                status_text = t("空闲", "Idle")
                status_token = "ACCENT_GREEN"
            else:
                status_text = t("已规划", "Planned")
                status_token = "PRIMARY"
            rows.append(
                {
                    "name": cname,
                    "char_name": cname,
                    "statusText": status_text,
                    "statusToken": status_token,
                    "ready": char_ready,
                    "cap": max_cap,
                    "lines": lines_list,
                }
            )
        for row in rows:
            row["cap"] = max_cap
        summary = t(
            f"{len(per_char)} 人物 · 已规划 {active_total}/{max_total}",
            f"{len(per_char)} characters · planned {active_total}/{max_total}",
        )
        if ready_total:
            summary += t(f" · 待下线 {ready_total}", f" · ready to complete {ready_total}")
        return {
            "summary": summary,
            "slot_total": max_total,
            "active_total": active_total,
            "ready": ready_total,
            "cap": max_cap,
            "rows": rows,
            "usage": usage,
        }

    chars = get_character_list()
    line_types = (CAPACITY_LINE_MFG, CAPACITY_LINE_REACTION, CAPACITY_LINE_RESEARCH)
    usage_snap, rows_snap, summary_snap, slot_total = launcher_service.compute_occupancy_snapshot(
        plans, chars, line_types
    )
    return {"summary": summary_snap, "slot_total": slot_total, "rows": rows_snap, "usage": usage_snap}


def _material_needs_map(metrics: dict[str, Any], total_mult: int) -> dict[int, float]:
    out: dict[int, float] = {}
    for mat in metrics.get("materials", []) or []:
        mid = mat.get("type_id")
        if not mid:
            continue
        need = mat.get("total_qty")
        if need is None:
            need = (mat.get("qty", 0) or 0) * total_mult
        out[int(mid)] = float(need)
    return out


def _compute_subitem_costs(
    group_number: int,
    deeper_than: int,
    char_config: dict[str, Any],
    *,
    price_type_mat: str | None = None,
    price_type_prod: str | None = None,
    mat_mult: float = 1.0,
    prod_mult: float = 1.0,
    need_by_type: dict[int, float] | None = None,
) -> dict[int, Any]:
    from services.industry.plan_metrics import (
        SubitemCost,
        adjust_mother_metrics,
        child_manufacturing_cost,
        mother_subitem_cost_map,
    )
    from services.storage.blueprint_reader import plan_output_qty

    c = get_container()
    rows = industry_dialog_queries.get_subitem_plans(c.db, group_number, deeper_than)
    if not rows:
        return {}
    for p in rows:
        p["group_id"] = p.get("group_number", 0)
        p["child_level"] = p.get("sub_level", 0)

    svc = c.scoring_service()
    base: dict[int, tuple[dict[str, Any], dict[str, Any]]] = {}
    for p in rows:
        base[int(p.get("id") or 0)] = (
            p,
            svc.calculate_plan_metrics(
                p,
                char_config,
                price_type_mat=price_type_mat,
                price_type_prod=price_type_prod,
                mat_mult=mat_mult,
                prod_mult=prod_mult,
            ),
        )

    output_qty: dict[int, int] = {}
    with c.db.connect("bp", "ref") as conn:
        for p in rows:
            qty = plan_output_qty(conn, p)
            if qty > 0:
                output_qty[int(p.get("id") or 0)] = qty

    costs: dict[int, float] = {}
    for p in sorted(rows, key=lambda r: -int(r.get("sub_level") or 0)):
        pid = int(p.get("id") or 0)
        metrics = base[pid][1]
        child_map = mother_subitem_cost_map(base, p, output_qty_by_plan=output_qty)
        if child_map:
            total_mult = max(int(p.get("runs") or 1), 1) * max(int(p.get("parallels") or 1), 1)
            adj_mat, _, _, _ = adjust_mother_metrics(metrics, child_map, total_mult)
            metrics = dict(metrics)
            metrics["material_cost"] = adj_mat
            base[pid] = (p, metrics)
        costs[pid] = child_manufacturing_cost(p, metrics)

    out: dict[int, SubitemCost] = {}
    for p in rows:
        pid = int(p.get("id") or 0)
        cost = costs.get(pid, 0.0)
        if cost <= 0:
            continue
        type_id = int(p.get("product_type_id") or 0)
        out_qty = output_qty.get(pid)
        if out_qty:
            out[type_id] = SubitemCost(unit_cost=cost / out_qty, covered_qty=float(out_qty))
            continue
        need = (need_by_type or {}).get(type_id)
        if need and need > 0:
            out[type_id] = SubitemCost(unit_cost=cost / need, covered_qty=None)
    return out


def _recalculate_plan_metrics_safe(plan: dict[str, Any]) -> dict[str, Any]:
    try:
        return plan_service.calculate_plan_metrics(
            {
                "product_type_id": plan.get("product_type_id"),
                "runs": int(plan.get("runs") or 1),
                "parallels": int(plan.get("parallels") or 1),
                "me": int(plan.get("me_level") or 0),
                "te": int(plan.get("te_level") or 0),
                "mat_hub": plan.get("mat_hub") or "Jita",
                "sell_hub": plan.get("sell_hub") or "Jita",
                "facility": plan.get("facility") or "",
                "char_name": plan.get("char_name") or "",
                "solar_system_id": plan.get("solar_system_id"),
            },
            char_name=str(plan.get("char_name") or ""),
        )
    except Exception:
        log.warning("重算计划指标失败 plan_id=%s", plan.get("id"), exc_info=True)
        return {}


def _estimate_total_char_mfg_slots() -> int:
    """从 char_config.json 估算多角色合计制造槽位（无配置时默认 11）。"""
    from services.esi import char_config_resolver

    try:
        chars = char_config_resolver.load_all_data().get("characters") or {}
        if not chars:
            return 11
        total = 0
        for cfg in chars.values():
            skills = (cfg or {}).get("skills") or {}
            mp = int(skills.get("Mass Production") or skills.get("3387") or 0)
            amp = int(skills.get("Advanced Mass Production") or skills.get("24625") or 0)
            total += max(1, 1 + mp + amp) if (mp or amp) else 11
        return max(1, total)
    except Exception:
        return 11


def _recalculate_active_plans(db: Any) -> tuple[int, list[str]]:
    """按当前价格设置重算全部活跃计划的经济指标并写回数据库（跳过估值失败全零结果）。"""
    from services.esi.char_config_resolver import resolve_char_config

    c = get_container()
    ps = user_settings.get_price_settings()
    mat_price_type = str(ps.get("mat_price_type") or "sell")
    prod_price_type = str(ps.get("prod_price_type") or "sell")
    mat_mult = float(ps.get("mat_mult") or 1.0)
    prod_mult = float(ps.get("prod_mult") or 1.0)
    mat_hub = str(ps.get("mat_hub") or "Jita")
    prod_hub = str(ps.get("prod_hub") or "Jita")

    plans = plan_service.load_plans("全部")
    active = [p for p in plans if str(p.get("status") or "").lower() not in PLAN_TERMINAL_STATUSES]
    if not active:
        return 0, []

    mothers_by_id: dict[int, dict[str, Any]] = {}
    mothers_by_group: dict[int, dict[str, Any]] = {}
    for row in plans:
        if int(row.get("sub_level") or 0) == 0:
            rid = int(row.get("id") or 0)
            if rid:
                mothers_by_id[rid] = row
            gid = int(row.get("group_number") or 0)
            if gid > 0 and gid not in mothers_by_group:
                mothers_by_group[gid] = row

    inv_map = inventory_manager.get_inventory_cost_map(db)
    char_cache: dict[str, dict[str, Any]] = {}
    svc = c.scoring_service()
    updated = 0
    failed: list[str] = []

    for p in active:
        pid = int(p.get("id") or 0)
        if not pid:
            continue
        pname = str(p.get("product_name") or pid)
        plan_facility = str(p.get("facility") or "").strip()
        plan_char = str(p.get("char_name") or "").strip()
        backfill_fields: dict[str, Any] = {}
        if int(p.get("sub_level") or 0) > 0 and str(p.get("status") or "").lower() == PLAN_STATUS_PENDING:
            mother: dict[str, Any] | None = None
            raw_sources = str(p.get("source_mother_ids") or "").strip()
            if raw_sources:
                first_sid = raw_sources.split(",")[0].strip()
                if first_sid.isdigit():
                    mother = mothers_by_id.get(int(first_sid))
            if mother is None:
                gid = int(p.get("group_number") or 0)
                if gid > 0:
                    mother = mothers_by_group.get(gid)
            if mother is not None:
                if not plan_facility and str(mother.get("facility") or "").strip():
                    plan_facility = str(mother.get("facility") or "").strip()
                    backfill_fields["facility"] = plan_facility
                if not plan_char and str(mother.get("char_name") or "").strip():
                    plan_char = str(mother.get("char_name") or "").strip()
                    backfill_fields["char_name"] = plan_char
        if plan_char not in char_cache:
            char_cache[plan_char] = (
                resolve_char_config(char_name=plan_char) if plan_char else resolve_char_config()
            ) or {}
        char_config = char_cache[plan_char]
        try:
            plan_input = {
                **p,
                "facility": plan_facility,
                "char_name": plan_char,
                "mat_hub": mat_hub,
                "sell_hub": prod_hub,
            }
            metrics = svc.calculate_plan_metrics(
                plan_input,
                char_config,
                price_type_mat=mat_price_type,
                price_type_prod=prod_price_type,
                mat_mult=mat_mult,
                prod_mult=prod_mult,
            )
            if not metrics or str(metrics.get("status") or "").lower() in _ZERO_COST_STATUSES:
                failed.append(pname)
                continue
            market_margin = float(metrics.get("margin") or 0.0)
            personal_margin = float(
                svc.calculate_personal_margin(
                    metrics,
                    inv_map,
                    runs=max(int(p.get("runs") or 1), 1),
                    parallels=max(int(p.get("parallels") or 1), 1),
                )
            )
            fields = {
                **backfill_fields,
                "profit": float(metrics.get("profit") or 0.0),
                "margin": market_margin,
                "score": float(metrics.get("score") or 0.0),
                "iskph": float(metrics.get("iskph") or 0.0),
                "material_cost": float(metrics.get("material_cost") or 0.0),
                "calculated_time": float(metrics.get("calculated_time") or 0.0),
                "daily_output": float(metrics.get("daily_output") or 0.0),
                "market_margin": market_margin,
                "personal_margin": personal_margin,
            }
            c.plan_repo.update(pid, **fields)
            updated += 1
        except Exception:
            log.warning("批量重算计划指标失败 plan_id=%s", pid, exc_info=True)
            failed.append(pname)
    return updated, failed


def _collect_group_plans_for_ids(
    all_plans: list[dict[str, Any]], plan_ids: list[int]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """按计划 ID 列表聚合相关组的 (parents, children)。"""
    wanted = {int(pid) for pid in plan_ids if pid}
    selected = [p for p in all_plans if int(p.get("id") or 0) in wanted]
    return plan_decompose.collect_group_members(all_plans, selected)


class PricingOverrideRequest(BaseModel):
    type_id: int
    order_type: str | None = None


class DecisionApplyRequest(BaseModel):
    make_type_ids: list[int] = Field(default_factory=list)
    is_manual: bool = True


class MinSavePctRequest(BaseModel):
    min_save_pct: float = Field(ge=0.0, le=50.0)
