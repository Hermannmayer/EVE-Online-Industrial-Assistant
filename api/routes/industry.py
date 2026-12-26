"""生产计划、启动占用、成本核算、汇总与待采购路由。"""

from __future__ import annotations

import heapq
import math
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from core.constants import (
    PLAN_AWAITING_STATUSES,
    PLAN_RUNNING_STATUSES,
    PLAN_STATUS_PENDING,
    PLAN_TERMINAL_STATUSES,
    TRADE_HUB_IDS,
    TRADE_HUBS,
)
from core.container import get_container
from core.logger import log
from services.industry import (
    bom_decision_service,
    bp_flow_planner,
    industry_dialog_queries,
    industry_plan_ops,
    industry_view_service,
    launcher_service,
    plan_aggregator,
    plan_completion_service,
    plan_decompose,
    plan_execution,
    plan_gantt,
    plan_job_kinds,
    plan_rebuild,
    plan_service,
    procurement_service,
    research_plans,
)
from services.infra import name_resolver, user_settings
from services.infra.event_bus import (
    EVENT_INVENTORY_CHANGED,
    EVENT_PLANS_CHANGED,
    EVENT_PRICES_UPDATED,
    get_event_bus,
)
from services.market import item_valuation_service
from services.storage import inventory_clipboard_service, inventory_manager

router = APIRouter()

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

_PRICE_TYPES: tuple[dict[str, str], ...] = (
    {"value": "sell", "label": "卖单"},
    {"value": "buy", "label": "买单"},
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

_BP_NEED_KIND_TEXT: dict[str, str] = {
    plan_job_kinds.RULE_BPC_RUNS: "蓝图拷贝",
    plan_job_kinds.RULE_BPO_ONLY: "蓝图原本",
}

_BP_EMPTY_KIND_TEXT: dict[str, str] = {
    plan_job_kinds.RULE_BPC_RUNS: "（BPC 拷贝）",
    plan_job_kinds.RULE_BPO_ONLY: "（BPO 原本）",
}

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
        raise HTTPException(status_code=404, detail=f"计划 #{plan_id} 不存在")
    return dict(plan)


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
                status_text = f"超员 +{char_over}"
                status_token = "ACCENT_RED"
            elif char_active == 0:
                status_text = "空闲"
                status_token = "ACCENT_GREEN"
            else:
                status_text = "已规划"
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
        summary = f"{len(per_char)} 人物 · 已规划 {active_total}/{max_total}"
        if ready_total:
            summary += f" · 待下线 {ready_total}"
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


@router.get("/plans")
def list_plans(
    status: str = Query(default="全部"),
    category: str = Query(default=""),
) -> dict[str, Any]:
    """读取生产计划（到期自动转 ready、父子树形排序、补齐 QML 20 列字段与状态栏统计）。"""
    c = get_container()
    try:
        plan_execution.expire_overdue_plans(c.db)
    except Exception:
        log.debug("同步到期运行中计划失败", exc_info=True)

    rows = plan_service.load_plans("全部")
    industry_view_service.annotate_material_status(rows)
    ordered = plan_service.group_and_sort_plans(rows)
    enriched = _enrich_plan_list_rows(ordered, c.db)

    if status == "全部" and not category:
        visible = enriched
    else:
        matched = industry_view_service.filter_visible_plans(enriched, status, category, _STATUS_FILTERS)
        has_shared_visible = any(
            int(r.get("group_id") or r.get("group_number") or 0) == -1 and not r.get("_synthetic") for r in matched
        )
        visible = [r for r in matched if not r.get("_synthetic") or has_shared_visible]

    stats = _compute_plan_stats(rows, c.db)
    return {"items": visible, "total": len(rows), "shown": len(visible), "stats": stats}


@router.post("/plans")
def create_plan(body: PlanCreateRequest) -> dict[str, Any]:
    """新增一条 pending 生产计划（支持制造/拷贝/发明/效率研究）并计算初始收益指标。"""
    c = get_container()
    eff_mat_hangar_id = body.mat_hangar_id if body.mat_hangar_id is not None else body.hangar_id
    eff_deposit_hangar_id = body.deposit_hangar_id
    research_activity = _RESEARCH_ACTIVITY_MAP.get(body.activity.strip().lower())

    if research_activity is not None:
        bp_tid = int(body.blueprint_type_id or body.product_type_id)
        bp_name = body.product_name.strip() or industry_dialog_queries.get_item_name(c.db, bp_tid) or str(bp_tid)
        plan_id = research_plans.create_research_plan(
            bp_tid,
            activity=research_activity,
            blueprint_name=bp_name,
            runs=body.runs,
            parallels=body.parallels,
            mat_hangar_id=eff_mat_hangar_id,
            deposit_hangar_id=eff_deposit_hangar_id,
            solar_system_id=body.solar_system_id,
            char_name=body.char_name,
            facility=body.facility,
            decryptor_type_id=body.decryptor_type_id,
            success_rate=body.success_rate,
            research_target_level=body.research_target_level,
            current_level=body.current_level,
            mat_hub=body.mat_hub,
            sell_hub=body.sell_hub,
        )
        if plan_id <= 0:
            raise HTTPException(status_code=500, detail="插入科研计划失败")
        if body.notes.strip():
            c.plan_repo.update(plan_id, notes=body.notes.strip())
        created = _load_plan_or_404(plan_id)
        get_event_bus().publish(
            EVENT_PLANS_CHANGED,
            {"action": "create", "plan_id": plan_id, "activity": research_activity},
        )
        return {"ok": True, "id": plan_id, "plan": created}

    resolved_pid = body.product_type_id
    if body.blueprint_type_id and body.activity == "manufacturing":
        try:
            bp_prod = c.db.query_one(
                "bp",
                "SELECT product_type_id FROM blueprint_products WHERE blueprint_type_id = ? AND activity = 'manufacturing' LIMIT 1",
                (body.blueprint_type_id,),
            )
            if bp_prod and bp_prod["product_type_id"]:
                resolved_pid = int(bp_prod["product_type_id"])
        except Exception:
            log.debug("解析蓝图成品失败 bp_tid=%s", body.blueprint_type_id, exc_info=True)
    product_name = body.product_name.strip()
    if not product_name:
        product_name = industry_dialog_queries.get_item_name(c.db, resolved_pid) or str(resolved_pid)

    metrics: dict[str, Any] = {}
    ps = user_settings.get_price_settings()
    try:
        metrics = plan_service.calculate_plan_metrics(
            {
                "product_type_id": resolved_pid,
                "runs": body.runs,
                "parallels": body.parallels,
                "me": body.me_level,
                "te": body.te_level,
                "mat_hub": body.mat_hub or ps.get("mat_hub") or "Jita",
                "sell_hub": body.sell_hub or ps.get("prod_hub") or "Jita",
                "facility": body.facility,
                "char_name": body.char_name,
                "solar_system_id": body.solar_system_id,
            },
            char_name=body.char_name,
            mat_price_type=str(ps.get("mat_price_type") or "tiered"),
            prod_price_type=str(ps.get("prod_price_type") or "sell"),
            mat_mult=float(ps.get("mat_mult") or 1.0),
            prod_mult=float(ps.get("prod_mult") or 1.0),
        )
    except Exception:
        log.warning("新增计划指标预计算失败 product_type_id=%s", body.product_type_id, exc_info=True)

    plan_id = plan_service.insert_plan(
        resolved_pid,
        product_name,
        {
            "runs": body.runs,
            "parallels": body.parallels,
            "me": body.me_level,
            "te": body.te_level,
            "char": body.char_name,
        },
        mat_hub=body.mat_hub,
        sell_hub=body.sell_hub,
        facility=body.facility,
        solar_system_id=body.solar_system_id,
        mat_hangar_id=eff_mat_hangar_id,
        deposit_hangar_id=eff_deposit_hangar_id,
        metrics=metrics,
    )
    if plan_id <= 0:
        raise HTTPException(status_code=500, detail="插入生产计划失败")

    if body.notes.strip():
        c.plan_repo.update(plan_id, notes=body.notes.strip())

    created = _load_plan_or_404(plan_id)
    get_event_bus().publish(
        EVENT_PLANS_CHANGED,
        {"action": "create", "plan_id": plan_id, "activity": body.activity},
    )
    return {"ok": True, "id": plan_id, "plan": created}


@router.patch("/plans/{plan_id}")
def update_plan(plan_id: int, body: PlanPatchRequest) -> dict[str, Any]:
    """编辑计划字段；运行中计划保护快照字段（仅允许备注/产出机库/备料勾选）。"""
    existing = _load_plan_or_404(plan_id)
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        return {"ok": True, "plan": existing, "updated": False}

    if "materials_ready" in updates and updates["materials_ready"] is not None:
        updates["materials_ready"] = 1 if bool(updates["materials_ready"]) else 0

    status_l = str(existing.get("status") or "").lower()
    if status_l in PLAN_RUNNING_STATUSES:
        changed_locked = [k for k in updates if k in _LOCKED_EDIT_FIELDS and updates[k] != existing.get(k)]
        if changed_locked:
            raise HTTPException(
                status_code=400,
                detail=f"生产中计划已锁定快照字段，不可修改: {', '.join(sorted(changed_locked))}",
            )
        for k in list(updates.keys()):
            if k in _LOCKED_EDIT_FIELDS:
                updates.pop(k, None)

    if not updates:
        return {"ok": True, "plan": existing, "updated": False}

    if "decryptor_type_id" in updates and "success_rate" not in updates:
        old_dec = int(existing.get("decryptor_type_id") or 0) or None
        new_dec = int(updates["decryptor_type_id"] or 0) or None
        updates["decryptor_type_id"] = new_dec
        if new_dec != old_dec:
            updates["success_rate"] = None

    c = get_container()
    c.plan_repo.update(plan_id, **updates)
    merged = {**existing, **updates}

    recalc_keys = {
        "runs",
        "parallels",
        "me_level",
        "te_level",
        "char_name",
        "facility",
        "mat_hub",
        "sell_hub",
        "decryptor_type_id",
        "success_rate",
    }
    if recalc_keys.intersection(updates.keys()):
        metrics = _recalculate_plan_metrics_safe(merged)
        status_code = str(metrics.get("status") or "").lower()
        if metrics and status_code not in _ZERO_COST_STATUSES:
            metric_fields = {
                k: metrics[k]
                for k in ("profit", "margin", "score", "iskph", "material_cost", "calculated_time", "daily_output")
                if k in metrics
            }
            if metric_fields:
                c.plan_repo.update(plan_id, **metric_fields)

    get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "update", "plan_id": plan_id})
    return {"ok": True, "plan": _load_plan_or_404(plan_id), "updated": True}


@router.delete("/plans/{plan_id}")
def delete_plan(plan_id: int) -> dict[str, Any]:
    """级联删除指定生产计划并释放蓝图绑定。"""
    target = _load_plan_or_404(plan_id)
    c = get_container()
    extra_children, kept_running = industry_plan_ops.cascade_children(
        [target],
        exclude={plan_id},
        container=c,
    )
    target_ids = {plan_id, *(int(r["id"]) for r in extra_children if r.get("id"))}
    deleted_rows = [target, *extra_children]
    industry_plan_ops.delete_plans_with_cascade(deleted_rows, target_ids, container=c)
    get_event_bus().publish(
        EVENT_PLANS_CHANGED,
        {"action": "delete", "deleted_ids": sorted(target_ids)},
    )
    return {
        "ok": True,
        "deleted_ids": sorted(target_ids),
        "kept_running_ids": [int(r["id"]) for r in kept_running if r.get("id")],
    }


@router.post("/plans/{plan_id}/status")
def transition_plan_status(plan_id: int, body: PlanStatusRequest) -> dict[str, Any]:
    """统一状态流转入口：start / revert / complete / finish / partial_start。"""
    plan = _load_plan_or_404(plan_id)
    c = get_container()
    action = body.action

    if action == "start":
        hangar_id = body.mat_hangar_id if body.mat_hangar_id is not None else plan.get("mat_hangar_id")
        res = plan_execution.start_plan(
            plan,
            mat_hangar_id=hangar_id,
            allow_short=body.allow_short,
            allow_bp_short=body.allow_bp_short,
            char_name=body.char_name,
            facility=body.facility,
        )
        if res.get("ok"):
            get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": action, "plan_id": plan_id})
            get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "plan_start", "plan_id": plan_id})
        return {**res, "plan": c.plan_repo.get_by_id(plan_id)}

    if action == "partial_start":
        parallels = int(plan.get("parallels") or 1)
        lines = int(body.lines or 0)
        if lines < 1 or lines >= parallels:
            raise HTTPException(
                status_code=400,
                detail=f"部分启动线数必须介于 1 与 {max(parallels - 1, 1)} 之间（当前并行 {parallels}）",
            )
        hangar_id = body.mat_hangar_id if body.mat_hangar_id is not None else plan.get("mat_hangar_id")
        res = plan_execution.start_plan_partial(
            plan_id,
            lines,
            mat_hangar_id=hangar_id,
            char_name=body.char_name,
            facility=body.facility,
            allow_short=body.allow_short,
            allow_bp_short=body.allow_bp_short,
        )
        if res.get("ok"):
            get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": action, "plan_id": plan_id})
            get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "plan_partial_start", "plan_id": plan_id})
        return {**res, "plan": c.plan_repo.get_by_id(plan_id)}

    if action == "revert":
        res = plan_execution.cancel_plan(plan)
        if res.get("ok"):
            get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": action, "plan_id": plan_id})
            get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "plan_revert", "plan_id": plan_id})
        return {**res, "plan": c.plan_repo.get_by_id(plan_id)}

    if action in ("complete", "finish"):
        deposit_hid = body.deposit_hangar_id if body.deposit_hangar_id is not None else plan.get("deposit_hangar_id")
        if body.actual_output_runs is not None or body.actual_bpc_count is not None:
            if body.deposit_hangar_id is not None:
                industry_dialog_queries.set_plan_deposit_hangar(c.db, plan_id, deposit_hid or None)
            res = plan_execution.complete_plan(
                plan,
                actual_output_runs=body.actual_output_runs,
                actual_bpc_count=body.actual_bpc_count,
                allow_bp_short=body.allow_bp_short,
            )
        else:
            res = plan_completion_service.complete_plans(
                [plan],
                int(deposit_hid or 0),
                ask_outcome=False,
                allow_bp_short=body.allow_bp_short,
                update_hangar=body.deposit_hangar_id is not None,
                container=c,
            )
            res = {"ok": int(res.get("completed") or 0) > 0, **res}
        if res.get("ok"):
            get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": action, "plan_id": plan_id})
            get_event_bus().publish(EVENT_INVENTORY_CHANGED, {"action": "plan_complete", "plan_id": plan_id})
        return {**res, "plan": c.plan_repo.get_by_id(plan_id)}

    if action == "reset_for_reuse":
        res = plan_execution.reset_plan_for_reuse(plan_id)
        if res.get("ok"):
            get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": action, "plan_id": plan_id})
        return {**res, "plan": c.plan_repo.get_by_id(plan_id)}

    raise HTTPException(status_code=400, detail=f"不支持的状态动作: {action}")


def _build_raw_penetration(
    plan: dict[str, Any],
    *,
    total_mult: int,
    mat_hub: str,
    mat_mult: float,
    revenue: float,
    job_cost: float,
    market_fee: float,
    research_cost: float,
    is_science: bool,
) -> dict[str, Any] | None:
    """将制造/反应计划递归拆解到底层叶子原料（矿物/PI），对比买单价与卖单价穿透成本与利润。"""
    if is_science:
        return None
    prod_tid = int(plan.get("product_type_id") or 0)
    if prod_tid <= 0:
        return None
    try:
        from services.industry import bom_expander

        c = get_container()
        act = plan_job_kinds.normalize(plan.get("activity"))
        per_run_out = 1
        with c.db.connect("bp") as bp_conn:
            row = bp_conn.execute(
                "SELECT quantity FROM blueprint_products WHERE product_type_id = ? AND activity = ? LIMIT 1",
                (prod_tid, act),
            ).fetchone()
            if row and row[0]:
                per_run_out = max(1, int(row[0]))
        total_out_qty = max(1, int(total_mult) * per_run_out)
        me_level = int(plan.get("me_level") or 0)
        flat = bom_expander.get_flat_materials(
            type_id=prod_tid,
            quantity=total_out_qty,
            bp_me=me_level,
            price_hub=mat_hub,
            price_type="buy",
        )
        if not flat:
            return None

        tids = list({int(m["type_id"]) for m in flat if m.get("type_id")})
        hub_rid = TRADE_HUB_IDS.get(mat_hub, 10000002)
        price_map: dict[int, tuple[float, float]] = {}
        if tids:
            ph = ",".join("?" for _ in tids)
            with c.db.connect("mkt") as mkt_conn:
                for tid_r, sell_p, buy_p in mkt_conn.execute(
                    f"SELECT type_id, sell_price, buy_price FROM market_prices "
                    f"WHERE region_id = ? AND type_id IN ({ph})",
                    (hub_rid, *tids),
                ).fetchall():
                    price_map[int(tid_r)] = (float(buy_p or 0.0) * mat_mult, float(sell_p or 0.0) * mat_mult)

        qty_by_tid: dict[int, float] = {}
        name_by_tid: dict[int, str] = {}
        fallback_price_by_tid: dict[int, float] = {}
        for m in flat:
            mid = int(m.get("type_id") or 0)
            qty = float(m.get("total_qty") or m.get("quantity") or m.get("qty") or 0.0)
            if mid <= 0 or qty <= 0:
                continue
            qty_by_tid[mid] = qty_by_tid.get(mid, 0.0) + qty
            if mid not in name_by_tid:
                name_by_tid[mid] = str(m.get("name") or f"#{mid}")
            if mid not in fallback_price_by_tid:
                fallback_price_by_tid[mid] = float(m.get("unit_price") or 0.0) * mat_mult

        materials: list[dict[str, Any]] = []
        raw_buy_cost = 0.0
        raw_sell_cost = 0.0
        for mid, qty in qty_by_tid.items():
            bp, sp = price_map.get(mid, (fallback_price_by_tid.get(mid, 0.0), 0.0))
            eff_buy = bp if bp > 0 else sp
            eff_sell = sp if sp > 0 else bp
            buy_sub = round(eff_buy * qty, 2)
            sell_sub = round(eff_sell * qty, 2)
            raw_buy_cost += buy_sub
            raw_sell_cost += sell_sub
            materials.append(
                {
                    "type_id": mid,
                    "name": name_by_tid.get(mid, f"#{mid}"),
                    "qty": round(qty, 2),
                    "buy_price": round(eff_buy, 4),
                    "sell_price": round(eff_sell, 4),
                    "buy_subtotal": buy_sub,
                    "sell_subtotal": sell_sub,
                }
            )
        materials.sort(key=lambda x: x["buy_subtotal"], reverse=True)
        total_cost_buy = round(raw_buy_cost + job_cost + market_fee + research_cost, 2)
        profit_buy = round(revenue - total_cost_buy, 2)
        margin_buy_pct = round(profit_buy / total_cost_buy * 100.0, 2) if total_cost_buy > 0 else 0.0
        total_cost_sell = round(raw_sell_cost + job_cost + market_fee + research_cost, 2)
        profit_sell = round(revenue - total_cost_sell, 2)
        margin_sell_pct = round(profit_sell / total_cost_sell * 100.0, 2) if total_cost_sell > 0 else 0.0
        return {
            "total_out_qty": total_out_qty,
            "mat_hub": mat_hub,
            "raw_buy_cost": round(raw_buy_cost, 2),
            "raw_sell_cost": round(raw_sell_cost, 2),
            "total_cost_buy": total_cost_buy,
            "profit_buy": profit_buy,
            "margin_buy_pct": margin_buy_pct,
            "total_cost_sell": total_cost_sell,
            "profit_sell": profit_sell,
            "margin_sell_pct": margin_sell_pct,
            "materials": materials,
        }
    except Exception:
        log.debug("计算递归底料买单穿透失败 plan_id=%s", plan.get("id"), exc_info=True)
        return None


@router.get("/plans/{plan_id}/cost-breakdown")
def get_plan_cost_breakdown(
    plan_id: int,
    price_type_mat: str | None = Query(default=None),
    price_type_prod: str | None = Query(default=None),
    mat_mult: float | None = Query(default=None),
    prod_mult: float | None = Query(default=None),
) -> dict[str, Any]:
    """返回指定计划的统一成本明细（默认跟随顶栏价格设置、含子项自制折算与递归底料买单穿透）。"""
    from domain.formulas import material_total_for_runs
    from services.esi.char_config_resolver import resolve_char_config

    plan = _load_plan_or_404(plan_id)
    ps = user_settings.get_price_settings()
    raw_price_type_mat = (price_type_mat or str(ps.get("mat_price_type") or "sell")).strip().lower()
    eff_price_type_mat = raw_price_type_mat if raw_price_type_mat in ("sell", "buy", "tiered") else "sell"
    eff_price_type_prod = (price_type_prod or str(ps.get("prod_price_type") or "sell")).strip().lower()
    eff_mat_mult = float(mat_mult if mat_mult is not None else (ps.get("mat_mult") or 1.0))
    eff_prod_mult = float(prod_mult if prod_mult is not None else (ps.get("prod_mult") or 1.0))
    mat_hub = str(plan.get("mat_hub") or ps.get("mat_hub") or "Jita")

    plan_input = {
        **plan,
        "me": int(plan.get("me_level") or 0),
        "te": int(plan.get("te_level") or 0),
    }
    plan_char = str(plan.get("char_name") or "").strip()
    char_config = resolve_char_config(char_name=plan_char) or {} if plan_char else {}
    c = get_container()
    try:
        base_dto = item_valuation_service.evaluate_plan_cost_breakdown(
            plan_input,
            char_config=char_config,
            price_type_mat=eff_price_type_mat,
            price_type_prod=eff_price_type_prod,
            mat_mult=eff_mat_mult,
            prod_mult=eff_prod_mult,
            container=c,
        )
        metrics = base_dto.get("metrics") or {}
        total_mult = int(base_dto.get("total_mult") or 1)
        sub_cost_map: dict[int, Any] = {}
        try:
            gid = plan.get("group_id") or plan.get("group_number")
            my_lvl = int(plan.get("sub_level") or plan.get("child_level") or 0)
            if gid:
                sub_cost_map = _compute_subitem_costs(
                    int(gid),
                    my_lvl,
                    char_config,
                    price_type_mat=eff_price_type_mat,
                    price_type_prod=eff_price_type_prod,
                    mat_mult=eff_mat_mult,
                    prod_mult=eff_prod_mult,
                    need_by_type=_material_needs_map(metrics, total_mult),
                )
        except Exception:
            log.warning("计算拆解子项成本失败 plan_id=%s", plan_id, exc_info=True)
            sub_cost_map = {}

        if sub_cost_map:
            dto = item_valuation_service.evaluate_plan_cost_breakdown(
                plan_input,
                char_config=char_config,
                price_type_mat=eff_price_type_mat,
                price_type_prod=eff_price_type_prod,
                mat_mult=eff_mat_mult,
                prod_mult=eff_prod_mult,
                sub_cost_map=sub_cost_map,
                container=c,
            )
            metrics = dto.get("metrics") or metrics
        else:
            dto = base_dto
    except Exception as exc:
        log.warning("计算计划成本明细失败 plan_id=%s", plan_id, exc_info=True)
        raise HTTPException(status_code=500, detail=f"成本核算失败: {exc}") from exc

    raw_materials = metrics.get("materials") or []
    structure_mat_saving = float(metrics.get("structure_mat_saving", 1.0) or 1.0)
    me_level = int(plan.get("me_level") or 0)
    mat_ids = [int(m["type_id"]) for m in raw_materials if m.get("type_id")]
    make_costs: dict[int, float] = {}
    if mat_ids:
        try:
            make_costs = c.scoring_service().manufacturing_unit_costs(
                mat_ids,
                mat_hub=mat_hub,
                price_type_mat=eff_price_type_mat,
                mat_mult=eff_mat_mult,
                char_config=char_config,
                hangar_id=int(plan.get("mat_hangar_id") or 0) or None,
                facility_tax_pct=float(plan.get("facility_tax") or 0.0),
            )
        except Exception:
            log.warning("计算材料自制成本失败 plan_id=%s", plan_id, exc_info=True)
            make_costs = {}

    norm_materials: list[dict[str, Any]] = []
    for mat in raw_materials:
        mid = int(mat.get("type_id") or 0)
        base_qty = int(mat.get("base_qty") or 0)
        total_qty = mat.get("total_qty")
        if total_qty is None:
            total_qty = material_total_for_runs(
                mat,
                total_mult,
                me_level=me_level,
                structure_mat_saving=structure_mat_saving,
            )
        total_qty_f = float(total_qty or 0.0)
        total_base = base_qty * total_mult
        reduction_pct = round((1.0 - total_qty_f / total_base) * 100.0, 1) if total_base > 0 else 0.0
        sub = sub_cost_map.get(mid) if mid else None
        raw_name = str(mat.get("name") or "")
        if sub is not None:
            covered = total_qty_f if sub.covered_qty is None else min(total_qty_f, float(sub.covered_qty))
            gap = max(0.0, total_qty_f - covered)
            subtotal = covered * float(sub.unit_cost) + gap * float(mat.get("unit_price") or 0.0)
            unit_price = subtotal / total_qty_f if total_qty_f > 0 else 0.0
            display_name = (
                f"{raw_name}（自制 {covered:,.0f}/{total_qty_f:,.0f}）"
                if sub.covered_qty is not None
                else f"{raw_name}（自制）"
            )
        else:
            unit_price = float(mat.get("unit_price") or 0.0)
            subtotal = unit_price * total_qty_f
            display_name = raw_name
        norm_materials.append(
            {
                "type_id": mid,
                "name": display_name,
                "base_qty": base_qty,
                "reduction_pct": reduction_pct,
                "total_qty": total_qty_f,
                "unit_price": unit_price,
                "make_cost": make_costs.get(mid) if mid else None,
                "subtotal": subtotal,
            }
        )

    act = plan_job_kinds.normalize(plan.get("activity"))
    is_sci = plan_job_kinds.is_science(act)
    raw_bd = metrics.get("breakdown")
    bd: dict[str, Any] = raw_bd if isinstance(raw_bd, dict) else {}
    total_mult_i = max(1, int(dto.get("total_mult") or 1))
    job_cost = round(float(bd.get("installation_fee") or 0.0) * total_mult_i, 2)
    broker_fee = round((float(bd.get("broker_init") or 0.0) + float(bd.get("broker_relist") or 0.0)) * total_mult_i, 2)
    sales_tax = round(float(bd.get("sales_tax") or 0.0) * total_mult_i, 2)
    market_fee = round(broker_fee + sales_tax, 2)
    research_cost = round(float(bd.get("research_cost") or 0.0) * total_mult_i, 2)
    revenue = round(float(metrics.get("revenue") or (float(bd.get("revenue") or 0.0) * total_mult_i)), 2)
    eff_mat_cost = round(float(dto.get("material_cost") or 0.0), 2)
    eff_total_cost = round(
        float(metrics.get("total_cost", bd.get("total_cost", eff_mat_cost)) or eff_mat_cost)
        if is_sci
        else (eff_mat_cost + job_cost + market_fee + research_cost),
        2,
    )
    raw_penetration = _build_raw_penetration(
        plan,
        total_mult=total_mult_i,
        mat_hub=mat_hub,
        mat_mult=eff_mat_mult,
        revenue=revenue,
        job_cost=job_cost,
        market_fee=market_fee,
        research_cost=research_cost,
        is_science=is_sci,
    )
    return {
        "plan_id": plan_id,
        "product_name": plan.get("product_name") or "",
        "activity": act,
        "is_science": is_sci,
        "is_cost_only": bool(metrics.get("is_cost_only", bd.get("is_cost_only", is_sci and act != "invention"))),
        "unit_research_cost": float(metrics.get("unit_research_cost", bd.get("unit_research_cost", 0.0)) or 0.0),
        "job_cost": job_cost,
        "broker_fee": broker_fee,
        "sales_tax": sales_tax,
        "market_fee": market_fee,
        "research_cost": research_cost,
        "revenue": revenue,
        "breakdown": bd,
        "price_context": {
            "mat_hub": mat_hub,
            "price_type_mat": eff_price_type_mat,
            "price_type_prod": eff_price_type_prod,
            "mat_mult": eff_mat_mult,
            "prod_mult": eff_prod_mult,
        },
        "raw_penetration": raw_penetration,
        **dto,
        "total_cost": eff_total_cost,
        "materials": norm_materials,
    }


@router.get("/occupancy")
def get_occupancy() -> dict[str, Any]:
    """返回各角色制造/反应/科研产线占用快照。"""
    plans = plan_service.load_plans("全部")
    return _compute_occupancy_payload(plans)


@router.get("/launcher")
def get_launcher(
    category: str = Query(default=""),
    char_name: str = Query(default=""),
) -> dict[str, Any]:
    """返回产线启动小助手所需的占用快照及五态计划列表（排除已完成、默认材料库回退、树形排序）。"""
    from services.esi.char_capacity import capacity_line_for_category, line_label, max_lines_for_category
    from services.esi.char_config_resolver import get_character_list
    from services.industry.plan_start_check import can_force_start, plan_start_block

    c = get_container()
    try:
        plan_execution.expire_overdue_plans(c.db)
    except Exception:
        log.debug("启动器刷新同步到期计划失败", exc_info=True)

    all_plans = plan_service.load_plans_for_wizard()
    industry_view_service.annotate_material_status(all_plans)
    occupancy = _compute_occupancy_payload(all_plans)
    usage_map: dict[str, dict[str, int]] = occupancy.get("usage") or {}
    default_mat_hid = inventory_manager.get_default_mat_hangar_and_system()[0]
    chars = list(get_character_list() or [])

    cats = frozenset({category}) if category and category != "全部" else None
    char_filter = char_name.strip() or None
    _full, visible = launcher_service.filter_launcher_plans(
        all_plans,
        cats=cats,
        char_filter=char_filter,
        collapsed=set(),
    )

    hangar_ids = {int(p.get("mat_hangar_id") or default_mat_hid or 0) for p in visible}
    hangar_ids.discard(0)
    stocks = industry_view_service.fetch_material_stock(hangar_ids) if hangar_ids else {}

    enriched: list[dict[str, Any]] = []
    for p in visible:
        row = dict(p)
        pid = int(row.get("id") or 0)
        status = str(row.get("status") or "").lower()
        level = int(row.get("child_level") or row.get("sub_level") or 0)
        pending_children = int(row.get("_pending_children") or 0)
        eff_hid = int(row.get("mat_hangar_id") or default_mat_hid or 0) or None
        cat = capacity_line_for_category(str(row.get("category") or ""))

        rem = plan_execution.remaining_seconds(row)
        total_sec = int(row.get("calculated_time") or 0)
        rem_text = launcher_service.fmt_remaining(row)
        if status in PLAN_RUNNING_STATUSES:
            duration_text = f"剩 {rem_text}" if rem_text else launcher_service.fmt_hms(total_sec)
            duration_tip = f"总时长 {launcher_service.fmt_hms(total_sec)}"
        elif status == "ready":
            duration_text, duration_tip = "待下线", ""
        else:
            duration_text, duration_tip = launcher_service.fmt_hms(total_sec), "预计总时长"

        shortfall_count = 0
        if status == PLAN_STATUS_PENDING and eff_hid:
            shortfall_count = launcher_service.compute_shortfall_count(
                row,
                mat_hangar_id=eff_hid,
                stock=stocks.get(eff_hid),
                all_plans=all_plans,
            )

        bp_short: str | None = None
        if pid and status == PLAN_STATUS_PENDING:
            try:
                bp_short = plan_execution.binding_shortfall(pid, mat_hangar_id=eff_hid)
            except Exception:
                log.debug("启动器蓝图流程预检失败 plan_id=%s", pid, exc_info=True)
                bp_short = None

        blueprint_ready = True
        if pid:
            try:
                blueprint_ready = bool(plan_execution.plan_blueprint_ready(row))
            except Exception:
                log.debug("启动器蓝图就绪判定失败 plan_id=%s", pid, exc_info=True)
                blueprint_ready = True

        block = (
            plan_start_block(
                row,
                eff_hid,
                all_plans,
                shortfall_count=shortfall_count,
                bp_short=bp_short,
                blueprint_ready=blueprint_ready,
            )
            if pid
            else None
        )
        block_code, block_reason = block if block else (None, None)
        force_ok = (
            can_force_start(
                row,
                eff_hid,
                all_plans,
                shortfall_count=shortfall_count,
                bp_short=bp_short,
                blueprint_ready=blueprint_ready,
            )
            if pid
            else False
        )

        action_kind, action_text, action_tip = "none", "", ""
        if pid and level == 0 and pending_children > 0:
            action_kind = "toggle"
            action_text = f"折叠({pending_children})"
        elif pid and status == "ready":
            action_kind = "complete"
            action_text = "可下线"
            action_tip = "产出已跑完，点击下线（成品入库、消耗绑定流程）"
        elif pid and block_reason is None and status == PLAN_STATUS_PENDING:
            action_kind = "start"
            action_text = "启动"
        elif pid and force_ok and status == PLAN_STATUS_PENDING:
            action_kind = "start"
            action_text = _launcher_short_label(block_code, status)
            action_tip = f"{block_reason}，点击后需确认"
        elif pid:
            action_kind = "blocked"
            action_text = _launcher_short_label(block_code, status)
            action_tip = block_reason or _LAUNCHER_STATUS_LABELS.get(status, status) or "不可启动"

        executor_options: list[dict[str, str]] = []
        if action_kind == "start":
            row_chars = list(chars)
            plan_char = str(row.get("char_name") or "").strip()
            if plan_char and plan_char not in row_chars:
                row_chars.insert(0, plan_char)
            for cname in row_chars:
                remaining_slots = max_lines_for_category(cname, cat) - int(usage_map.get(cname or "", {}).get(cat, 0))
                executor_options.append({"label": f"{cname}（剩 {max(remaining_slots, 0)} 条）", "value": cname})

        row["remaining_sec"] = rem
        row["remaining_text"] = rem_text
        row["duration_text"] = duration_text
        row["duration_tip"] = duration_tip
        row["shortfall_count"] = shortfall_count
        row["mat_hangar_id_effective"] = eff_hid
        row["bp_short"] = bp_short
        row["blueprint_ready"] = blueprint_ready
        row["block_code"] = block_code
        row["block_reason"] = block_reason
        row["can_force_start"] = force_ok
        row["action_kind"] = action_kind
        row["action_text"] = action_text
        row["action_tip"] = action_tip
        row["line_type"] = cat
        row["line_label"] = line_label(cat)
        row["executor_options"] = executor_options
        row["indent"] = level
        enriched.append(row)

    return {
        "occupancy": occupancy,
        "default_mat_hangar_id": default_mat_hid,
        "plans": enriched,
        "total": len(all_plans),
        "shown": len(enriched),
    }


@router.get("/procurement")
def get_procurement(
    hub: str = Query(default="Jita"),
    price_type: str = Query(default="tiered"),
) -> dict[str, Any]:
    """聚合当前活跃计划待采购材料（需采购/挂买单/拖卖单/缺蓝图/已备足与剪贴板文本）。"""
    active_plans, default_hid, title = procurement_service.load_procurement_context()
    rows, complete_all_text = procurement_service.compute_procurement_state(
        active_plans,
        default_mat_hangar_id=default_hid,
        hub_text=hub,
        price_type=price_type,
        deleted_ids=set(),
        manual_overrides={},
    )
    need_buy = [r for r in rows if float(r.get("to_buy") or 0) > 0]
    if str(price_type or "tiered").strip().lower() == "tiered":
        broker_pct = user_settings.get_buy_order_broker_pct(hub=hub)
        min_net_pct = user_settings.get_min_buy_net_save_pct()
        min_net_isk = user_settings.get_min_buy_net_save_isk()
        for r in need_buy:
            if r.get("is_override") or r.get("order_type") != "buy":
                continue
            buy_p = float(r.get("buy_price") or 0.0)
            sell_p = float(r.get("sell_price") or 0.0)
            qty = float(r.get("to_buy") or 0.0)
            if buy_p <= 0 or sell_p <= 0 or qty <= 0:
                continue
            gross_save = (sell_p - buy_p) * qty
            broker_cost = buy_p * qty * (broker_pct / 100.0)
            net_save = gross_save - broker_cost
            sell_total = sell_p * qty
            net_save_pct = (net_save / sell_total * 100.0) if sell_total > 0 else 0.0
            if net_save <= 0 or net_save_pct < min_net_pct or net_save < min_net_isk:
                r["order_type"] = "sell"
                r["auto_promoted_sell"] = True
                r["liquidity_reason"] = (
                    f"扣中介费({broker_pct:g}%)净省 {net_save:,.0f} ISK ({net_save_pct:.1f}%) 未达门槛"
                )
                r["price"] = sell_p
                r["total"] = sell_total
    buy_order_items = [r for r in need_buy if r.get("order_type") == "buy"]
    sell_order_items = [r for r in need_buy if r.get("order_type") != "buy"]
    in_stock = [r for r in rows if float(r.get("to_buy") or 0) <= 0]
    clipboard_text, total_buy_qty = procurement_service.format_buy_clipboard_lines(
        need_buy,
        display_name_fn=_display_procurement_name,
    )
    buy_clipboard_text, _ = procurement_service.format_buy_clipboard_lines(
        buy_order_items,
        display_name_fn=_display_procurement_name,
    )
    sell_clipboard_text, _ = procurement_service.format_buy_clipboard_lines(
        sell_order_items,
        display_name_fn=_display_procurement_name,
    )
    missing_blueprints: list[dict[str, Any]] = []
    try:
        c = get_container()
        bp_res = industry_dialog_queries.get_blueprint_requirements(c.db)
        needed = bp_res.get("needed") or {}
        bp_inv = bp_res.get("bp_inv") or {}
        for bp_id, info in needed.items():
            inv = bp_inv.get(bp_id) or {}
            is_bpo = bool(inv.get("is_bpo", False))
            if is_bpo:
                continue
            need_runs = int(info.get("needed_runs") or 0)
            owned_runs = int(inv.get("total_runs") or 0)
            missing_runs = max(0, need_runs - owned_runs)
            if missing_runs > 0 or int(inv.get("count") or 0) == 0:
                missing_blueprints.append(
                    {
                        "blueprint_type_id": int(bp_id),
                        "blueprint_name": name_resolver.normalize_blueprint_zh_name(str(info.get("name") or bp_id)),
                        "name": name_resolver.normalize_blueprint_zh_name(str(info.get("name") or bp_id)),
                        "need": need_runs,
                        "owned": owned_runs,
                        "missing": missing_runs if missing_runs > 0 else need_runs,
                    }
                )
    except Exception:
        log.debug("读取缺蓝图汇总失败", exc_info=True)
    summary = procurement_service.format_summary_text(rows, hub_text=hub, price_type=price_type)
    ready_plan_ids = [int(p["id"]) for p in active_plans if p.get("status") == "ready" and p.get("id")]
    return {
        "title": title,
        "summary": summary,
        "complete_all_text": complete_all_text,
        "items": rows,
        "need_buy": need_buy,
        "buy_order_items": buy_order_items,
        "sell_order_items": sell_order_items,
        "buy_clipboard_text": buy_clipboard_text,
        "sell_clipboard_text": sell_clipboard_text,
        "missing_blueprints": missing_blueprints,
        "in_stock": in_stock,
        "clipboard_text": clipboard_text,
        "total_buy_qty": total_buy_qty,
        "ready_plan_ids": ready_plan_ids,
        "count": len(rows),
    }


@router.get("/summary/{kind}")
def get_industry_summary(
    kind: Literal["blueprints", "materials", "outputs", "char_usage"],
) -> dict[str, Any]:
    """返回蓝图需求 / 填料汇总 / 产出汇总 / 人物产线占用四类汇总数据。"""
    c = get_container()

    if kind == "char_usage":
        plans = plan_service.load_plans("全部")
        return {"kind": kind, **_compute_occupancy_payload(plans, planned=True)}

    if kind == "blueprints":
        res = industry_dialog_queries.get_blueprint_requirements(c.db)
        needed = res.get("needed") or {}
        bp_inv = res.get("bp_inv") or {}
        rows: list[dict[str, Any]] = []
        for bp_id, info in needed.items():
            inv = bp_inv.get(bp_id) or {}
            owned_count = int(inv.get("count") or 0)
            bpo_count = int(inv.get("bpo_count") or 0)
            bpc_count = max(0, owned_count - bpo_count)
            total_runs = int(inv.get("total_runs") or 0)
            is_bpo = bool(inv.get("is_bpo", False))
            avail_raw = inv.get("available_runs")
            is_inf = is_bpo or (isinstance(avail_raw, float) and avail_raw == float("inf"))
            rows.append(
                {
                    "blueprint_type_id": int(bp_id),
                    "name": name_resolver.normalize_blueprint_zh_name(str(info.get("name") or bp_id)),
                    "needed_runs": int(info.get("needed_runs") or 0),
                    "source": str(info.get("source") or ""),
                    "owned_count": owned_count,
                    "count": owned_count,
                    "bpo_count": bpo_count,
                    "bpc_count": bpc_count,
                    "total_runs": total_runs,
                    "bpc_runs": total_runs,
                    "is_bpo": is_bpo,
                    "best_me": int(inv.get("best_me") or 0),
                    "best_te": int(inv.get("best_te") or 0),
                    "available_runs": None if is_inf else float(avail_raw or total_runs),
                    "available_runs_text": "无限" if is_inf else str(total_runs),
                    "raw_info": info,
                    "raw_inv": {
                        **inv,
                        "available_runs": None if is_inf else float(avail_raw or total_runs),
                    },
                }
            )
        return {"kind": kind, "status": res.get("status", "ok"), "items": rows, "count": len(rows)}

    if kind == "materials":
        mat_res = industry_dialog_queries.get_materials_summary(c.db)
        if not mat_res:
            return {"kind": kind, "items": [], "count": 0}
        materials = mat_res.get("materials") or {}
        inventory = mat_res.get("inventory") or {}
        prices = mat_res.get("prices") or {}
        rows = []
        for tid, info in materials.items():
            if isinstance(info, dict):
                raw_qty = info.get("total_qty", info.get("quantity", 0))
                mat_name = info.get("name") or str(tid)
                volume = float(info.get("volume") or 0.0)
            else:
                raw_qty = info
                mat_name = str(tid)
                volume = 0.0
            qty = float(raw_qty or 0)
            in_stock = float(inventory.get(tid) or 0)
            missing = max(0.0, qty - in_stock)
            price_info = prices.get(tid)
            if isinstance(price_info, dict):
                unit_price = float(price_info.get("sell") or price_info.get("sell_price") or price_info.get("buy") or 0)
            else:
                unit_price = float(price_info or 0)
            rows.append(
                {
                    "type_id": int(tid),
                    "name": mat_name,
                    "volume": volume,
                    "needed": qty,
                    "in_stock": in_stock,
                    "missing": missing,
                    "unit_price": unit_price,
                    "missing_cost": missing * unit_price,
                }
            )
        rows.sort(key=lambda r: r["missing_cost"], reverse=True)
        return {"kind": kind, "items": rows, "count": len(rows)}

    outputs = industry_dialog_queries.get_output_summary(c.db) or []
    return {"kind": kind, "items": outputs, "count": len(outputs)}


# ═══════════════════════════════════════════════════════════
#  阶段 3 辅助函数与扩展路由（甘特/反查/价格/蓝图/拆解/并行/批量完成/覆盖/科研）
# ═══════════════════════════════════════════════════════════


def _launcher_short_label(code: str | None, status: str) -> str:
    return _LAUNCHER_BLOCK_SHORT_LABELS.get(code or "") or _LAUNCHER_STATUS_LABELS.get(status, "") or "不可启动"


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


def _compute_parallel_makespan(
    items: list[dict[str, Any]],
    total_lines: int,
    *,
    respect_blueprints: bool = False,
) -> list[dict[str, int]]:
    """按 Makespan（最长单线工期）最小化分配并行槽位，优先拉满长周期瓶颈组件。"""
    if not items:
        return []
    alloc: dict[int, int] = {}
    caps: dict[int, int] = {}
    runs_map: dict[int, int] = {}
    unit_map: dict[int, float] = {}
    heap: list[tuple[float, int]] = []
    for s in items:
        sid = int(s["id"])
        total_runs = max(1, int(s.get("total_runs") or 1))
        unit_sec = float(s.get("unit_sec") or 0.0)
        if unit_sec <= 0.0:
            dur = float(s.get("duration_sec") or 0.0)
            unit_sec = (dur / total_runs) if dur > 0 else 60.0
        bp_cap = int(s.get("bp_cap") or total_runs)
        if not respect_blueprints or bp_cap <= 0:
            cap = total_runs
        else:
            cap = max(1, min(total_runs, bp_cap))
        alloc[sid] = 1
        caps[sid] = cap
        runs_map[sid] = total_runs
        unit_map[sid] = unit_sec
        if cap > 1:
            heapq.heappush(heap, (-(total_runs * unit_sec), sid))

    rem = max(0, int(total_lines) - len(items))
    while rem > 0 and heap:
        _neg_sec, sid = heapq.heappop(heap)
        if alloc[sid] >= caps[sid]:
            continue
        alloc[sid] += 1
        rem -= 1
        if alloc[sid] < caps[sid]:
            next_sec = math.ceil(runs_map[sid] / alloc[sid]) * unit_map[sid]
            heapq.heappush(heap, (-next_sec, sid))
    return [{"id": int(s["id"]), "parallels": alloc[int(s["id"])]} for s in items]


def _compute_parallel_by_lines(subitems: list[dict[str, Any]], total_lines: int) -> list[dict[str, int]]:
    """按可用产线数分配并行数（委托 Makespan 最小化算法）。"""
    normalized: list[dict[str, Any]] = []
    for s in subitems:
        per_run = max(float(s.get("per_run", 1)), 1.0)
        total_runs = max(1, math.ceil(float(s.get("demand", 1)) / per_run))
        dur = float(s.get("duration_sec") or 0.0)
        normalized.append(
            {
                "id": int(s["id"]),
                "total_runs": total_runs,
                "unit_sec": (dur / total_runs) if dur > 0 else 60.0,
                "bp_cap": int(s.get("bp_cap") or total_runs),
            }
        )
    return _compute_parallel_makespan(normalized, total_lines, respect_blueprints=False)


def _compute_parallel_by_duration(
    subitems: list[dict[str, Any]],
    target_days: int,
    *,
    respect_blueprints: bool = False,
) -> list[dict[str, int]]:
    """按目标完成天数反推并行数（支持按库存蓝图上限截断）。"""
    target_secs = max(int(target_days), 1) * 86400
    result: list[dict[str, int]] = []
    for item in subitems:
        total_runs = max(1, int(item.get("total_runs") or 1))
        unit_sec = float(item.get("unit_sec") or 0.0)
        duration = float(item.get("duration_sec") or (total_runs * unit_sec))
        parallels = 1 if duration <= 0 else max(1, math.ceil(duration / target_secs))
        parallels = min(parallels, total_runs)
        if respect_blueprints:
            bp_cap = int(item.get("bp_cap") or 0)
            if bp_cap > 0:
                parallels = min(parallels, max(1, bp_cap))
        result.append({"id": int(item["id"]), "parallels": parallels})
    return result


def _enrich_plan_list_rows(ordered: list[dict[str, Any]], db: Any) -> list[dict[str, Any]]:
    """为树形排序后的计划列表补齐 QML 20 列及前端扩展字段。"""
    from services.industry.plan_category import category_symbol

    bp_ids: set[int] = set()
    for p in ordered:
        for bid in p.get("bound_blueprint_ids") or []:
            if bid:
                bp_ids.add(int(bid))
        if p.get("assigned_blueprint_id"):
            bp_ids.add(int(p["assigned_blueprint_id"]))

    bp_runs_map: dict[int, tuple[bool, int]] = {}
    if bp_ids:
        try:
            with db.connect("user") as conn:
                ph = ",".join("?" for _ in bp_ids)
                for bid, is_bpo, qty, runs in conn.execute(
                    f"SELECT id, is_bpo, quantity, runs FROM user_blueprints WHERE id IN ({ph})",
                    tuple(bp_ids),
                ).fetchall():
                    bp_runs_map[int(bid)] = (bool(is_bpo), max(0, int(qty or 0) * int(runs or 0)))
        except Exception:
            log.debug("读取绑定蓝图可用流程失败", exc_info=True)

    child_groups = {
        int(p.get("group_id") or p.get("group_number") or 0)
        for p in ordered
        if not p.get("_synthetic")
        and int(p.get("child_level") or p.get("sub_level") or 0) > 0
        and not (int(p.get("group_id") or p.get("group_number") or 0) == -1 or plan_service._is_shared_child(p))
    }
    has_shared = any(
        not p.get("_synthetic")
        and (int(p.get("group_id") or p.get("group_number") or 0) == -1 or plan_service._is_shared_child(p))
        for p in ordered
    )

    by_group_tid: dict[tuple[int, int], int] = {}
    mother_by_group: dict[int, int] = {}
    for p in ordered:
        pid = p.get("id")
        if not pid or p.get("_synthetic"):
            continue
        gid = int(p.get("group_id") or p.get("group_number") or 0)
        tid = int(p.get("product_type_id") or 0)
        lvl = int(p.get("child_level") or p.get("sub_level") or 0)
        if gid and tid:
            by_group_tid[(gid, tid)] = int(pid)
        if gid and lvl == 0 and gid not in mother_by_group:
            mother_by_group[gid] = int(pid)

    now_utc = datetime.now(UTC)
    enriched: list[dict[str, Any]] = []
    for p in ordered:
        row = dict(p)
        is_syn = bool(row.get("_synthetic"))
        is_shared_row = (not is_syn) and (
            int(row.get("group_id") or row.get("group_number") or 0) == -1 or plan_service._is_shared_child(row)
        )
        if is_shared_row:
            row["group_id"] = -1
        row["is_shared"] = is_shared_row
        gid = int(row.get("group_id") or row.get("group_number") or 0)
        lvl = int(row.get("child_level") or row.get("sub_level") or 0)
        act = plan_job_kinds.normalize(row.get("activity"))
        cat = str(row.get("category") or "manufacturing")

        rem = None if is_syn else plan_execution.remaining_seconds(row, now=now_utc)
        rem_text = "" if is_syn else launcher_service.fmt_remaining(row)

        bound = list(row.get("bound_blueprint_ids") or [])
        if not bound and row.get("assigned_blueprint_id"):
            bound = [int(row["assigned_blueprint_id"])]
        bp_runs: int | None = None
        if bound:
            if any(bp_runs_map.get(int(bid), (False, 0))[0] for bid in bound):
                bp_runs = None
            else:
                bp_runs = sum(bp_runs_map.get(int(bid), (False, 0))[1] for bid in bound)

        parent_id: int | None = None
        if not is_syn and lvl > 0 and gid:
            ptid = int(row.get("component_parent_type_id") or 0)
            if ptid and (gid, ptid) in by_group_tid and by_group_tid[(gid, ptid)] != row.get("id"):
                parent_id = by_group_tid[(gid, ptid)]
            elif gid in mother_by_group and mother_by_group[gid] != row.get("id"):
                parent_id = mother_by_group[gid]

        raw_margin = float(row.get("margin") or 0.0)
        raw_mkt = row.get("market_margin")
        if raw_mkt is None or (float(raw_mkt) == 0.0 and raw_margin != 0.0):
            market_margin = raw_margin
        else:
            market_margin = float(raw_mkt)
        raw_pers = row.get("personal_margin")
        if raw_pers is None or (float(raw_pers) == 0.0 and market_margin != 0.0):
            personal_margin = market_margin
        else:
            personal_margin = float(raw_pers)

        row["indent"] = 0 if is_syn else lvl
        row["parent_id"] = parent_id
        row["has_children"] = (
            (has_shared if gid == -1 else (gid in child_groups)) if (is_syn or lvl == 0) and gid else False
        )
        row["activity"] = act
        row["activity_id"] = act
        row["activity_label"] = _ACTIVITY_LABELS.get(act, act)
        row["job_kind"] = plan_job_kinds.output_kind(act)
        row["category_symbol"] = category_symbol(cat)
        row["remaining_sec"] = rem
        row["remaining_text"] = rem_text
        row["me"] = int(row.get("me_level") or 0)
        row["te"] = int(row.get("te_level") or 0)
        row["bp_runs"] = bp_runs
        row["market_margin"] = float(market_margin or 0.0)
        row["personal_margin"] = float(personal_margin or 0.0)
        row["daily_output"] = float(row.get("daily_output") or 0.0)
        row["output_hangar"] = str(row.get("output_hangar") or "")
        row["bound_capacity"] = int(row.get("bound_capacity") or 0)
        row["need_blueprints"] = int(row.get("need_blueprints") or 1)
        row["material_waiting"] = int(row.get("material_waiting") or 0)
        row["material_status"] = row.get("material_status")
        row["material_short_tip"] = str(row.get("material_short_tip") or "")
        row["materials_ready"] = int(row.get("materials_ready") or 0)
        row["make_cost"] = row.get("make_cost")
        if not is_syn and lvl > 0:
            row["sub_savings"] = None
            row["sub_outsource_total"] = None
            row["sub_sell_short"] = False
            row["sub_reason"] = ""
        else:
            row["sub_savings"] = None
            row["sub_outsource_total"] = None
            row["sub_sell_short"] = False
            row["sub_reason"] = ""
        row["mat_hangar_id"] = row.get("mat_hangar_id")
        row["deposit_hangar_id"] = row.get("deposit_hangar_id")
        row["decryptor_type_id"] = row.get("decryptor_type_id")
        row["success_rate"] = row.get("success_rate")
        if not is_syn and plan_job_kinds.is_science(act):
            row["is_cost_only"] = act != "invention"
            sci_metrics = _recalculate_plan_metrics_safe(row) or {}
            raw_sci_bd = sci_metrics.get("breakdown")
            sci_bd: dict[str, Any] = raw_sci_bd if isinstance(raw_sci_bd, dict) else {}
            if sci_metrics:
                total_cost_val = float(
                    sci_metrics.get("total_cost") or sci_bd.get("total_cost") or row.get("material_cost") or 0.0
                )
                unit_cost_val = float(sci_metrics.get("unit_research_cost") or sci_bd.get("unit_research_cost") or 0.0)
                row["total_cost"] = total_cost_val
                row["unit_research_cost"] = unit_cost_val
                if unit_cost_val > 0:
                    row["make_cost"] = unit_cost_val
                row["is_cost_only"] = bool(sci_metrics.get("is_cost_only", act != "invention"))
                row["expected_runs"] = sci_bd.get("expected_runs")
                row["runs_per_bpc"] = sci_bd.get("runs_per_bpc")
                row["time_per_job"] = sci_bd.get("time_per_job")
                if sci_bd.get("total_time") is not None:
                    row["calculated_time"] = int(round(float(sci_bd.get("total_time") or 0)))
                if sci_bd.get("success_rate") is not None:
                    row["success_rate"] = float(sci_bd["success_rate"])
                if act == "invention":
                    row["downstream_available"] = bool(sci_bd.get("downstream_available", False))
                    row["downstream_product_type_id"] = int(sci_bd.get("downstream_product_type_id") or 0)
                    row["downstream_product_name"] = str(sci_bd.get("downstream_product_name") or "")
                    row["downstream_margin"] = float(sci_bd.get("expected_margin_pct") or 0.0)
                    row["output_me"] = int(sci_bd.get("output_me") or 2)
                    row["output_te"] = int(sci_bd.get("output_te") or 4)
                    if sci_bd.get("downstream_available"):
                        row["profit"] = float(sci_metrics.get("profit") or 0.0)
                        row["margin"] = float(sci_metrics.get("margin") or 0.0)
                        row["market_margin"] = float(sci_metrics.get("margin") or 0.0)
                        row["personal_margin"] = float(sci_metrics.get("margin") or 0.0)
                else:
                    row["profit"] = 0.0
                    row["margin"] = 0.0
                    row["market_margin"] = 0.0
                    row["personal_margin"] = 0.0
        enriched.append(row)

    _attach_children_sub_savings(enriched, db)
    _attach_children_bp_short_summary(enriched, db)
    return enriched


def _attach_children_sub_savings(rows: list[dict[str, Any]], db: Any) -> None:
    """按不扣销售税的市场外购价 - 自制总成本计算子项真实省钱额与自制原因。"""
    from services.market import tiered_pricing

    children = [
        r
        for r in rows
        if not r.get("_synthetic")
        and int(r.get("indent") or r.get("child_level") or r.get("sub_level") or 0) > 0
        and r.get("product_type_id")
    ]
    if not children:
        return
    tids = sorted({int(r["product_type_id"]) for r in children if r.get("product_type_id")})
    if not tids:
        return
    ps = user_settings.get_price_settings()
    mat_hub = str(ps.get("mat_hub") or "Jita")
    mat_mode = str(ps.get("mat_price_type") or "tiered")
    price_map: dict[int, dict[str, Any]] = {}
    out_qty_map: dict[int, int] = {}
    try:
        price_map = tiered_pricing.get_tiered_prices(
            db,
            get_container().pricing_service,
            tids,
            hub=mat_hub,
            global_mode=mat_mode,
        )
    except Exception:
        log.debug("计算子项不扣税外购价失败", exc_info=True)
    try:
        ph = ",".join("?" for _ in tids)
        with db.connect("bp") as bconn:
            for tid_r, qty_r in bconn.execute(
                f"SELECT product_type_id, MAX(COALESCE(quantity, 1)) FROM blueprint_products "
                f"WHERE product_type_id IN ({ph}) AND activity IN ('manufacturing', 'reaction') "
                "GROUP BY product_type_id",
                tuple(tids),
            ).fetchall():
                out_qty_map[int(tid_r)] = max(1, int(qty_r or 1))
    except Exception:
        log.debug("读取子项单轮产出失败", exc_info=True)

    for r in children:
        tid = int(r["product_type_id"])
        runs = max(1, int(r.get("runs") or 1))
        par = max(1, int(r.get("parallels") or 1))
        per_run = max(1, out_qty_map.get(tid, 1))
        total_qty = float(runs * par * per_run)
        cost = float(r.get("cost") or r.get("material_cost") or 0.0)
        pinfo = price_map.get(tid) or {}
        unit_price = float(pinfo.get("sell_price") or pinfo.get("unit_price") or 0.0)
        sell_vol = float(pinfo.get("sell_volume") or 0.0)
        if unit_price <= 0.0 and sell_vol <= 0.0:
            r["sub_sell_short"] = True
            r["sub_reason"] = "盘口缺货"
            continue
        outsource_total = total_qty * unit_price
        savings = outsource_total - cost
        sell_short = bool(sell_vol > 0 and total_qty > sell_vol)
        r["sub_outsource_total"] = round(outsource_total, 2)
        r["sub_savings"] = round(savings, 2)
        r["sub_sell_short"] = sell_short
        if sell_short:
            r["sub_reason"] = "盘口缺货"
        elif savings >= 0:
            r["sub_reason"] = "比外购省"
        else:
            r["sub_reason"] = "比外购贵"


def _attach_children_bp_short_summary(rows: list[dict[str, Any]], db: Any) -> None:
    """将每行实际蓝图流程缺口与子项（含共享子项）蓝图缺口聚合透出到首页母项行。"""
    bp_bound_cnt: dict[int, int] = {}
    bp_bound_runs: dict[int, int] = {}
    bp_has_bpo: dict[int, bool] = {}
    with db.connect("user") as conn:
        try:
            for pid_r, is_bpo_r, runs_used_r, bp_runs_r, bp_qty_r in conn.execute(
                "SELECT b.plan_id, COALESCE(ub.is_bpo, 0), COALESCE(b.runs_used, 0), "
                "COALESCE(ub.runs, 0), COALESCE(ub.quantity, 1) "
                "FROM plan_blueprint_bindings b "
                "LEFT JOIN user_blueprints ub ON ub.id = b.blueprint_id"
            ).fetchall():
                pi = int(pid_r)
                bp_bound_cnt[pi] = bp_bound_cnt.get(pi, 0) + 1
                if bool(is_bpo_r):
                    bp_has_bpo[pi] = True
                else:
                    avail_i = max(0, int(bp_runs_r or 0) * max(1, int(bp_qty_r or 1)))
                    used_i = int(runs_used_r or 0)
                    bp_bound_runs[pi] = bp_bound_runs.get(pi, 0) + (min(avail_i, used_i) if used_i > 0 else avail_i)
        except Exception:
            log.debug("读取计划蓝图绑定汇总失败", exc_info=True)

    for r in rows:
        if r.get("_synthetic"):
            continue
        rid = int(r.get("id") or 0)
        par = max(1, int(r.get("parallels") or 1))
        runs = max(1, int(r.get("runs") or 1))
        total_need = par * runs
        if bp_has_bpo.get(rid):
            bound_r = total_need
            miss_r = 0
        else:
            bound_r = bp_bound_runs.get(rid, 0)
            miss_r = max(0, total_need - bound_r)
        r["bp_total_runs_needed"] = total_need
        r["bp_bound_runs"] = bound_r
        r["bp_missing_runs"] = miss_r

    children_rows = [
        r
        for r in rows
        if not r.get("_synthetic") and int(r.get("indent") or r.get("child_level") or r.get("sub_level") or 0) > 0
    ]
    mother_short_map: dict[int, list[dict[str, Any]]] = {}
    group_short_map: dict[int, list[dict[str, Any]]] = {}

    for ch in children_rows:
        st = str(ch.get("status") or "").lower()
        if st in PLAN_TERMINAL_STATUSES:
            continue
        cid = int(ch.get("id") or 0)
        if not cid:
            continue
        par = max(1, int(ch.get("parallels") or 1))
        bound_c = bp_bound_cnt.get(cid, 0)
        miss_r = int(ch.get("bp_missing_runs") or 0)
        is_short = bound_c < par or miss_r > 0
        if not is_short:
            continue
        bp_tid = ch.get("blueprint_type_id")
        max_lim = bp_flow_planner.get_blueprint_max_limit(
            db, int(bp_tid) if bp_tid else None, str(ch.get("activity") or "manufacturing")
        )
        copies_est = math.ceil(miss_r / max_lim) if (max_lim > 0 and miss_r > 0) else max(1, par - bound_c)
        detail = {
            "child_id": cid,
            "text": f"{ch.get('product_name') or cid}: 缺 {miss_r} 流程(约{copies_est}张)",
            "missing_runs": miss_r,
        }
        src_raw = str(ch.get("source_mother_ids") or "")
        sources = [int(x) for x in src_raw.split(",") if x.strip().isdigit()]
        if sources:
            for mid in sources:
                mother_short_map.setdefault(mid, []).append(detail)
        else:
            gid = int(ch.get("group_id") or ch.get("group_number") or 0)
            if gid > 0:
                group_short_map.setdefault(gid, []).append(detail)

    for r in rows:
        if r.get("_synthetic"):
            continue
        r["children_bp_short_count"] = 0
        r["children_bp_missing_runs"] = 0
        r["children_bp_short_details"] = []
        if int(r.get("indent") or r.get("child_level") or r.get("sub_level") or 0) != 0:
            continue
        rid = int(r.get("id") or 0)
        gid = int(r.get("group_id") or r.get("group_number") or 0)
        seen_cids: set[int] = set()
        merged: list[dict[str, Any]] = []
        for item in [*mother_short_map.get(rid, []), *group_short_map.get(gid, [])]:
            if item["child_id"] not in seen_cids:
                seen_cids.add(item["child_id"])
                merged.append(item)
        if merged:
            r["children_bp_short_count"] = len(merged)
            r["children_bp_missing_runs"] = sum(int(x["missing_runs"]) for x in merged)
            r["children_bp_short_details"] = [str(x["text"]) for x in merged[:6]]


def _compute_plan_stats(rows: list[dict[str, Any]], db: Any) -> dict[str, Any]:
    """计算状态栏统计及备料中待采购金额/体积（与 `IndustryBridge` / `industry_view` 同口径）。"""
    running = sum(1 for p in rows if str(p.get("status") or "").lower() in PLAN_RUNNING_STATUSES)
    pending = sum(1 for p in rows if str(p.get("status") or "").lower() == PLAN_STATUS_PENDING)
    ready = sum(1 for p in rows if str(p.get("status") or "").lower() == "ready")
    prepared_lines = sum(int(p.get("parallels") or 0) for p in rows if p.get("materials_ready", 0))

    prep_buy_isk = 0.0
    prep_buy_vol = 0.0
    procur = [
        p
        for p in rows
        if p.get("materials_ready", 0) and str(p.get("status") or PLAN_STATUS_PENDING).lower() == PLAN_STATUS_PENDING
    ]
    if procur:
        try:
            ps = user_settings.get_price_settings()
            default_hid = inventory_manager.get_default_mat_hangar_and_system()[0]
            self_made = plan_aggregator.self_made_type_ids(rows)
            with db.connect("user", "ref", "bp", "mkt") as conn:
                _proc_rows, cost, vol = plan_aggregator.aggregate_procurement(
                    conn,
                    procur,
                    hangar_id=None,
                    default_hangar_id=default_hid,
                    region_id=TRADE_HUB_IDS.get(str(ps.get("mat_hub") or "Jita"), 10000002),
                    price_type=str(ps.get("mat_price_type") or "sell"),
                    price_mult=float(ps.get("mat_mult") or 1.0),
                    self_made=self_made,
                )
                prep_buy_isk = float(cost or 0.0)
                prep_buy_vol = float(vol or 0.0)
        except Exception:
            log.debug("计算备料采购统计失败", exc_info=True)

    return {
        "total": len(rows),
        "running": running,
        "pending": pending,
        "ready": ready,
        "prepared_lines": prepared_lines,
        "prep_buy_isk": round(prep_buy_isk, 2),
        "prep_buy_vol": round(prep_buy_vol, 2),
    }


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


def _snapshot_hangar_items(hangar_id: int) -> tuple[dict[int, tuple[int, float]], dict[int, str]]:
    """读取机库当前 `(数量, 成本价)` 快照与物品名，供入库 diff 使用。"""
    items = inventory_manager.get_items(hangar_id)
    snap: dict[int, tuple[int, float]] = {}
    name_map: dict[int, str] = {}
    for row in items:
        tid = int(row.get("type_id") or 0)
        if not tid:
            continue
        add_qty = int(row.get("quantity") or 0)
        add_cost = float(row.get("cost_price") or 0.0)
        prev_qty, prev_cost = snap.get(tid, (0, 0.0))
        new_qty = prev_qty + add_qty
        avg_cost = (prev_qty * prev_cost + add_qty * add_cost) / new_qty if new_qty > 0 else add_cost
        snap[tid] = (new_qty, avg_cost)
        if row.get("name") or row.get("zh_name"):
            name_map[tid] = str(row.get("zh_name") or row.get("name"))
    return snap, name_map


def _collect_group_plans_for_ids(
    all_plans: list[dict[str, Any]], plan_ids: list[int]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """按计划 ID 列表聚合相关组的 (parents, children)。"""
    wanted = {int(pid) for pid in plan_ids if pid}
    selected = [p for p in all_plans if int(p.get("id") or 0) in wanted]
    return plan_decompose.collect_group_members(all_plans, selected)


@router.get("/gantt")
def get_gantt() -> dict[str, Any]:
    """返回甘特图排期数据（复用 `services/plan_gantt.py`）。"""
    c = get_container()
    try:
        plan_execution.expire_overdue_plans(c.db)
    except Exception:
        log.debug("甘特图刷新同步到期计划失败", exc_info=True)

    plans = plan_service.load_plans("全部")
    by_id = {int(p["id"]): p for p in plans if p.get("id") is not None}
    now = datetime.now(UTC)
    raw_rows = plan_gantt.build_rows(plans, now=now)
    rows: list[dict[str, Any]] = []
    for r in raw_rows:
        pid = int(r.get("planId") or 0)
        src = by_id.get(pid, {})
        act = plan_job_kinds.normalize(src.get("activity"))
        start_h = float(r.get("start") or 0.0)
        dur_h = float(r.get("duration") or 0.0)
        end_text = str(r.get("endText") or "")
        rows.append(
            {
                **r,
                "plan_id": pid,
                "product_name": str(r.get("name") or src.get("product_name") or ""),
                "indent": int(src.get("child_level") or src.get("sub_level") or 0),
                "group_id": int(src.get("group_id") or src.get("group_number") or 0),
                "activity": act,
                "activity_label": _ACTIVITY_LABELS.get(act, act),
                "category": str(src.get("category") or "manufacturing"),
                "status": str(src.get("status") or ""),
                "start_hours": round(start_h, 4),
                "duration_hours": round(dur_h, 4),
                "end_hours": round(start_h + dur_h, 4),
                "end_text": end_text,
            }
        )
    total_h = plan_gantt.max_hours(raw_rows)
    return {
        "rows": rows,
        "axis_start_ms": plan_gantt.axis_start_ms(now),
        "total_hours": total_h,
        "max_hours": total_h,
    }


@router.get("/startable")
def get_startable(
    hangar_id: int | None = Query(default=None),
    activity: str = Query(default="manufacturing"),
    limit: int = Query(default=120, ge=1, le=500),
    only_startable: bool = Query(default=True),
) -> dict[str, Any]:
    """按材料机库库存反查可开工蓝图/制品（复用 `services/bom_expander.reverse_lookup`）。"""
    from services.industry.bom_expander import reverse_lookup

    default_hid, default_sys = inventory_manager.get_default_mat_hangar_and_system()
    eff_hid = int(hangar_id) if hangar_id is not None else default_hid
    if not eff_hid:
        return {"hangar_id": None, "solar_system_id": None, "items": [], "count": 0}

    stock = inventory_manager.get_hangar_stock(eff_hid)
    raw_rows = reverse_lookup(stock, activity=activity, limit=limit)
    items: list[dict[str, Any]] = []
    for row in raw_rows:
        runs = int(row.get("runs") or 0)
        if only_startable and runs <= 0:
            continue
        missing = [[int(tid), int(qty)] for tid, qty in (row.get("missing") or ())]
        items.append(
            {
                "product_type_id": int(row["product_type_id"]),
                "product_name": str(row.get("product_name") or ""),
                "name": str(row.get("product_name") or ""),
                "blueprint_type_id": int(row["blueprint_type_id"]),
                "me_level": int(row.get("me_level") or 0),
                "te_level": int(row.get("te_level") or 0),
                "runs": runs,
                "missing": missing,
                "missing_count": len(missing),
                "material_count": int(row.get("material_count") or 0),
                "selected": runs > 0,
            }
        )
    sys_id = inventory_manager.get_hangar_system_id(eff_hid) or default_sys
    return {
        "hangar_id": eff_hid,
        "solar_system_id": sys_id,
        "items": items,
        "count": len(items),
    }


@router.post("/startable/fill")
def fill_startable_plans(body: StartableFillRequest) -> dict[str, Any]:
    """将反查选中的可开工候选批量创建为 pending 生产计划。"""
    if not body.items:
        return {"ok": True, "created": 0, "plan_ids": [], "failed": []}

    default_hid, default_sys = inventory_manager.get_default_mat_hangar_and_system()
    eff_hid = body.hangar_id if body.hangar_id is not None else default_hid
    sys_id = inventory_manager.get_hangar_system_id(eff_hid) if eff_hid else default_sys
    deposit_hid = (
        body.deposit_hangar_id
        if body.deposit_hangar_id is not None
        else user_settings.get_default_hangar_id("default_deposit_hangar_id")
    )
    ps = user_settings.get_price_settings()
    mat_hub = str(ps.get("mat_hub") or "Jita")
    prod_hub = str(ps.get("prod_hub") or mat_hub)
    c = get_container()

    plan_ids: list[int] = []
    failed: list[str] = []
    for item in body.items:
        name = (
            item.name.strip()
            or industry_dialog_queries.get_item_name(c.db, item.product_type_id)
            or str(item.product_type_id)
        )
        try:
            pid = plan_service.insert_plan(
                item.product_type_id,
                name,
                {
                    "runs": item.runs,
                    "parallels": item.parallels,
                    "me": item.me_level,
                    "te": item.te_level,
                    "char": body.char_name.strip(),
                },
                mat_hub=mat_hub,
                sell_hub=prod_hub,
                facility="",
                solar_system_id=sys_id,
                mat_hangar_id=eff_hid,
                deposit_hangar_id=deposit_hid,
                metrics={},
            )
            if pid > 0:
                plan_ids.append(pid)
            else:
                failed.append(name)
        except Exception:
            log.warning("从库存填充创建计划失败 product_type_id=%s", item.product_type_id, exc_info=True)
            failed.append(name)

    if plan_ids:
        get_event_bus().publish(
            EVENT_PLANS_CHANGED,
            {"action": "fill_from_stock", "count": len(plan_ids), "plan_ids": plan_ids},
        )
    return {"ok": len(failed) == 0, "created": len(plan_ids), "plan_ids": plan_ids, "failed": failed}


@router.get("/price-settings")
def get_price_settings_route() -> dict[str, Any]:
    """返回当前工业价格源与采购/自制策略设置及可选项。"""
    ps = user_settings.get_price_settings()
    broker_pct, broker_src, broker_manual = user_settings.get_buy_order_broker_info(
        hub=str(ps.get("mat_hub") or "Jita")
    )
    return {
        **ps,
        "buy_order_broker_pct": broker_pct,
        "buy_order_broker_source": broker_src,
        "buy_order_broker_is_manual": broker_manual,
        "min_buy_net_save_pct": user_settings.get_min_buy_net_save_pct(),
        "min_buy_net_save_isk": user_settings.get_min_buy_net_save_isk(),
        "min_make_save_pct": user_settings.get_min_make_save_pct(),
        "min_make_save_isk": user_settings.get_min_make_save_isk(),
        "target_child_hours": user_settings.get_target_child_hours(),
        "bp_reuse_strategy": user_settings.get_bp_reuse_strategy(),
        "ignore_tiny_scraps": user_settings.get_ignore_tiny_scraps(),
        "hubs": list(TRADE_HUBS),
        "price_types": list(_PRICE_TYPES),
    }


@router.patch("/price-settings")
def patch_price_settings_route(body: PriceSettingsPatchRequest) -> dict[str, Any]:
    """更新工业价格源与策略门槛设置并持久化到 settings.json，可选同步重算活跃计划。"""
    patch = body.model_dump(exclude_unset=True)
    should_recalc = bool(patch.pop("recalculate", True))
    current = dict(user_settings.get_price_settings())

    for hub_key in ("mat_hub", "prod_hub"):
        if hub_key in patch and patch[hub_key] is not None:
            if patch[hub_key] not in TRADE_HUBS:
                raise HTTPException(status_code=400, detail=f"不支持的贸易中心: {patch[hub_key]}")

    changed = False
    if "buy_order_broker_pct" in body.model_fields_set:
        user_settings.set_buy_order_broker_pct(patch.pop("buy_order_broker_pct", None))
        changed = True
    strategy_keys = (
        ("min_buy_net_save_pct", user_settings.set_min_buy_net_save_pct),
        ("min_buy_net_save_isk", user_settings.set_min_buy_net_save_isk),
        ("min_make_save_pct", user_settings.set_min_make_save_pct),
        ("min_make_save_isk", user_settings.set_min_make_save_isk),
        ("target_child_hours", user_settings.set_target_child_hours),
        ("bp_reuse_strategy", user_settings.set_bp_reuse_strategy),
    )
    for key, setter in strategy_keys:
        if key in patch:
            val = patch.pop(key)
            if val is not None:
                setter(val)
                changed = True

    price_changed = False
    for k, v in patch.items():
        if v is not None and current.get(k) != v:
            current[k] = v
            price_changed = True
            changed = True

    if price_changed:
        user_settings.save_settings({"price_settings": current})

    recalculated = 0
    failed: list[str] = []
    if changed and should_recalc:
        recalculated, failed = _recalculate_active_plans(get_container().db)

    if changed:
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "price_settings", "recalculated": recalculated})

    broker_pct, broker_src, broker_manual = user_settings.get_buy_order_broker_info(
        hub=str(current.get("mat_hub") or "Jita")
    )
    return {
        "ok": True,
        "changed": changed,
        "recalculated": recalculated,
        "failed": failed,
        "settings": current,
        **current,
        "buy_order_broker_pct": broker_pct,
        "buy_order_broker_source": broker_src,
        "buy_order_broker_is_manual": broker_manual,
        "min_buy_net_save_pct": user_settings.get_min_buy_net_save_pct(),
        "min_buy_net_save_isk": user_settings.get_min_buy_net_save_isk(),
        "min_make_save_pct": user_settings.get_min_make_save_pct(),
        "min_make_save_isk": user_settings.get_min_make_save_isk(),
        "target_child_hours": user_settings.get_target_child_hours(),
        "bp_reuse_strategy": user_settings.get_bp_reuse_strategy(),
    }


@router.post("/refresh-prices")
def refresh_prices(body: RefreshPricesRequest | None = None) -> dict[str, Any]:
    """收集活跃计划关联物品并重算价格与利润（`fetch_remote=True` 时异步提交单飞任务）。"""
    req = body or RefreshPricesRequest()
    all_ids, is_cached = plan_service.collect_refresh_type_ids()
    if req.fetch_remote and all_ids:
        from api.jobs import get_job_manager
        from services.importers.getprices import run_price_update

        regions = list(req.regions) if req.regions else None

        def _job(token: Any, report: Any) -> dict[str, Any]:
            report(0, 1, "正在远程拉取市场行情…")
            res = run_price_update(
                regions=regions,
                progress_cb=lambda _pct, msg: report(0, 1, str(msg)) if msg else None,
                should_stop=lambda: token.cancelled,
            )
            if isinstance(res, dict) and res.get("cancelled"):
                return {"ok": False, "cancelled": True}
            updated, failed = _recalculate_active_plans(get_container().db)
            bus = get_event_bus()
            bus.publish(
                EVENT_PRICES_UPDATED,
                {"action": "industry_refresh", "type_count": len(all_ids), "remote_updated": True},
            )
            bus.publish(EVENT_PLANS_CHANGED, {"action": "refresh_prices", "updated": updated})
            report(1, 1, "行情更新并重算完成")
            return {"ok": True, "updated": updated, "failed": failed, "type_count": len(all_ids)}

        job = get_job_manager().submit("data_sync", "刷新市场行情（工业）", _job, dedup_key="data_sync:prices")
        return {
            "ok": True,
            "async": True,
            "job_id": job.id,
            "status": job.status,
            "type_count": len(all_ids),
            "cached_count": is_cached,
        }

    updated, failed = _recalculate_active_plans(get_container().db)
    bus = get_event_bus()
    bus.publish(
        EVENT_PRICES_UPDATED,
        {"action": "industry_refresh", "type_count": len(all_ids), "remote_updated": False},
    )
    bus.publish(EVENT_PLANS_CHANGED, {"action": "refresh_prices", "updated": updated})
    return {
        "ok": True,
        "async": False,
        "type_count": len(all_ids),
        "cached_count": is_cached,
        "remote_updated": False,
        "updated": updated,
        "failed": failed,
    }


@router.post("/save-prices")
def save_prices() -> dict[str, Any]:
    """保存活跃计划及其原料的当前 Jita 价格快照。"""
    count = plan_service.save_price_snapshots()
    get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "save_prices", "count": count})
    return {"ok": True, "count": count}


def _get_occupied_blueprint_owners(db: Any, *, exclude_plan_id: int | None = None) -> dict[int, dict[str, Any]]:
    """查询被其他活跃计划占用的蓝图 ID 到占用计划信息的映射。"""
    owners: dict[int, dict[str, Any]] = {}
    ph = ",".join("?" for _ in PLAN_TERMINAL_STATUSES)
    params: list[Any] = list(PLAN_TERMINAL_STATUSES)
    extra = ""
    if exclude_plan_id is not None:
        extra = " AND b.plan_id <> ?"
        params.append(int(exclude_plan_id))
    with db.connect("user") as conn:
        try:
            rows = conn.execute(
                "SELECT b.blueprint_id, pp.id, COALESCE(pp.product_name, ''), COALESCE(pp.status, 'pending') "
                "FROM plan_blueprint_bindings b "
                "JOIN production_plans pp ON pp.id = b.plan_id "
                f"WHERE pp.status NOT IN ({ph}){extra}",
                tuple(params),
            ).fetchall()
            for bp_id, p_id, p_name, p_status in rows:
                owners[int(bp_id)] = {
                    "plan_id": int(p_id),
                    "product_name": str(p_name or f"#{p_id}"),
                    "status": str(p_status or "pending").lower(),
                }
        except Exception:
            log.debug("查询蓝图占用计划映射失败", exc_info=True)
    return owners


def _count_free_blueprints(
    db: Any, plan: dict[str, Any], *, exclude_plan_id: int | None = None
) -> tuple[int, int, bool]:
    """返回计划对应库存蓝图的 (可用空闲份数, 被其他活跃计划占用份数, 是否存在BPO)。"""
    data = industry_dialog_queries.get_blueprint_picker_data(db, plan)
    bp_tid = data.get("type_id")
    is_bp = bool(data.get("is_blueprint", True))
    if not bp_tid or not is_bp:
        return 0, 0, False
    raw_options = list(data.get("options") or [])
    if not raw_options:
        return 0, 0, False
    pid = exclude_plan_id if exclude_plan_id is not None else int(plan.get("id") or 0)
    occupied = plan_execution.get_occupied_blueprint_ids(db, exclude_plan_id=pid if pid > 0 else None)
    has_bpo = False
    free_cnt = 0
    occ_cnt = 0
    for opt in raw_options:
        oid = int(opt["id"])
        if opt.get("is_bpo"):
            has_bpo = True
            free_cnt += 1
        elif oid in occupied:
            occ_cnt += 1
        else:
            free_cnt += 1
    return free_cnt, occ_cnt, has_bpo


@router.get("/plans/slot-summary")
def get_plans_slot_summary() -> dict[str, Any]:
    """返回制造/反应/科研三类产线的角色总槽位、在产与已规划占用汇总。"""
    return bp_flow_planner.compute_slot_summary(plan_service.load_plans("全部"))


@router.post("/plans/auto-assign-chars")
def auto_assign_chars_route(body: AutoAssignCharsRequest | None = None) -> dict[str, Any]:
    """按长周期优先将待产计划自动分配给剩余槽位最多的角色。"""
    req = body or AutoAssignCharsRequest()
    res = bp_flow_planner.auto_assign_characters(
        get_container().db,
        req.plan_ids or None,
        only_unassigned=req.only_unassigned,
    )
    if int(res.get("assigned") or 0) > 0:
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "auto_assign_chars", "assigned": res["assigned"]})
    return res


@router.get("/plans/blueprint-audit")
def get_blueprint_audit(mother_plan_id: int | None = Query(default=None)) -> dict[str, Any]:
    """扫描待产活跃计划（可选按母项过滤），返回蓝图齐套汇总、流程缺口与单图上限。"""
    c = get_container()
    all_plans = plan_service.load_plans("全部")
    plans = [p for p in all_plans if str(p.get("status") or "").lower() == PLAN_STATUS_PENDING and p.get("id")]
    if mother_plan_id is not None and mother_plan_id > 0:
        mother = next((p for p in all_plans if int(p.get("id") or 0) == int(mother_plan_id)), None)
        if mother is not None:
            mgid = int(mother.get("group_number") or 0)
            filtered: list[dict[str, Any]] = []
            for p in plans:
                pid_i = int(p["id"])
                if pid_i == int(mother_plan_id):
                    filtered.append(p)
                    continue
                src_raw = str(p.get("source_mother_ids") or "")
                srcs = {int(x) for x in src_raw.split(",") if x.strip().isdigit()}
                if int(mother_plan_id) in srcs or (mgid > 0 and int(p.get("group_number") or 0) == mgid):
                    filtered.append(p)
            plans = filtered
        else:
            plans = []
    ready_count = 0
    auto_fixable_count = 0
    short_items: list[dict[str, Any]] = []
    for p in plans:
        pid = int(p["id"])
        state = plan_execution.get_plan_binding_state(pid)
        bound_ids = list(state.get("bound") or [])
        bound_count = len(bound_ids)
        bound_runs = int(state.get("total_bound_runs") or 0)
        need_count = max(1, int(state.get("need") or p.get("parallels") or 1))
        total_runs_needed = max(
            1, int(state.get("total_runs_needed") or (int(p.get("runs") or 1) * max(1, int(p.get("parallels") or 1))))
        )
        missing_runs = int(state.get("missing_runs") or 0)
        if bool(state.get("ready", bound_count >= need_count and missing_runs == 0)):
            ready_count += 1
            continue
        short_count = max(0, need_count - bound_count)
        act = plan_job_kinds.normalize(p.get("activity"))
        bp_data = industry_dialog_queries.get_blueprint_picker_data(c.db, p)
        max_lim = bp_flow_planner.get_blueprint_max_limit(
            c.db, int(bp_data["type_id"]) if bp_data.get("type_id") else None, act
        )
        eff_lim = max_lim if max_lim > 0 else total_runs_needed
        missing_full_copies = math.ceil(missing_runs / eff_lim) if missing_runs > 0 else 0
        free_cnt, occ_cnt, has_bpo = _count_free_blueprints(c.db, p, exclude_plan_id=pid)
        avail_effective = max(free_cnt, 999) if has_bpo else max(0, free_cnt - bound_count)
        can_auto_fix = avail_effective >= max(1, short_count)
        if can_auto_fix:
            auto_fixable_count += 1
        total_avail = bound_count + avail_effective if not has_bpo else need_count
        can_reduce = act in ("manufacturing", "reaction") and 1 <= total_avail < need_count
        short_items.append(
            {
                "plan_id": pid,
                "product_name": str(p.get("product_name") or pid),
                "bp_name": str(p.get("bp_name") or p.get("product_name") or ""),
                "activity": act,
                "is_child": int(p.get("sub_level") or p.get("child_level") or 0) > 0,
                "group_number": int(p.get("group_number") or 0),
                "parallels": int(p.get("parallels") or 1),
                "runs": int(p.get("runs") or 1),
                "calculated_time": int(p.get("calculated_time") or 0),
                "bound_count": bound_count,
                "need_count": need_count,
                "short_count": short_count,
                "max_production_limit": max_lim,
                "total_runs_needed": total_runs_needed,
                "bound_runs": bound_runs,
                "missing_runs": missing_runs,
                "missing_full_copies": missing_full_copies,
                "avail_free_count": 999 if has_bpo else avail_effective,
                "has_bpo": has_bpo,
                "occupied_other_count": occ_cnt,
                "can_auto_fix": can_auto_fix,
                "can_reduce_parallels": can_reduce,
                "suggested_parallels": min(need_count, max(1, total_avail)),
            }
        )
    short_items.sort(key=lambda x: (0 if x["can_auto_fix"] else 1, -x["short_count"], -x["missing_runs"], x["plan_id"]))
    return {
        "total_plans": len(plans),
        "ready_count": ready_count,
        "auto_fixable_count": auto_fixable_count,
        "short_count": len(short_items),
        "mother_plan_id": mother_plan_id,
        "items": short_items,
    }


@router.get("/plans/{plan_id}/blueprints")
def get_plan_blueprint_options(plan_id: int) -> dict[str, Any]:
    """蓝图绑定选择器数据（按活动解析目标蓝图，标注已绑定与他计划冲突锁定）。"""
    plan = _load_plan_or_404(plan_id)
    c = get_container()
    runs = max(int(plan.get("runs") or 1), 1)
    state = plan_execution.get_plan_binding_state(plan_id)
    bound_ids = [int(x) for x in (state.get("bound") or [])]
    bound_set = set(bound_ids)
    need = max(int(state.get("need") or plan.get("parallels") or 1), 1)
    db_runs = max(int(state.get("runs") or runs), 1)

    rule = plan_job_kinds.input_blueprint_rule(plan.get("activity"))
    kind_label = _BP_NEED_KIND_TEXT.get(rule, "蓝图")
    empty_kind_label = _BP_EMPTY_KIND_TEXT.get(rule, "")

    data = industry_dialog_queries.get_blueprint_picker_data(c.db, plan)
    bp_tid = data.get("type_id")
    bp_name = str(data.get("name") or "")
    is_blueprint = bool(data.get("is_blueprint", True))

    empty_hint = ""
    if bp_tid is None:
        act = plan.get("activity") or "manufacturing"
        empty_hint = f"解析不出该计划要绑的输入蓝图（活动：{act}）—— 蓝图库里没有对应的配方行"
    elif not is_blueprint:
        empty_hint = f"该作业的输入是「{bp_name}」，不是蓝图（T3 发明的输入是古遗物），无法在蓝图库里绑定"

    raw_options = list(data.get("options") or []) if (bp_tid is not None and is_blueprint) else []
    occupied_owners = _get_occupied_blueprint_owners(c.db, exclude_plan_id=plan_id) if raw_options else {}
    occupied_others = set(occupied_owners)
    if bp_tid is not None and is_blueprint and not raw_options:
        empty_hint = f"库存里没有「{bp_name}」{empty_kind_label}。可在蓝图管理里从游戏粘贴导入。"

    plan_act = plan_job_kinds.normalize(plan.get("activity"))
    max_limit = (
        bp_flow_planner.get_blueprint_max_limit(c.db, int(bp_tid) if bp_tid else None, plan_act) if is_blueprint else 0
    )
    total_runs_needed = max(1, db_runs * max(1, int(plan.get("parallels") or 1)))
    runs_map = dict(state.get("runs_map") or {})
    unit_sec = (
        (float(plan.get("calculated_time") or 0.0) / max(1, db_runs))
        if float(plan.get("calculated_time") or 0.0) > 0
        else 60.0
    )
    max_avail_bpc = max(
        (int(o.get("available_runs") or 0) for o in raw_options if not o.get("is_bpo")),
        default=0,
    )

    options: list[dict[str, Any]] = []
    for opt in raw_options:
        oid = int(opt["id"])
        is_bpo = bool(opt.get("is_bpo"))
        avail_raw = opt.get("available_runs")
        avail_int = _BIG_INFINITY if is_bpo else int(avail_raw or 0)
        runs_short = (not is_bpo) and (avail_int < db_runs)
        is_bound = oid in bound_set
        occupied_other = bool((opt.get("occupied") or oid in occupied_others) and not is_bound and not is_bpo)
        owner = occupied_owners.get(oid) if occupied_other else None
        owner_status = str(owner["status"]) if owner else ""
        can_reclaim = bool(occupied_other and owner and owner_status == PLAN_STATUS_PENDING)
        is_tiny = (not is_bpo) and bp_flow_planner.is_tiny_scrap_bpc(
            avail_int,
            total_needed_runs=total_runs_needed,
            unit_sec=unit_sec,
            has_larger_alt=(max_avail_bpc > avail_int or any(o.get("is_bpo") for o in raw_options)),
        )
        if occupied_other:
            status_text, status_token = "占用中", "TEXT_SECONDARY"
        elif runs_short:
            status_text, status_token = "流程不足", "ACCENT_ORANGE"
        else:
            status_text, status_token = "可用", "TEXT_PRIMARY"
        options.append(
            {
                "id": oid,
                "is_bpo": is_bpo,
                "type_label": "原图" if is_bpo else "拷贝",
                "me_level": int(opt.get("me_level") or 0),
                "te_level": int(opt.get("te_level") or 0),
                "available_runs": None if is_bpo else avail_int,
                "available_runs_text": "无限" if is_bpo else f"{avail_int:,}",
                "runs_used": runs_map.get(oid) if is_bound else None,
                "is_tiny_scrap": is_tiny,
                "hangar_id": opt.get("hangar_id"),
                "hangar_name": str(opt.get("hangar_name") or ""),
                "bound": is_bound,
                "occupied": occupied_other,
                "occupied_by_plan_id": int(owner["plan_id"]) if owner else None,
                "occupied_by_name": str(owner["product_name"]) if owner else "",
                "occupied_by_status": owner_status,
                "can_reclaim": can_reclaim,
                "disabled": occupied_other and not can_reclaim,
                "runs_short": runs_short,
                "status": status_text,
                "status_token": status_token,
            }
        )

    plan_act = plan_job_kinds.normalize(plan.get("activity"))
    can_invent = False
    t1_bp_id: int | None = None
    t1_bp_name = ""
    if bp_tid and is_blueprint:
        try:
            with c.db.connect("bp", "ref") as bconn:
                if plan_act == "manufacturing":
                    inv_src = research_plans.resolve_invention_source(bconn, int(bp_tid))
                    if inv_src is not None:
                        can_invent = True
                        t1_bp_id = int(inv_src["t1_blueprint_type_id"])
                        t1_bp_name = str(inv_src["t1_name"])
                elif plan_act == "invention":
                    t1_bp_id = int(bp_tid)
                    t1_bp_name = bp_name
        except Exception:
            log.debug("解析蓝图前置来源失败 bp=%s", bp_tid, exc_info=True)

    return {
        "plan_id": plan_id,
        "activity": plan_act,
        "blueprint_type_id": bp_tid,
        "name": name_resolver.normalize_blueprint_zh_name(bp_name),
        "is_blueprint": is_blueprint,
        "kind_label": kind_label,
        "need": need,
        "runs": db_runs,
        "max_production_limit": max_limit,
        "total_runs_needed": total_runs_needed,
        "total_bound_runs": int(state.get("total_bound_runs") or 0),
        "missing_runs": int(state.get("missing_runs") or 0),
        "has_bpo": bool(state.get("has_bpo")),
        "bp_ready": bool(state.get("ready")),
        "bound_ids": bound_ids,
        "capacity": int(state.get("capacity") or 0),
        "empty_hint": empty_hint,
        "can_invent": can_invent,
        "t1_blueprint_type_id": t1_bp_id,
        "t1_blueprint_name": name_resolver.normalize_blueprint_zh_name(t1_bp_name),
        "options": options,
    }


@router.put("/plans/{plan_id}/blueprints")
def save_plan_blueprint_bindings(plan_id: int, body: BlueprintBindingRequest) -> dict[str, Any]:
    """全量替换计划绑定蓝图并发布事件；支持从待产计划抢占改绑及勾选 K 张自动拆为 K 线。"""
    plan = _load_plan_or_404(plan_id)
    c = get_container()
    cleaned_ids = list(dict.fromkeys(int(bid) for bid in body.blueprint_ids if int(bid) > 0))
    runs_by_bp_int: dict[int, int] | None = None
    if body.runs_by_bp:
        runs_by_bp_int = {}
        for k, v in body.runs_by_bp.items():
            try:
                if int(k) > 0 and int(v) > 0:
                    runs_by_bp_int[int(k)] = int(v)
            except (TypeError, ValueError):
                continue

    if cleaned_ids:
        cur_runs = max(1, int(plan.get("runs") or 1))
        cur_par = max(1, int(plan.get("parallels") or 1))
        cur_calc_sec = int(plan.get("calculated_time") or 0)
        total_runs = max(1, cur_runs * cur_par)
        unit_sec = (float(cur_calc_sec) / cur_runs) if cur_calc_sec > 0 else 0.0
        if (
            body.sync_parallels
            and str(plan.get("status") or "").lower() not in PLAN_RUNNING_STATUSES
            and len(cleaned_ids) != cur_par
        ):
            new_p, new_runs, auto_runs_map = bp_flow_planner.allocate_runs_across_selected_blueprints(
                c.db, plan, cleaned_ids, total_runs
            )
            bottleneck_runs = max(auto_runs_map.values()) if auto_runs_map else new_runs
            new_calc_sec = max(1, int(round(unit_sec * bottleneck_runs))) if unit_sec > 0 else cur_calc_sec
            with c.db.connect("user") as conn:
                conn.execute(
                    "UPDATE production_plans SET parallels = ?, runs = ?, calculated_time = ? WHERE id = ?",
                    (new_p, new_runs, new_calc_sec, plan_id),
                )
            if not runs_by_bp_int:
                runs_by_bp_int = auto_runs_map
        elif not runs_by_bp_int:
            _, _, auto_runs_map = bp_flow_planner.allocate_runs_across_selected_blueprints(
                c.db, plan, cleaned_ids, total_runs
            )
            runs_by_bp_int = auto_runs_map

    reclaimed_from: list[int] = []
    if body.force_reclaim and cleaned_ids:
        ph_bp = ",".join("?" for _ in cleaned_ids)
        ph_term = ",".join("?" for _ in PLAN_TERMINAL_STATUSES)
        with c.db.connect("user") as conn:
            conflicts = conn.execute(
                "SELECT b.plan_id, b.blueprint_id, COALESCE(pp.status, 'pending'), COALESCE(ub.is_bpo, 0) "
                "FROM plan_blueprint_bindings b "
                "JOIN production_plans pp ON pp.id = b.plan_id "
                "LEFT JOIN user_blueprints ub ON ub.id = b.blueprint_id "
                f"WHERE b.blueprint_id IN ({ph_bp}) AND b.plan_id <> ? "
                f"AND pp.status NOT IN ({ph_term})",
                (*cleaned_ids, plan_id, *PLAN_TERMINAL_STATUSES),
            ).fetchall()
            for owner_pid, _bid, owner_st, is_bpo in conflicts:
                if bool(is_bpo):
                    continue
                if str(owner_st or "").lower() in PLAN_RUNNING_STATUSES:
                    raise HTTPException(
                        status_code=409,
                        detail=f"蓝图正被在产计划 #{owner_pid} 占用，无法抢占",
                    )
            victim_pids: set[int] = set()
            for owner_pid, bid, _owner_st, is_bpo in conflicts:
                if bool(is_bpo):
                    continue
                conn.execute(
                    "DELETE FROM plan_blueprint_bindings WHERE plan_id = ? AND blueprint_id = ?",
                    (int(owner_pid), int(bid)),
                )
                victim_pids.add(int(owner_pid))
            for vpid in victim_pids:
                rem = conn.execute(
                    "SELECT blueprint_id FROM plan_blueprint_bindings WHERE plan_id = ? LIMIT 1",
                    (vpid,),
                ).fetchone()
                conn.execute(
                    "UPDATE production_plans SET assigned_blueprint_id = ? WHERE id = ?",
                    (int(rem[0]) if rem else None, vpid),
                )
            reclaimed_from = sorted(victim_pids)

    ok = plan_execution.bind_blueprints(plan_id, cleaned_ids, runs_by_bp=runs_by_bp_int)
    if not ok:
        raise HTTPException(
            status_code=409,
            detail="所选蓝图刚被其他活跃计划占用，请刷新后重新选择",
        )
    try:
        _recalculate_active_plans(c.db)
    except Exception:
        log.debug("绑定蓝图后重算计划利润率失败 plan_id=%s", plan_id, exc_info=True)
    state = plan_execution.get_plan_binding_state(plan_id)
    get_event_bus().publish(
        EVENT_PLANS_CHANGED,
        {
            "action": "bind_blueprints",
            "plan_id": plan_id,
            "bound_ids": state.get("bound") or [],
            "reclaimed_from": reclaimed_from,
        },
    )
    return {
        "ok": True,
        "plan_id": plan_id,
        "bound_ids": list(state.get("bound") or []),
        "need": int(state.get("need") or 1),
        "capacity": int(state.get("capacity") or 0),
        "reclaimed_from": reclaimed_from,
        "plan": _load_plan_or_404(plan_id),
    }


@router.post("/plans/{plan_id}/schedule-lines")
def schedule_plan_lines(plan_id: int, body: ScheduleLinesRequest) -> dict[str, Any]:
    """按手动并行数、库存蓝图份数或目标工期拆线（保持总流程守恒，可选自动绑图）。"""
    plan = _load_plan_or_404(plan_id)
    st = str(plan.get("status") or "").lower()
    if st in PLAN_RUNNING_STATUSES:
        raise HTTPException(status_code=400, detail="在产计划不可调整并行线数")
    c = get_container()
    cur_runs = max(1, int(plan.get("runs") or 1))
    cur_par = max(1, int(plan.get("parallels") or 1))
    cur_calc_sec = int(plan.get("calculated_time") or 0)
    total_runs = max(1, cur_runs * cur_par)
    unit_sec = (float(cur_calc_sec) / cur_runs) if cur_calc_sec > 0 else 0.0

    alloc_res: dict[str, Any] | None = None
    act_norm = plan_job_kinds.normalize(plan.get("activity"))
    bp_data_chk = industry_dialog_queries.get_blueprint_picker_data(c.db, plan)
    max_limit = bp_flow_planner.get_blueprint_max_limit(
        c.db, int(bp_data_chk["type_id"]) if bp_data_chk.get("type_id") else None, act_norm
    )
    max_bpc_runs = max(
        (int(o.get("available_runs") or 0) for o in (bp_data_chk.get("options") or []) if not o.get("is_bpo")),
        default=0,
    )
    effective_max_runs = max(max_limit, max_bpc_runs)
    has_bpo_free = any(bool(o.get("is_bpo")) for o in (bp_data_chk.get("options") or []))

    if body.mode == "manual":
        new_p = max(1, min(total_runs, int(body.parallels or cur_par)))
        new_runs = int(body.runs) if (body.runs and int(body.runs) > 0) else max(1, math.ceil(total_runs / new_p))
        if not has_bpo_free and effective_max_runs > 0 and new_runs > effective_max_runs:
            new_p = max(new_p, math.ceil(total_runs / effective_max_runs))
            new_runs = max(1, math.ceil(total_runs / new_p))
    elif body.mode == "by_hours":
        hrs = float(
            body.target_hours if body.target_hours is not None else (user_settings.get_target_child_hours() or 24.0)
        )
        if hrs <= 0 or unit_sec <= 0:
            new_p = 1
        else:
            new_p = max(1, min(total_runs, math.ceil((unit_sec * total_runs) / (hrs * 3600.0))))
        if not has_bpo_free and effective_max_runs > 0:
            new_p = max(new_p, math.ceil(total_runs / effective_max_runs))
        new_runs = max(1, math.ceil(total_runs / new_p))
    else:
        hrs = float(body.target_hours if body.target_hours is not None else user_settings.get_target_child_hours())
        alloc_res = bp_flow_planner.plan_blueprint_flow_allocation(
            c.db,
            plan,
            total_runs=total_runs,
            unit_sec=unit_sec,
            target_hours=hrs,
            exclude_plan_id=plan_id,
        )
        new_p = int(alloc_res["parallels"])
        new_runs = int(alloc_res["runs"])

    time_runs = int(alloc_res.get("bottleneck_runs") or new_runs) if alloc_res else new_runs
    new_calc_sec = max(1, int(round(unit_sec * time_runs))) if unit_sec > 0 else cur_calc_sec
    with c.db.connect("user") as conn:
        conn.execute(
            "UPDATE production_plans SET parallels = ?, runs = ?, calculated_time = ? WHERE id = ?",
            (new_p, new_runs, new_calc_sec, plan_id),
        )
    if body.auto_bind:
        if alloc_res and alloc_res.get("runs_by_bp"):
            bp_ids = [int(a["id"]) for a in alloc_res["allocations"]]
            plan_execution.bind_blueprints(plan_id, bp_ids, runs_by_bp=alloc_res["runs_by_bp"])
        else:
            try:
                plan_execution.resync_plan_bindings(plan_id)
            except Exception:
                try:
                    plan_execution.ensure_plan_auto_bind(plan_id)
                except Exception:
                    log.debug("排线后自动绑图失败 plan_id=%s", plan_id, exc_info=True)
    try:
        _recalculate_active_plans(c.db)
    except Exception:
        log.debug("排线后重算计划利润率失败 plan_id=%s", plan_id, exc_info=True)
    get_event_bus().publish(
        EVENT_PLANS_CHANGED,
        {"action": "schedule_lines", "plan_id": plan_id, "parallels": new_p, "runs": new_runs},
    )
    return {
        "ok": True,
        "plan_id": plan_id,
        "parallels": new_p,
        "runs": new_runs,
        "calculated_time": new_calc_sec,
        "max_production_limit": max_limit,
        "bound_runs": int(alloc_res["bound_runs"]) if alloc_res else None,
        "missing_runs": int(alloc_res["missing_runs"]) if alloc_res else None,
        "skipped_tiny_count": int(alloc_res["skipped_tiny_count"]) if alloc_res else 0,
        "plan": _load_plan_or_404(plan_id),
    }


def _estimate_decompose_line_summary(
    mother: dict[str, Any], line: dict[str, Any], ps: dict[str, Any]
) -> tuple[float | None, float | None]:
    from services.esi.char_config_resolver import resolve_char_config
    from services.market.scoring_service import ScoringService

    try:
        char_name = str(mother.get("char_name") or "").strip()
        char_config = resolve_char_config(char_name=char_name) if char_name else {}
        metrics = ScoringService.calculate_plan_metrics(
            {
                "product_type_id": line["product_type_id"],
                "me_level": int(line.get("me_level") or 0),
                "te_level": int(line.get("te_level") or 0),
                "runs": int(line.get("runs") or 1),
                "parallels": int(line.get("parallels") or 1),
                "solar_system_id": mother.get("solar_system_id"),
                "mat_hangar_id": mother.get("mat_hangar_id"),
            },
            char_config,
            mat_hub=ps.get("mat_hub"),
            sell_hub=ps.get("prod_hub"),
            price_type_mat=ps.get("mat_price_type"),
            price_type_prod=ps.get("prod_price_type"),
            mat_mult=float(ps.get("mat_mult") or 1.0),
            prod_mult=float(ps.get("prod_mult") or 1.0),
            system_id=mother.get("solar_system_id"),
        )
        profit = metrics.get("profit")
        dur = metrics.get("calculated_time")
        return (
            float(profit) if isinstance(profit, int | float) else None,
            float(dur) if isinstance(dur, int | float) else None,
        )
    except Exception:
        log.debug("拆解子项利润估算失败 product_type_id=%s", line.get("product_type_id"), exc_info=True)
        return None, None


@router.post("/plans/{plan_id}/decompose/preview")
def preview_decompose_plan(plan_id: int, body: DecomposePreviewRequest | None = None) -> dict[str, Any]:
    """预览母项递归拆解结果（复用 `services/plan_decompose.py`）。"""
    plan = _load_plan_or_404(plan_id)
    if int(plan.get("sub_level") or plan.get("child_level") or 0) != 0:
        raise HTTPException(status_code=400, detail="仅母项（sub_level=0）可执行拆解")
    req = body or DecomposePreviewRequest()
    eff_hid = req.mat_hangar_id if req.mat_hangar_id is not None else plan.get("mat_hangar_id")
    lines = plan_decompose.decompose_plan(plan, mat_hangar_id=int(eff_hid) if eff_hid else None)
    c = get_container()
    gnum = int(plan.get("group_number") or 0)
    if lines and gnum <= 0:
        gnum = industry_dialog_queries.get_max_group_number(c.db) + 1
    ps = user_settings.get_price_settings()
    mat_hub = str(ps.get("mat_hub") or "Jita")
    price_type_mat = str(ps.get("mat_price_type") or "sell")
    mat_mult = float(ps.get("mat_mult") or 1.0)
    line_tids = list({int(line["product_type_id"]) for line in lines if line.get("product_type_id")})
    self_unit_costs: dict[int, float] = {}
    market_unit_prices: dict[int, float] = {}
    if line_tids:
        try:
            self_unit_costs = c.scoring_service().manufacturing_unit_costs(
                line_tids,
                mat_hub=mat_hub,
                price_type_mat=price_type_mat,
                mat_mult=mat_mult,
                hangar_id=int(eff_hid) if eff_hid else None,
            )
        except Exception:
            log.debug("拆解子项批量自制成本计算失败", exc_info=True)
        try:
            if price_type_mat == "tiered":
                from services.market import tiered_pricing

                tmap = tiered_pricing.get_tiered_prices(
                    c.db,
                    c.pricing_service,
                    line_tids,
                    hub=mat_hub,
                    global_mode="tiered",
                    overrides=user_settings.get_material_price_overrides(),
                    mat_mult=mat_mult,
                )
                market_unit_prices = {
                    tid_r: float(info["unit_price"]) for tid_r, info in tmap.items() if float(info["unit_price"]) > 0
                }
            else:
                hub_rid = TRADE_HUB_IDS.get(mat_hub, 10000002)
                ph = ",".join("?" for _ in line_tids)
                with c.db.connect("mkt") as conn:
                    for tid_r, sell_p, buy_p in conn.execute(
                        f"SELECT type_id, sell_price, buy_price FROM market_prices "
                        f"WHERE region_id = ? AND type_id IN ({ph})",
                        (hub_rid, *line_tids),
                    ).fetchall():
                        p = (buy_p or sell_p) if price_type_mat == "buy" else (sell_p or buy_p)
                        if p:
                            market_unit_prices[int(tid_r)] = float(p) * mat_mult
        except Exception:
            log.debug("拆解子项批量市价查询失败", exc_info=True)

    items: list[dict[str, Any]] = []
    for line in lines:
        tid = int(line["product_type_id"])
        est_profit, est_dur = _estimate_decompose_line_summary(plan, line, ps)
        m_price = market_unit_prices.get(tid)
        s_cost = self_unit_costs.get(tid)
        qty_needed = float(line.get("net_qty") or line.get("quantity") or line.get("required_qty") or 0.0)
        if qty_needed <= 0:
            qty_needed = float(int(line.get("runs") or 1) * int(line.get("parallels") or 1))
        save_amount: float | None = None
        if m_price is not None and s_cost is not None and m_price > 0 and s_cost > 0:
            save_amount = round((m_price - s_cost) * qty_needed, 2)
        items.append(
            {
                **line,
                "group_number": gnum,
                "name": industry_dialog_queries.get_item_name(c.db, tid),
                "profit": est_profit,
                "duration_sec": est_dur,
                "market_unit_price": round(m_price, 2) if m_price is not None else None,
                "self_unit_cost": round(s_cost, 2) if s_cost is not None else None,
                "save_amount": save_amount,
            }
        )
    return {
        "plan_id": plan_id,
        "group_number": gnum if lines else 0,
        "is_empty": len(items) == 0,
        "items": items,
        "count": len(items),
    }


@router.post("/plans/{plan_id}/decompose/apply")
def apply_decompose_plan(plan_id: int, body: DecomposeApplyRequest | None = None) -> dict[str, Any]:
    """确认母项拆解并按引用式全局需求重建子项（可选移除不内造组件）。"""
    from services.infra.bridge_queries import get_child_and_active_mother_plans

    plan = _load_plan_or_404(plan_id)
    if int(plan.get("sub_level") or plan.get("child_level") or 0) != 0:
        raise HTTPException(status_code=400, detail="仅母项（sub_level=0）可执行拆解")
    req = body or DecomposeApplyRequest()
    c = get_container()
    gnum = int(req.group_number or plan.get("group_number") or 0)
    if gnum <= 0:
        gnum = industry_dialog_queries.get_max_group_number(c.db) + 1

    c.plan_repo.update(plan_id, group_number=gnum, sub_level=0)
    res = plan_rebuild.rebuild_children(create=True, prune=True, mother_ids={plan_id})

    removed_count = 0
    removed_types = {int(t) for t in req.removed_type_ids if int(t) > 0}
    if removed_types:
        rows, active_mothers = get_child_and_active_mother_plans(c.db)
        scope = {plan_id}
        outside_active = active_mothers - scope
        ids = plan_decompose.collect_removed_child_ids(rows, removed_types)
        doomed: list[int] = []
        for r in rows:
            cid = int(r["id"])
            if cid not in ids:
                continue
            if str(r.get("status") or "").lower() != PLAN_STATUS_PENDING:
                continue
            sources = {int(x) for x in str(r.get("source_mother_ids") or "").split(",") if x.strip().isdigit()}
            if sources:
                if sources & outside_active:
                    continue
                if not sources & scope:
                    continue
            elif int(r.get("group_number") or 0) != gnum:
                continue
            doomed.append(cid)
        for cid in doomed:
            try:
                plan_execution.release_blueprint(cid)
            except Exception:
                log.debug("释放被移除子项蓝图绑定失败 plan_id=%s", cid, exc_info=True)
        if doomed:
            c.plan_repo.delete_many(doomed)
            removed_count = len(doomed)

    try:
        _recalculate_active_plans(c.db)
    except Exception:
        log.debug("拆解后自动重算计划利润率失败 plan_id=%s", plan_id, exc_info=True)

    get_event_bus().publish(
        EVENT_PLANS_CHANGED,
        {"action": "decompose", "plan_id": plan_id, "group_number": gnum, "removed": removed_count},
    )
    return {
        "ok": True,
        "plan_id": plan_id,
        "group_number": gnum,
        "created": int(res.get("created") or 0),
        "updated": int(res.get("updated") or 0),
        "deleted": int(res.get("deleted") or 0),
        "removed": removed_count,
    }


def _build_child_parallel_rows(
    parents: list[dict[str, Any]],
    children: list[dict[str, Any]],
    overrides: dict[int, int] | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    c = get_container()
    demand_map, output_per_run, durations, available_map = industry_dialog_queries.get_child_parallel_data(
        c.db, parents + children, children
    )
    ov = overrides or {}
    rows: list[dict[str, Any]] = []
    can_accept = True
    for child in children:
        cid = int(child["id"])
        tid = int(child["product_type_id"])
        demand = int(demand_map.get(tid, 0))
        available = int(available_map.get(tid, 0))
        per_run = max(int(output_per_run.get(tid, 1)), 1)
        locked = str(child.get("status") or "").lower() in PLAN_RUNNING_STATUSES
        if locked:
            parallels = int(child.get("parallels") or 1)
            runs = int(child.get("runs") or 1)
        else:
            target_p = max(1, min(1000, int(ov.get(cid, child.get("parallels") or 1))))
            parallels, runs, _net_lines = plan_rebuild.plan_net_runs(demand, per_run, available, target_p)
        output = parallels * runs * per_run
        short = bool(demand and output + available < demand)
        if short and not locked:
            can_accept = False
        gap = demand - available - output
        ledger = f"库存 {available:,}｜净缺口 {max(0, demand - available):,}"
        if short:
            head = "在产，并行/流程数均只读" if locked else "不足"
            check_text, check_token = f"{head}（还差 {gap:,}）｜{ledger}", "ACCENT_RED"
        elif locked:
            check_text, check_token = f"在产，并行/流程数均只读｜{ledger}", "ACCENT_GREEN"
        else:
            check_text, check_token = f"✓ {ledger}", "ACCENT_GREEN"
        rows.append(
            {
                "plan_id": cid,
                "product_type_id": tid,
                "name": industry_dialog_queries.get_item_name(c.db, tid),
                "duration": durations.get(tid, ""),
                "demand": demand,
                "available": available,
                "net_demand": max(0, demand - available),
                "per_run": per_run,
                "parallels": parallels,
                "runs": runs,
                "output": output,
                "locked": locked,
                "short": short,
                "check": check_text,
                "check_token": check_token,
            }
        )
    return rows, can_accept


@router.post("/plans/decompose-batch/preview")
def preview_decompose_plans_batch(body: DecomposeBatchPreviewRequest) -> dict[str, Any]:
    """批量预览多个母项（sub_level=0）的递归拆解结果，合并相同子组件需求并补齐自制对比。"""
    c = get_container()
    ids = list(dict.fromkeys(int(x) for x in body.plan_ids if int(x) > 0))
    mothers = [
        p
        for pid in ids
        if (p := plan_service.load_plan(pid)) is not None and int(p.get("sub_level") or p.get("child_level") or 0) == 0
    ]
    if not mothers:
        raise HTTPException(status_code=400, detail="未选中有效的母项计划（sub_level=0）")

    merged: dict[int, dict[str, Any]] = {}
    for mother in mothers:
        lines = plan_decompose.decompose_plan(mother, mat_hangar_id=mother.get("mat_hangar_id"))
        for line in lines:
            tid = int(line["product_type_id"])
            if tid not in merged:
                merged[tid] = dict(line)
            else:
                merged[tid]["demand"] = int(merged[tid].get("demand") or 0) + int(line.get("demand") or 0)
                merged[tid]["runs"] = int(merged[tid].get("runs") or 1) + int(line.get("runs") or 1)
                merged[tid]["sub_level"] = max(int(merged[tid].get("sub_level") or 1), int(line.get("sub_level") or 1))

    ps = user_settings.get_price_settings()
    mat_hub = str(ps.get("mat_hub") or "Jita")
    price_type_mat = str(ps.get("mat_price_type") or "sell")
    mat_mult = float(ps.get("mat_mult") or 1.0)
    line_tids = list(merged.keys())
    self_unit_costs: dict[int, float] = {}
    market_unit_prices: dict[int, float] = {}
    if line_tids:
        try:
            self_unit_costs = c.scoring_service().manufacturing_unit_costs(
                line_tids, mat_hub=mat_hub, price_type_mat=price_type_mat, mat_mult=mat_mult
            )
        except Exception:
            log.debug("批量拆解自制成本计算失败", exc_info=True)
        try:
            if price_type_mat == "tiered":
                from services.market import tiered_pricing

                tmap = tiered_pricing.get_tiered_prices(
                    c.db,
                    c.pricing_service,
                    line_tids,
                    hub=mat_hub,
                    global_mode="tiered",
                    overrides=user_settings.get_material_price_overrides(),
                    mat_mult=mat_mult,
                )
                market_unit_prices = {
                    tid_r: float(info["unit_price"]) for tid_r, info in tmap.items() if float(info["unit_price"]) > 0
                }
            else:
                hub_rid = TRADE_HUB_IDS.get(mat_hub, 10000002)
                ph = ",".join("?" for _ in line_tids)
                with c.db.connect("mkt") as conn:
                    for tid_r, sell_p, buy_p in conn.execute(
                        f"SELECT type_id, sell_price, buy_price FROM market_prices WHERE region_id = ? AND type_id IN ({ph})",
                        (hub_rid, *line_tids),
                    ).fetchall():
                        p = (buy_p or sell_p) if price_type_mat == "buy" else (sell_p or buy_p)
                        if p:
                            market_unit_prices[int(tid_r)] = float(p) * mat_mult
        except Exception:
            log.debug("批量拆解市价查询失败", exc_info=True)

    ref_mother = mothers[0]
    items: list[dict[str, Any]] = []
    for tid, line in merged.items():
        est_profit, est_dur = _estimate_decompose_line_summary(ref_mother, line, ps)
        m_price = market_unit_prices.get(tid)
        s_cost = self_unit_costs.get(tid)
        qty_needed = float(
            line.get("demand") or line.get("net_qty") or (int(line.get("runs") or 1) * int(line.get("parallels") or 1))
        )
        save_amount: float | None = None
        if m_price is not None and s_cost is not None and m_price > 0 and s_cost > 0:
            save_amount = round((m_price - s_cost) * qty_needed, 2)
        items.append(
            {
                **line,
                "name": industry_dialog_queries.get_item_name(c.db, tid),
                "profit": est_profit,
                "duration_sec": est_dur,
                "market_unit_price": round(m_price, 2) if m_price is not None else None,
                "self_unit_cost": round(s_cost, 2) if s_cost is not None else None,
                "save_amount": save_amount,
            }
        )
    return {
        "mother_ids": [int(m["id"]) for m in mothers],
        "is_empty": len(items) == 0,
        "items": items,
        "count": len(items),
    }


@router.post("/plans/decompose-batch/apply")
def apply_decompose_plans_batch(body: DecomposeBatchApplyRequest) -> dict[str, Any]:
    """批量确认多个母项递归拆解，统一调用 rebuild_children 并移除本轮改外购子项。"""
    from services.infra.bridge_queries import get_child_and_active_mother_plans

    c = get_container()
    ids = list(dict.fromkeys(int(x) for x in body.plan_ids if int(x) > 0))
    mothers = [
        p
        for pid in ids
        if (p := plan_service.load_plan(pid)) is not None and int(p.get("sub_level") or p.get("child_level") or 0) == 0
    ]
    if not mothers:
        raise HTTPException(status_code=400, detail="未选中有效的母项计划（sub_level=0）")

    next_gnum = industry_dialog_queries.get_max_group_number(c.db)
    mother_ids: set[int] = set()
    for m in mothers:
        mid = int(m["id"])
        mother_ids.add(mid)
        gnum = int(m.get("group_number") or 0)
        if gnum <= 0:
            next_gnum += 1
            gnum = next_gnum
        c.plan_repo.update(mid, group_number=gnum, sub_level=0)

    res = plan_rebuild.rebuild_children(create=True, prune=True, mother_ids=mother_ids)

    removed_count = 0
    removed_types = {int(t) for t in body.removed_type_ids if int(t) > 0}
    if removed_types:
        rows, active_mothers = get_child_and_active_mother_plans(c.db)
        outside_active = active_mothers - mother_ids
        rids = plan_decompose.collect_removed_child_ids(rows, removed_types)
        doomed: list[int] = []
        for r in rows:
            cid = int(r["id"])
            if cid not in rids or str(r.get("status") or "").lower() != PLAN_STATUS_PENDING:
                continue
            sources = {int(x) for x in str(r.get("source_mother_ids") or "").split(",") if x.strip().isdigit()}
            if sources and (sources & outside_active or not (sources & mother_ids)):
                continue
            doomed.append(cid)
        for cid in doomed:
            try:
                plan_execution.release_blueprint(cid)
            except Exception:
                log.debug("释放被移除子项蓝图绑定失败 plan_id=%s", cid, exc_info=True)
        if doomed:
            c.plan_repo.delete_many(doomed)
            removed_count = len(doomed)

    try:
        _recalculate_active_plans(c.db)
    except Exception:
        log.debug("拆解后自动重算计划利润率失败 mother_ids=%s", sorted(mother_ids), exc_info=True)

    get_event_bus().publish(
        EVENT_PLANS_CHANGED,
        {"action": "decompose_batch", "mother_ids": sorted(mother_ids), "removed": removed_count},
    )
    return {
        "ok": True,
        "mother_ids": sorted(mother_ids),
        "created": int(res.get("created") or 0),
        "updated": int(res.get("updated") or 0),
        "deleted": int(res.get("deleted") or 0),
        "removed": removed_count,
    }


@router.post("/plans/{plan_id}/child-parallel/preview")
def preview_child_parallel(plan_id: int, body: ChildParallelPreviewRequest | None = None) -> dict[str, Any]:
    """按子项净缺口与目标并行上限预览子项并行配置（支持多选 plan_ids 聚合同组，在产行锁定只读）。"""
    _load_plan_or_404(plan_id)
    req = body or ChildParallelPreviewRequest()
    target_ids = list(dict.fromkeys([plan_id, *(int(x) for x in req.plan_ids if int(x) > 0)]))
    all_plans = plan_service.load_plans("全部")
    parents, children = _collect_group_plans_for_ids(all_plans, target_ids)
    if not children:
        return {"plan_id": plan_id, "rows": [], "can_accept": True, "count": 0}
    overrides = {int(o.plan_id): int(o.parallels) for o in req.overrides}
    rows, can_accept = _build_child_parallel_rows(parents, children, overrides)
    return {"plan_id": plan_id, "rows": rows, "can_accept": can_accept, "count": len(rows)}


@router.post("/plans/{plan_id}/child-parallel/apply")
def apply_child_parallel(plan_id: int, body: ChildParallelApplyRequest) -> dict[str, Any]:
    """应用子项并行配置：支持多选 plan_ids 聚合同组，在产行锁定跳过，其余行写回 parallels 与 runs。"""
    _load_plan_or_404(plan_id)
    target_ids = list(dict.fromkeys([plan_id, *(int(x) for x in body.plan_ids if int(x) > 0)]))
    all_plans = plan_service.load_plans("全部")
    parents, children = _collect_group_plans_for_ids(all_plans, target_ids)
    if not children:
        return {"ok": True, "updated": 0, "skipped_locked": []}
    overrides = {int(u.plan_id): int(u.parallels) for u in body.updates}
    rows, can_accept = _build_child_parallel_rows(parents, children, overrides)
    if not can_accept:
        raise HTTPException(status_code=400, detail="存在可写子项产出不足，无法保存")
    updates: list[tuple[int, dict[str, Any]]] = []
    skipped_locked: list[int] = []
    for row in rows:
        if row["locked"]:
            skipped_locked.append(int(row["plan_id"]))
            continue
        updates.append((int(row["plan_id"]), {"parallels": int(row["parallels"]), "runs": int(row["runs"])}))
    if updates:
        get_container().plan_repo.update_batch(updates)
        get_event_bus().publish(
            EVENT_PLANS_CHANGED,
            {"action": "child_parallel", "plan_id": plan_id, "updated": len(updates)},
        )
    return {"ok": True, "updated": len(updates), "skipped_locked": skipped_locked, "rows": rows}


def _build_mass_parallel_rows(req: MassParallelRequest) -> dict[str, Any]:
    c = get_container()
    all_plans = plan_service.load_plans("全部")
    slot_sum = bp_flow_planner.compute_slot_summary(all_plans)
    mfg_line = slot_sum["lines"]["manufacturing"]
    char_total_slots = int(mfg_line["total"])
    char_running_slots = int(mfg_line["running"])
    char_free_slots = int(mfg_line["free_running"])
    scope = req.scope or "all"
    if req.plan_ids:
        parents, children = _collect_group_plans_for_ids(all_plans, req.plan_ids)
    else:
        parents = [
            p
            for p in all_plans
            if int(p.get("sub_level") or p.get("child_level") or 0) == 0
            and str(p.get("status") or "").lower() == PLAN_STATUS_PENDING
            and plan_job_kinds.normalize(p.get("activity")) in ("manufacturing", "reaction")
        ]
        children = [
            p
            for p in all_plans
            if int(p.get("sub_level") or p.get("child_level") or 0) > 0
            and str(p.get("status") or "").lower() in {PLAN_STATUS_PENDING, *PLAN_RUNNING_STATUSES}
            and plan_job_kinds.normalize(p.get("activity")) in ("manufacturing", "reaction")
        ]

    if scope == "children":
        targets = children
    elif scope == "mothers":
        targets = parents
    else:
        seen_ids: set[int] = set()
        targets = []
        for p in parents + children:
            pid = int(p.get("id") or 0)
            if pid and pid not in seen_ids:
                seen_ids.add(pid)
                targets.append(p)

    if not targets:
        return {
            "mode": req.mode,
            "param": req.param,
            "scope": scope,
            "any_short": False,
            "rows": [],
            "locked_ids": [],
            "before_max_sec": 0,
            "after_max_sec": 0,
            "total_lines_used": 0,
            "char_total_slots": char_total_slots,
            "char_running_slots": char_running_slots,
            "char_free_slots": char_free_slots,
            "bp_short_count": 0,
        }

    demand_map, per_run_map, duration_map, available_map = industry_dialog_queries.get_mass_parallel_data(
        c.db, parents + children, targets
    )
    is_lines = req.mode == "lines"
    overrides_int: dict[int, int] = {}
    if req.overrides:
        for k, v in req.overrides.items():
            try:
                if int(k) > 0 and int(v) >= 1:
                    overrides_int[int(k)] = min(1000, int(v))
            except (TypeError, ValueError):
                continue

    subitems: list[dict[str, Any]] = []
    locked_ids: list[int] = []
    bp_avail_map: dict[int, int] = {}
    total_runs_map: dict[int, int] = {}
    unit_sec_map: dict[int, float] = {}
    for target in targets:
        tid_plan = int(target["id"])
        is_child = int(target.get("sub_level") or target.get("child_level") or 0) > 0
        if str(target.get("status") or "").lower() in PLAN_RUNNING_STATUSES:
            locked_ids.append(tid_plan)
            continue
        prod_tid = int(target["product_type_id"])
        cur_p = max(1, int(target.get("parallels") or 1))
        cur_r = max(1, int(target.get("runs") or 1))
        cur_calc_sec = float(target.get("calculated_time") or 0.0)
        if is_child:
            demand = int(demand_map.get(prod_tid, 0))
            per_run = max(int(per_run_map.get(prod_tid, 1)), 1)
            available = int(available_map.get(prod_tid, 0))
            if demand > 0:
                _par, _runs, total_runs = plan_rebuild.plan_net_runs(demand, per_run, available, cur_p)
            else:
                total_runs = max(1, cur_p * cur_r)
        else:
            total_runs = max(1, cur_p * cur_r)
        q_dur = float(duration_map.get(prod_tid, 0.0))
        if cur_calc_sec > 0 and cur_r > 0:
            unit_sec = cur_calc_sec / cur_r
        elif q_dur > 0 and total_runs > 0:
            unit_sec = q_dur / total_runs
        else:
            unit_sec = 60.0
        free_cnt, _occ_cnt, has_bpo = _count_free_blueprints(c.db, target, exclude_plan_id=tid_plan)
        bp_data_mp = industry_dialog_queries.get_blueprint_picker_data(c.db, target)
        max_lim = bp_flow_planner.get_blueprint_max_limit(
            c.db,
            int(bp_data_mp["type_id"]) if bp_data_mp.get("type_id") else None,
            plan_job_kinds.normalize(target.get("activity")),
        )
        bp_avail = -1 if has_bpo else free_cnt
        bp_avail_map[tid_plan] = bp_avail
        total_runs_map[tid_plan] = max(1, total_runs)
        unit_sec_map[tid_plan] = unit_sec
        subitems.append(
            {
                "id": tid_plan,
                "total_runs": max(1, total_runs),
                "unit_sec": unit_sec,
                "duration_sec": max(1.0, total_runs * unit_sec),
                "bp_cap": 1000000 if has_bpo else max(0, free_cnt),
                "max_limit": max_lim,
                "has_bpo": has_bpo,
            }
        )

    eff_line_budget = min(1000, max(1, req.param))
    if req.slot_cap_mode == "free_running":
        eff_line_budget = max(1, min(eff_line_budget, char_free_slots))
    elif req.slot_cap_mode == "total_slots":
        eff_line_budget = max(1, min(eff_line_budget, char_total_slots))

    alloc = (
        _compute_parallel_makespan(
            subitems,
            eff_line_budget,
            respect_blueprints=req.respect_blueprints,
        )
        if is_lines
        else _compute_parallel_by_duration(
            subitems,
            min(3650, max(1, req.param)),
            respect_blueprints=req.respect_blueprints,
        )
    )
    subitem_meta = {int(s["id"]): s for s in subitems}
    par_by_id = {int(r["id"]): int(r["parallels"]) for r in alloc}

    rows: list[dict[str, Any]] = []
    any_short = False
    locked_set = set(locked_ids)
    before_max_sec = 0
    after_max_sec = 0
    total_lines_used = 0
    bp_short_count = 0
    for target in targets:
        cid = int(target["id"])
        tid = int(target["product_type_id"])
        is_child = int(target.get("sub_level") or target.get("child_level") or 0) > 0
        per_run = max(int(per_run_map.get(tid, 1)), 1)
        demand = int(demand_map.get(tid, 0)) if is_child else 0
        available = int(available_map.get(tid, 0)) if is_child else 0
        cur_p = max(1, int(target.get("parallels") or 1))
        cur_r = max(1, int(target.get("runs") or 1))
        cur_calc_sec = int(target.get("calculated_time") or 0)
        locked = cid in locked_set
        total_runs = total_runs_map.get(cid, max(1, cur_p * cur_r))
        unit_sec = unit_sec_map.get(cid, (cur_calc_sec / cur_r) if (cur_calc_sec > 0 and cur_r > 0) else 60.0)
        before_sec = int(round(cur_calc_sec if cur_calc_sec > 0 else cur_r * unit_sec))

        if locked:
            parallels, runs = cur_p, cur_r
            after_sec = before_sec
        else:
            allocated = overrides_int.get(cid, par_by_id.get(cid, 1))
            meta = subitem_meta.get(cid) or {}
            max_lim_i = int(meta.get("max_limit") or 0)
            has_bpo_i = bool(meta.get("has_bpo"))
            if is_child and demand > 0:
                parallels, runs, _net_lines = plan_rebuild.plan_net_runs(demand, per_run, available, allocated)
            else:
                parallels = max(1, min(total_runs, allocated))
                runs = max(1, math.ceil(total_runs / parallels))
            if not has_bpo_i and max_lim_i > 0 and runs > max_lim_i:
                parallels = max(parallels, math.ceil(total_runs / max_lim_i))
                runs = max(1, math.ceil(total_runs / parallels))
            after_sec = max(1, int(round(runs * unit_sec)))

        before_max_sec = max(before_max_sec, before_sec)
        after_max_sec = max(after_max_sec, after_sec)
        total_lines_used += parallels

        bp_avail = bp_avail_map.get(cid, 0)
        bp_short = bool(not locked and bp_avail >= 0 and bp_avail < parallels)
        if bp_short:
            bp_short_count += 1

        output = parallels * runs * per_run
        short = bool(is_child and demand and output + available < demand)
        gap = demand - available - output
        any_short = any_short or short
        if locked:
            check_text = f"在产只读（还差 {gap:,}）" if short else "在产只读"
            check_token = "ACCENT_RED" if short else "ACCENT_YELLOW"
        elif short:
            check_text = f"不足（还差 {gap:,}）"
            check_token = "ACCENT_RED"
        elif bp_short:
            check_text = f"缺 {parallels - bp_avail} 张蓝图"
            check_token = "ACCENT_YELLOW"
        else:
            check_text = "✓"
            check_token = "ACCENT_GREEN"
        rows.append(
            {
                "plan_id": cid,
                "product_type_id": tid,
                "name": str(target.get("product_name") or industry_dialog_queries.get_item_name(c.db, tid)),
                "is_child": is_child,
                "demand": demand,
                "available": available,
                "net_demand": max(0, demand - available) if is_child else total_runs * per_run,
                "current_parallels": cur_p,
                "current_runs": cur_r,
                "current_output": cur_p * cur_r * per_run,
                "before_sec": before_sec,
                "after_sec": after_sec,
                "parallels": parallels,
                "runs": runs,
                "output": output,
                "bp_avail": bp_avail,
                "bp_short": bp_short,
                "max_production_limit": int((subitem_meta.get(cid) or {}).get("max_limit") or 0),
                "char_name": str(target.get("char_name") or ""),
                "locked": locked,
                "short": short,
                "check": check_text,
                "check_token": check_token,
            }
        )

    rows.sort(key=lambda r: (0 if not r["is_child"] else 1, -int(r["before_sec"])))
    return {
        "mode": req.mode,
        "param": req.param,
        "scope": scope,
        "any_short": any_short,
        "locked_ids": locked_ids,
        "before_max_sec": before_max_sec,
        "after_max_sec": after_max_sec,
        "total_lines_used": total_lines_used,
        "char_total_slots": char_total_slots,
        "char_running_slots": char_running_slots,
        "char_free_slots": char_free_slots,
        "bp_short_count": bp_short_count,
        "rows": rows,
        "count": len(rows),
    }


@router.post("/plans/mass-parallel/preview")
def preview_mass_parallel(body: MassParallelRequest) -> dict[str, Any]:
    """批量并行预览：支持 `lines`（Makespan 最优）与 `days` 双模式，锁定 `running` 行。"""
    return _build_mass_parallel_rows(body)


@router.post("/plans/mass-parallel/apply")
def apply_mass_parallel(body: MassParallelRequest) -> dict[str, Any]:
    """批量并行应用：锁定 `running` 行不改动，更新并行/流程/工期并可选自动绑图。"""
    c = get_container()
    result = _build_mass_parallel_rows(body)
    updates: list[tuple[int, dict[str, Any]]] = []
    for row in result["rows"]:
        if row["locked"]:
            continue
        updates.append(
            (
                int(row["plan_id"]),
                {
                    "parallels": int(row["parallels"]),
                    "runs": int(row["runs"]),
                    "calculated_time": int(row["after_sec"]),
                },
            )
        )
    if updates:
        c.plan_repo.update_batch(updates)
        if body.auto_bind:
            for pid, _patch in updates:
                try:
                    plan_execution.resync_plan_bindings(pid)
                except Exception:
                    try:
                        plan_execution.ensure_plan_auto_bind(pid)
                    except Exception:
                        log.debug("大规模并行后绑图失败 plan_id=%s", pid, exc_info=True)
        if body.auto_assign_chars:
            try:
                bp_flow_planner.auto_assign_characters(
                    c.db,
                    [pid for pid, _ in updates],
                    only_unassigned=True,
                )
            except Exception:
                log.debug("大规模并行后自动分配角色失败", exc_info=True)
        try:
            _recalculate_active_plans(c.db)
        except Exception:
            log.debug("大规模并行后重算计划利润率失败", exc_info=True)
        get_event_bus().publish(
            EVENT_PLANS_CHANGED,
            {"action": "mass_parallel", "mode": body.mode, "updated": len(updates)},
        )
    return {
        "ok": True,
        "updated": len(updates),
        "skipped_locked": result["locked_ids"],
        **result,
    }


def _select_plans_for_completion(plan_ids: list[int]) -> list[dict[str, Any]]:
    rows = plan_service.load_plans("全部")
    if plan_ids:
        wanted = {int(pid) for pid in plan_ids if pid}
        return [p for p in rows if int(p.get("id") or 0) in wanted]
    return [p for p in rows if str(p.get("status") or "").lower() == "ready"]


@router.post("/plans/complete-preflight")
def complete_preflight(body: CompletePreflightRequest | None = None) -> dict[str, Any]:
    """批量下线预检：逐行检查蓝图流程缺口并列出待回填实际产出的发明计划。"""
    req = body or CompletePreflightRequest()
    c = get_container()
    plans = _select_plans_for_completion(req.plan_ids)
    hangars = inventory_manager.get_hangars()
    default_hid = user_settings.get_default_hangar_id("default_deposit_hangar_id")

    shortfalls: list[dict[str, Any]] = []
    inventions: list[dict[str, Any]] = []
    plan_items: list[dict[str, Any]] = []
    for p in plans:
        pid = int(p.get("id") or 0)
        name = str(p.get("product_name") or pid)
        short = None
        if pid:
            try:
                short = plan_execution.binding_shortfall(pid)
            except Exception:
                log.debug("下线预检蓝图短板查询失败 plan_id=%s", pid, exc_info=True)
        if short:
            shortfalls.append({"plan_id": pid, "name": name, "reason": short})
        pending_inv = plan_completion_service.is_pending_invention(p)
        inv_info = plan_completion_service.invention_row(p, container=c) if pending_inv else None
        if inv_info:
            inventions.append(inv_info)
        plan_items.append(
            {
                "plan_id": pid,
                "name": name,
                "status": str(p.get("status") or ""),
                "activity": plan_job_kinds.normalize(p.get("activity")),
                "deposit_hangar_id": p.get("deposit_hangar_id") or default_hid,
                "bp_short": short,
                "needs_invention_outcome": pending_inv,
                "invention": inv_info,
            }
        )

    return {
        "plans": plan_items,
        "count": len(plan_items),
        "shortfalls": shortfalls,
        "has_bp_short": len(shortfalls) > 0,
        "inventions": inventions,
        "has_pending_inventions": len(inventions) > 0,
        "hangars": hangars,
        "default_deposit_hangar_id": default_hid,
    }


@router.post("/plans/complete-batch")
def complete_batch(body: CompleteBatchRequest) -> dict[str, Any]:
    """批量下线结算：支持逐行入库机库、蓝图缺口强制放行与发明实际产出回填。"""
    c = get_container()
    default_hid = int(body.default_deposit_hangar_id or body.deposit_hangar_id or 0)
    if body.items:
        id_order = [int(it.plan_id) for it in body.items]
        hangar_map = {int(it.plan_id): int(it.deposit_hangar_id or default_hid or 0) for it in body.items}
    else:
        id_order = [int(pid) for pid in body.plan_ids if int(pid) > 0]
        hangar_map = dict.fromkeys(id_order, default_hid)

    all_plans = {int(p["id"]): p for p in plan_service.load_plans("全部") if p.get("id") is not None}
    targets = [all_plans[pid] for pid in id_order if pid in all_plans]
    if not targets:
        return {"ok": True, "completed": 0, "deposited": 0, "removed": 0, "failed": [], "skipped": [], "notices": []}

    hangar_ids = [hangar_map.get(int(p["id"]), default_hid) for p in targets]
    outcome_map: dict[int, tuple[int, int]] = {}
    for key, val in body.outcomes.items():
        if str(key).isdigit():
            outcome_map[int(key)] = (int(val.actual_output_runs), int(val.actual_bpc_count))

    def _provider(pending_plans: list[dict[str, Any]]) -> dict[int, tuple[int, int]]:
        return {int(p["id"]): outcome_map[int(p["id"])] for p in pending_plans if int(p.get("id") or 0) in outcome_map}

    res = plan_completion_service.complete_plans(
        targets,
        default_hid,
        ask_outcome=bool(outcome_map),
        allow_bp_short=body.allow_bp_short,
        update_hangar=True,
        hangar_ids=hangar_ids,
        outcome_provider=_provider if outcome_map else None,
        container=c,
    )
    if int(res.get("completed") or 0) > 0:
        bus = get_event_bus()
        bus.publish(EVENT_PLANS_CHANGED, {"action": "complete_batch", "completed": int(res["completed"])})
        bus.publish(EVENT_INVENTORY_CHANGED, {"action": "complete_batch", "deposited": int(res.get("deposited") or 0)})
    return {"ok": len(res.get("failed") or []) == 0, **res}


@router.post("/procurement/import-wallet")
def import_procurement_wallet(body: ProcurementWalletImportRequest) -> dict[str, Any]:
    """解析钱包交易买入行并加权入库至对应原料机库（复用 `inventory_clipboard_service` 与 `inventory_manager`）。"""
    from services.storage.inventory_import import compute_import_diff

    default_hid = inventory_manager.get_default_mat_hangar_and_system()[0]
    hangar_id = int(body.hangar_id or default_hid or 0)
    if hangar_id <= 0:
        raise HTTPException(status_code=400, detail="请指定有效的 hangar_id 或配置默认材料机库")

    stats: dict[str, Any] = {}
    parsed_preview: list[dict[str, Any]] = []
    unmatched_count = 0
    total_cost = 0.0
    if isinstance(body.items, list):
        raw_items = body.items
    elif body.text.strip():
        parsed, stats = inventory_clipboard_service.parse_purchase_clipboard(body.text)
        raw_items = []
        for r in parsed:
            tid = r.get("type_id")
            qty = int(r.get("qty") or 0)
            up = float(r.get("unit_price") or 0.0)
            matched = tid is not None
            if not matched:
                unmatched_count += 1
            else:
                total_cost += qty * up
            parsed_preview.append(
                {
                    "time": str(r.get("time") or ""),
                    "type_id": int(tid) if tid is not None else None,
                    "name": str(r.get("zh_name") or r.get("raw_name") or ""),
                    "raw_name": str(r.get("raw_name") or ""),
                    "qty": qty,
                    "unit_price": round(up, 2),
                    "total_price": round(qty * up, 2),
                    "seller": str(r.get("seller") or ""),
                    "status": str(r.get("status") or ("matched" if matched else "unmatched")),
                }
            )
            raw_items.append({"type_id": tid, "qty": qty, "unit_price": up, "selected": matched})
    else:
        raise HTTPException(status_code=400, detail="请提供 text 或 items")

    before, names_before = _snapshot_hangar_items(hangar_id)
    data: list[tuple[int, int, float, int | None]] = []
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        selected = entry.get("selected") if "selected" in entry else entry.get("checked", True)
        if not selected:
            continue
        tid_raw = entry.get("type_id")
        if not tid_raw:
            unmatched_count += 1
            continue
        qty = int(entry.get("qty", entry.get("quantity", 0)) or 0)
        up = max(0.0, float(entry.get("unit_price", entry.get("cost_price", 0.0)) or 0.0))
        if qty <= 0:
            continue
        data.append((int(tid_raw), qty, up, None))

    added, _moved = inventory_manager.apply_inventory_import(hangar_id, data, "incremental") if data else (0, 0)
    after, names_after = _snapshot_hangar_items(hangar_id)
    changes = compute_import_diff(
        before, after, {**names_before, **names_after}, list(dict.fromkeys([*before, *after]))
    )
    if added > 0:
        bus = get_event_bus()
        bus.publish(EVENT_INVENTORY_CHANGED, {"action": "import_wallet", "hangar_id": hangar_id, "added": added})
        bus.publish(
            EVENT_PLANS_CHANGED, {"action": "procurement_import_wallet", "hangar_id": hangar_id, "added": added}
        )

    return {
        "ok": True,
        "hangar_id": hangar_id,
        "added": added,
        "unmatched_count": unmatched_count,
        "sales_skipped": int(stats.get("sales") or 0),
        "unparsed_lines": int(stats.get("unparsed") or 0),
        "total_cost": round(total_cost, 2),
        "changes": changes,
        "items": parsed_preview,
    }


@router.get("/hangars/{hangar_id}/material-coverage")
def get_hangar_material_coverage(hangar_id: int) -> dict[str, Any]:
    """返回指定机库内原料对关联活跃计划的覆盖率详情。"""
    hangar_name = inventory_manager.get_hangar_name(hangar_id) or f"机库 #{hangar_id}"
    plans = plan_execution.get_plans_for_mat_hangar(hangar_id)
    status_cn = {"pending": "待生产", "in_progress": "生产中", "running": "生产中", "ready": "待完成"}
    if not plans:
        return {
            "hangar_id": hangar_id,
            "hangar_name": hangar_name,
            "plans": [],
            "plans_summary": "关联计划 0 条",
            "items": [],
            "missing_kind": 0,
            "missing_total": 0,
            "coverage_pct": 100.0,
        }

    names = [
        f"「{p.get('product_name') or p.get('product_type_id', '')}」({status_cn.get(str(p.get('status') or ''), str(p.get('status') or ''))})"
        for p in plans
    ]
    head = " | ".join(names[:6])
    summary = f"{head} 等 {len(plans)} 条计划" if len(plans) > 6 else f"{head} · 共 {len(plans)} 条计划"

    rows = plan_execution.aggregate_material_requirements(plans, hangar_id)
    total_need = sum(int(r.get("need") or 0) for r in rows)
    total_covered = sum(min(int(r.get("need") or 0), int(r.get("owned") or 0)) for r in rows)
    missing_kind = sum(1 for r in rows if int(r.get("missing") or 0) > 0)
    missing_total = sum(int(r.get("missing") or 0) for r in rows)
    coverage_pct = round((total_covered / total_need) * 100.0, 2) if total_need > 0 else 100.0

    return {
        "hangar_id": hangar_id,
        "hangar_name": hangar_name,
        "plans": [
            {
                "id": int(p["id"]),
                "product_type_id": int(p.get("product_type_id") or 0),
                "product_name": str(p.get("product_name") or ""),
                "status": str(p.get("status") or ""),
            }
            for p in plans
            if p.get("id") is not None
        ],
        "plans_summary": summary,
        "items": rows,
        "missing_kind": missing_kind,
        "missing_total": missing_total,
        "coverage_pct": coverage_pct,
    }


@router.get("/research/preview")
def preview_research_plan(
    type_id: int = Query(..., gt=0),
    activity: str = Query(default="invention"),
    char_name: str = Query(default=""),
    mat_hangar_id: int | None = Query(default=None),
    runs: int = Query(default=10, ge=1, le=10000),
    parallels: int = Query(default=1, ge=1, le=100),
    current_level: int = Query(default=0, ge=0, le=19),
    target_level: int = Query(default=10, ge=1, le=20),
    target_bp_id: int | None = Query(default=None),
) -> dict[str, Any]:
    """智能解析 T1/T2 成品或蓝图，返回真实成功率、预期时长、库存蓝图现状及 9 种解码器对比。"""
    from domain.research import (
        ACTIVITY_COPYING,
        ACTIVITY_INVENTION,
        ACTIVITY_RESEARCH_ME,
        ACTIVITY_RESEARCH_TE,
        ADV_INDUSTRY_TIME_SKILL,
        DECRYPTORS,
        MAX_ME_LEVEL,
        MAX_TE_LEVEL,
        METALLURGY_TIME_SKILL,
        RESEARCH_TIME_SKILL,
        SCIENCE_TIME_SKILL,
    )
    from services.esi.char_config_resolver import resolve_char_config
    from services.industry.research_scoring import calculate_research_metrics, research_skill_levels

    norm_act = _RESEARCH_ACTIVITY_MAP.get(activity.strip().lower(), activity.strip().lower())
    if norm_act not in (ACTIVITY_INVENTION, ACTIVITY_COPYING, ACTIVITY_RESEARCH_ME, ACTIVITY_RESEARCH_TE):
        norm_act = ACTIVITY_INVENTION

    c = get_container()
    ps = user_settings.get_price_settings()
    mat_hub = str(ps.get("mat_hub") or "Jita")
    sell_hub = str(ps.get("prod_hub") or "Jita")
    price_type_mat = str(ps.get("mat_price_type") or "sell")
    price_type_prod = str(ps.get("prod_price_type") or "sell")

    char_cfg = resolve_char_config(char_name=char_name.strip()) if char_name.strip() else {}
    skills_map = (char_cfg or {}).get("skills", {}) or {}

    eff_hid = mat_hangar_id
    solar_system_id: int | None = None
    facility_name = ""
    structure_cost_mult = 1.0
    structure_time_mod = 1.0
    fac_tax = 0.25
    with c.db.connect("user") as uconn:
        if not eff_hid:
            settings_data = user_settings.load_settings()
            eff_hid = settings_data.get("default_research_hangar_id") or settings_data.get("default_mat_hangar_id")
        if eff_hid:
            hrow = uconn.execute(
                "SELECT solar_system_id, name FROM hangars WHERE id = ? LIMIT 1",
                (int(eff_hid),),
            ).fetchone()
            if hrow:
                solar_system_id = int(hrow[0]) if hrow[0] else None
                facility_name = str(hrow[1] or "")
                try:
                    hcfg = uconn.execute(
                        "SELECT COALESCE(tax_rate, 0.25), COALESCE(time_bonus, 0), COALESCE(cost_bonus, 0) "
                        "FROM hangar_industry_config WHERE hangar_id = ? LIMIT 1",
                        (int(eff_hid),),
                    ).fetchone()
                    if hcfg:
                        fac_tax = float(hcfg[0] or 0.25)
                        structure_time_mod = max(0.01, 1.0 - float(hcfg[1] or 0.0) / 100.0)
                        structure_cost_mult = max(0.01, 1.0 - float(hcfg[2] or 0.0) / 100.0)
                except Exception:
                    log.debug("读取科研机库配置失败 hangar_id=%s", eff_hid, exc_info=True)
    if not solar_system_id:
        solar_system_id = 30000142

    def _item_name(conn, tid: int) -> str:
        r = conn.execute("SELECT zh_name, en_name FROM item WHERE type_id = ? LIMIT 1", (int(tid),)).fetchone()
        return str((r[0] or r[1] or tid) if r else tid)

    resolved_bp_id = int(type_id)
    with c.db.connect("bp", "ref") as conn:
        is_bp = (
            conn.execute(
                "SELECT 1 FROM blueprint_activities WHERE blueprint_type_id = ? LIMIT 1",
                (resolved_bp_id,),
            ).fetchone()
            is not None
        )
        if not is_bp:
            m_row = conn.execute(
                "SELECT blueprint_type_id FROM blueprint_products "
                "WHERE activity IN ('manufacturing', 'reaction') AND product_type_id = ? LIMIT 1",
                (resolved_bp_id,),
            ).fetchone()
            if m_row and m_row[0]:
                resolved_bp_id = int(m_row[0])

        t1_bp_id = 0
        t1_name = ""
        outcomes: list[dict[str, Any]] = []
        selected_t2_bp_id = 0
        max_prod_limit = 0
        if norm_act == ACTIVITY_INVENTION:
            src = research_plans.resolve_invention_source(conn, resolved_bp_id)
            if src is not None:
                t1_bp_id = int(src["t1_blueprint_type_id"])
                t1_name = str(src["t1_name"])
                outcomes = list(src["outcomes"])
                selected_t2_bp_id = int(target_bp_id) if target_bp_id else resolved_bp_id
                if not any(int(o["blueprint_type_id"]) == selected_t2_bp_id for o in outcomes):
                    selected_t2_bp_id = int(outcomes[0]["blueprint_type_id"]) if outcomes else resolved_bp_id
            else:
                out_rows = conn.execute(
                    "SELECT product_type_id, probability FROM blueprint_products "
                    "WHERE activity = 'invention' AND blueprint_type_id = ? ORDER BY product_type_id",
                    (resolved_bp_id,),
                ).fetchall()
                if out_rows:
                    t1_bp_id = resolved_bp_id
                    t1_name = _item_name(conn, t1_bp_id)
                    for o_bp, prob in out_rows:
                        outcomes.append(
                            {
                                "blueprint_type_id": int(o_bp),
                                "name": _item_name(conn, int(o_bp)),
                                "base_probability": float(prob or 0.0),
                            }
                        )
                    selected_t2_bp_id = int(target_bp_id) if target_bp_id else int(outcomes[0]["blueprint_type_id"])
                    if not any(int(o["blueprint_type_id"]) == selected_t2_bp_id for o in outcomes):
                        selected_t2_bp_id = int(outcomes[0]["blueprint_type_id"])
            if t1_bp_id:
                s1, s2, enc, skill_note = research_skill_levels(conn, t1_bp_id, "invention", skills_map)
            else:
                skill_note = ""
        else:
            lim_row = conn.execute(
                "SELECT max_production_limit FROM blueprint_activities "
                "WHERE blueprint_type_id = ? AND activity = 'copying' LIMIT 1",
                (resolved_bp_id,),
            ).fetchone()
            max_prod_limit = int(lim_row[0] or 0) if lim_row else 0
            skill_note = ""

        bp_display_name = _item_name(
            conn, selected_t2_bp_id if norm_act == ACTIVITY_INVENTION and selected_t2_bp_id else resolved_bp_id
        )

    owned_query_bp = t1_bp_id if norm_act == ACTIVITY_INVENTION and t1_bp_id else resolved_bp_id
    owned_bpos: list[dict[str, Any]] = []
    owned_bpcs: list[dict[str, Any]] = []
    try:
        with c.db.connect("user") as uconn:
            for bid, is_bpo, me_l, te_l, b_runs, b_qty, hid in uconn.execute(
                "SELECT id, is_bpo, me_level, te_level, runs, quantity, hangar_id "
                "FROM user_blueprints WHERE blueprint_type_id = ? ORDER BY is_bpo DESC, me_level DESC, runs DESC",
                (owned_query_bp,),
            ).fetchall():
                item = {
                    "id": int(bid),
                    "is_bpo": bool(is_bpo),
                    "me_level": int(me_l or 0),
                    "te_level": int(te_l or 0),
                    "runs": int(b_runs or 0),
                    "quantity": int(b_qty or 1),
                    "hangar_id": int(hid or 0) if hid else None,
                }
                if is_bpo:
                    owned_bpos.append(item)
                else:
                    owned_bpcs.append(item)
    except Exception:
        log.debug("查询库存蓝图现状失败 bp=%s", owned_query_bp, exc_info=True)

    time_skills = {
        "高级工业理论": int(skills_map.get(ADV_INDUSTRY_TIME_SKILL, 0) or 0),
        "科学原理": int(skills_map.get(SCIENCE_TIME_SKILL, 0) or 0),
        "研究概论": int(skills_map.get(RESEARCH_TIME_SKILL, 0) or 0),
        "冶金学": int(skills_map.get(METALLURGY_TIME_SKILL, 0) or 0),
    }

    if norm_act == ACTIVITY_INVENTION:
        if not t1_bp_id or not selected_t2_bp_id:
            return {
                "ok": False,
                "activity": norm_act,
                "message": "该物品/蓝图没有对应的 T2 发明路径",
                "resolved_blueprint_type_id": resolved_bp_id,
                "outcomes": [],
                "decryptor_comparison": [],
            }
        eff_runs = max(1, int(runs))
        eff_parallels = max(1, int(parallels))
        dec_list: list[Any] = [None, *DECRYPTORS.values()]
        comparison: list[dict[str, Any]] = []
        for dec in dec_list:
            m = calculate_research_metrics(
                {
                    "product_type_id": selected_t2_bp_id,
                    "blueprint_type_id": selected_t2_bp_id,
                    "activity": ACTIVITY_INVENTION,
                    "decryptor_type_id": dec.type_id if dec else None,
                },
                char_cfg,
                activity=ACTIVITY_INVENTION,
                mat_hub=mat_hub,
                sell_hub=sell_hub,
                price_type_mat=price_type_mat,
                price_type_prod=price_type_prod,
                system_id=solar_system_id,
                effective_system_id=solar_system_id,
                structure_cost_mult=structure_cost_mult,
                structure_time_mod=structure_time_mod,
                fac_tax=fac_tax,
                runs=eff_runs,
                parallels=eff_parallels,
            )
            bd = m.get("breakdown") or {}
            comparison.append(
                {
                    "decryptor_type_id": dec.type_id if dec else None,
                    "decryptor_name": dec.name if dec else "不使用解码器",
                    "prob_mult": float(dec.prob_mult) if dec else 1.0,
                    "runs_mod": int(dec.runs_mod) if dec else 0,
                    "me_mod": int(dec.me_mod) if dec else 0,
                    "te_mod": int(dec.te_mod) if dec else 0,
                    "success_rate": float(bd.get("success_rate") or 0.0),
                    "base_probability": float(bd.get("base_probability") or 0.0),
                    "runs_per_bpc": int(bd.get("runs_per_bpc") or 1),
                    "base_runs": int(bd.get("base_runs") or 1),
                    "output_me": int(bd.get("output_me") or 2),
                    "output_te": int(bd.get("output_te") or 4),
                    "attempts": int(bd.get("attempts") or (eff_runs * eff_parallels)),
                    "expected_runs": float(bd.get("expected_runs") or 0.0),
                    "expected_bpc": round(float(bd.get("attempts") or 0) * float(bd.get("success_rate") or 0.0), 2),
                    "material_cost": float(bd.get("material_cost") or 0.0),
                    "fee": float(bd.get("installation_fee") or 0.0),
                    "total_cost": float(bd.get("total_cost") or 0.0),
                    "bpc_unit_cost": float(bd.get("bpc_unit_cost") or 0.0),
                    "time_per_job": int(bd.get("time_per_job") or 0),
                    "total_time": int(bd.get("total_time") or 0),
                    "downstream_available": bool(bd.get("downstream_available", False)),
                    "downstream_product_name": str(bd.get("downstream_product_name") or ""),
                    "downstream_revenue_per_run": float(bd.get("downstream_revenue_per_run") or 0.0),
                    "downstream_mfg_cost_per_run": float(bd.get("downstream_mfg_cost_per_run") or 0.0),
                    "expected_net_profit_per_run": float(bd.get("expected_net_profit_per_run") or 0.0),
                    "expected_total_profit": float(bd.get("expected_total_profit") or 0.0),
                    "expected_margin_pct": float(bd.get("expected_margin_pct") or 0.0),
                    "sci": float(bd.get("sci") or 0.0),
                    "recommended": False,
                }
            )
        avail_rows = [r for r in comparison if r["downstream_available"]]
        if avail_rows:
            best = max(avail_rows, key=lambda r: r["expected_margin_pct"])
            best["recommended"] = True
        else:
            best = min(comparison, key=lambda r: r["bpc_unit_cost"] if r["bpc_unit_cost"] > 0 else float("inf"))
            best["recommended"] = True

        total_t1_bpc_runs = sum(b["runs"] * b["quantity"] for b in owned_bpcs)
        return {
            "ok": True,
            "activity": norm_act,
            "t1_blueprint_type_id": t1_bp_id,
            "t1_blueprint_name": t1_name,
            "selected_blueprint_type_id": selected_t2_bp_id,
            "selected_blueprint_name": bp_display_name,
            "outcomes": outcomes,
            "solar_system_id": solar_system_id,
            "facility_name": facility_name,
            "mat_hangar_id": eff_hid,
            "skill_note": skill_note,
            "time_skills": time_skills,
            "owned_bpos": owned_bpos,
            "owned_bpcs": owned_bpcs,
            "owned_t1_bpc_runs": total_t1_bpc_runs,
            "sci": comparison[0]["sci"] if comparison else 0.0,
            "structure_time_mod": round(structure_time_mod, 4),
            "structure_cost_mult": round(structure_cost_mult, 4),
            "decryptor_comparison": comparison,
        }

    # copying / ME / TE
    eff_cur = int(current_level)
    eff_tgt = int(target_level)
    max_lvl = (
        MAX_ME_LEVEL if norm_act == ACTIVITY_RESEARCH_ME else MAX_TE_LEVEL if norm_act == ACTIVITY_RESEARCH_TE else 0
    )
    if norm_act in (ACTIVITY_RESEARCH_ME, ACTIVITY_RESEARCH_TE):
        eff_tgt = min(max_lvl, max(1, eff_tgt))
        eff_cur = min(max(0, eff_cur), max(0, eff_tgt - 1))
        m_runs = eff_tgt
        m_parallels = 1
    else:
        m_runs = min(max(1, max_prod_limit or 10000), max(1, int(runs)))
        m_parallels = max(1, int(parallels))

    m = calculate_research_metrics(
        {
            "product_type_id": resolved_bp_id,
            "blueprint_type_id": resolved_bp_id,
            "activity": norm_act,
            "me_level": eff_cur if norm_act == ACTIVITY_RESEARCH_ME else 0,
            "te_level": eff_cur if norm_act == ACTIVITY_RESEARCH_TE else 0,
        },
        char_cfg,
        activity=norm_act,
        mat_hub=mat_hub,
        sell_hub=sell_hub,
        price_type_mat=price_type_mat,
        price_type_prod=price_type_prod,
        system_id=solar_system_id,
        effective_system_id=solar_system_id,
        structure_cost_mult=structure_cost_mult,
        structure_time_mod=structure_time_mod,
        fac_tax=fac_tax,
        runs=m_runs,
        parallels=m_parallels,
    )
    bd = m.get("breakdown") or {}
    return {
        "ok": True,
        "activity": norm_act,
        "selected_blueprint_type_id": resolved_bp_id,
        "selected_blueprint_name": bp_display_name,
        "solar_system_id": solar_system_id,
        "facility_name": facility_name,
        "mat_hangar_id": eff_hid,
        "max_production_limit": max_prod_limit or int(bd.get("max_production_limit") or 0),
        "max_level": max_lvl,
        "current_level": eff_cur,
        "target_level": eff_tgt,
        "copies": int(bd.get("copies") or m_parallels),
        "runs_per_copy": int(bd.get("runs_per_copy") or m_runs),
        "total_copy_runs": int(bd.get("copies") or m_parallels) * int(bd.get("runs_per_copy") or m_runs),
        "material_cost": float(bd.get("material_cost") or 0.0),
        "fee": float(bd.get("installation_fee") or 0.0),
        "total_cost": float(bd.get("total_cost") or 0.0),
        "unit_research_cost": float(bd.get("unit_research_cost") or 0.0),
        "per_copy_cost": float(bd.get("per_copy_cost") or 0.0),
        "time_per_job": int(bd.get("time_per_job") or 0),
        "total_time": int(bd.get("total_time") or 0),
        "sci": float(bd.get("sci") or 0.0),
        "structure_time_mod": round(structure_time_mod, 4),
        "structure_cost_mult": round(structure_cost_mult, 4),
        "time_skills": time_skills,
        "owned_bpos": owned_bpos,
        "owned_bpcs": owned_bpcs,
    }


@router.get("/blueprints/{bp_id}/research-cost")
def get_blueprint_research_cost(
    bp_id: int,
    solar_system_id: int | None = Query(default=None),
    char_name: str = Query(default=""),
    current_level: int = Query(default=0, ge=0, le=19),
    target_level: int = Query(default=10, ge=1, le=20),
) -> dict[str, Any]:
    """估算蓝图的发明/拷贝/ME/TE 系统费用与耗时（复用 `services/research_plans.py`）。"""
    from domain.research import (
        ACTIVITY_RESEARCH_ME,
        ACTIVITY_RESEARCH_TE,
        research_level_time_seconds,
    )
    from services.esi.char_config_resolver import resolve_char_config

    c = get_container()
    char_cfg = resolve_char_config(char_name=char_name.strip()) if char_name.strip() else {}
    cost = research_plans.research_cost_per_run(
        c.db,
        bp_id,
        solar_system_id=solar_system_id,
        char_config=char_cfg,
    )

    activities: dict[str, dict[str, Any]] = {}
    with c.db.connect("bp") as conn:
        for act, base_time, max_limit in conn.execute(
            "SELECT activity, time, max_production_limit FROM blueprint_activities WHERE blueprint_type_id = ?",
            (bp_id,),
        ).fetchall():
            act_s = str(act or "")
            base_sec = int(base_time or 0)
            entry: dict[str, Any] = {
                "base_time_sec": base_sec,
                "max_production_limit": int(max_limit or 0),
            }
            if act_s == ACTIVITY_RESEARCH_ME:
                tgt = min(10, max(1, target_level))
                cur = min(max(0, current_level), tgt - 1)
                entry["estimated_time_sec"] = round(
                    research_level_time_seconds(base_sec, target_level=tgt, current_level=cur), 1
                )
                entry["from_level"] = cur
                entry["to_level"] = tgt
            elif act_s == ACTIVITY_RESEARCH_TE:
                tgt = min(20, max(1, target_level))
                cur = min(max(0, current_level), tgt - 1)
                entry["estimated_time_sec"] = round(
                    research_level_time_seconds(base_sec, target_level=tgt, current_level=cur), 1
                )
                entry["from_level"] = cur
                entry["to_level"] = tgt
            else:
                entry["estimated_time_sec"] = float(base_sec)
            activities[act_s] = entry

    if cost is None and not activities:
        raise HTTPException(status_code=404, detail=f"未找到蓝图 #{bp_id} 的研究/拷贝数据")

    return {
        "blueprint_type_id": bp_id,
        "solar_system_id": solar_system_id,
        "kind": cost.get("kind") if cost else None,
        "cost_per_run": cost.get("cost_per_run") if cost else 0.0,
        "research": cost,
        "activities": activities,
    }


@router.get("/blueprints/suggest")
def suggest_blueprints(
    q: str = Query(default=""),
    limit: int = Query(default=15, ge=1, le=50),
) -> list[dict[str, Any]]:
    """联想可制造/反应蓝图对应的产品与蓝图名称，仅返回 `blueprint.db` 中有产出的条目。"""
    keyword = (q or "").strip()
    if not keyword:
        return []
    like = f"%{keyword}%"
    c = get_container()
    with c.db.connect("bp", "ref") as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT
                p.product_type_id AS type_id,
                COALESCE(i.zh_name, i.en_name, '') AS zh_name,
                COALESCE(i.en_name, '') AS en_name,
                p.blueprint_type_id AS blueprint_type_id,
                COALESCE(bi.zh_name, bi.en_name, '') AS bp_zh_name,
                COALESCE(bi.en_name, '') AS bp_en_name
            FROM blueprint_products p
            LEFT JOIN ref.item i ON i.type_id = p.product_type_id
            LEFT JOIN ref.item bi ON bi.type_id = p.blueprint_type_id
            WHERE p.activity IN ('manufacturing', 'reaction')
              AND (
                i.zh_name LIKE ?
                OR i.en_name LIKE ?
                OR bi.zh_name LIKE ?
                OR bi.en_name LIKE ?
                OR CAST(p.product_type_id AS TEXT) = ?
                OR CAST(p.blueprint_type_id AS TEXT) = ?
              )
            ORDER BY
                CASE
                    WHEN i.zh_name = ? OR bi.zh_name = ? THEN 0
                    WHEN i.zh_name LIKE ? OR bi.zh_name LIKE ? THEN 1
                    ELSE 2
                END,
                LENGTH(COALESCE(i.zh_name, i.en_name, '')) ASC
            LIMIT ?
            """,
            (like, like, like, like, keyword, keyword, keyword, keyword, f"{keyword}%", f"{keyword}%", int(limit)),
        ).fetchall()
    return [
        {
            "type_id": int(r[0]),
            "zh_name": str(r[1] or ""),
            "en_name": str(r[2] or ""),
            "blueprint_type_id": int(r[3]),
            "bp_zh_name": str(r[4] or ""),
            "bp_en_name": str(r[5] or ""),
        }
        for r in rows
    ]


class PricingOverrideRequest(BaseModel):
    type_id: int
    order_type: str | None = None


class DecisionApplyRequest(BaseModel):
    make_type_ids: list[int] = Field(default_factory=list)
    is_manual: bool = True


class MinSavePctRequest(BaseModel):
    min_save_pct: float = Field(ge=0.0, le=50.0)


@router.get("/plans/{plan_id}/decision-tree")
def get_plan_decision_tree(
    plan_id: int,
    price_mode: str | None = Query(default="tiered"),
    min_save_pct: float | None = Query(default=None, ge=0.0, le=50.0),
) -> dict[str, Any]:
    """返回指定计划的自底向上 BOM 制造/外购决策树、三方案对比与分级缺料清单。"""
    plan = _load_plan_or_404(plan_id)
    return bom_decision_service.build_plan_decision_tree(
        plan,
        price_mode=price_mode,
        min_save_pct=min_save_pct,
    )


@router.patch("/pricing/min-save-pct")
def set_min_save_pct_route(body: MinSavePctRequest) -> dict[str, Any]:
    """持久化自制推荐的最小省钱率门槛（百分比 0~50）。"""
    saved = user_settings.set_min_make_save_pct(body.min_save_pct)
    get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "min_save_pct", "min_save_pct": saved})
    return {"ok": True, "min_save_pct": saved}


@router.patch("/pricing/target-child-hours")
def patch_target_child_hours_route(body: TargetChildHoursPatchRequest) -> dict[str, Any]:
    """持久化拆解子项自动拆分并行的目标单线工期（小时，0 表示不自动拆）。"""
    saved = user_settings.set_target_child_hours(body.target_child_hours)
    get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "target_child_hours", "target_child_hours": saved})
    return {"ok": True, "target_child_hours": saved}


@router.patch("/pricing/bp-strategy")
def patch_bp_strategy_route(body: BpStrategyPatchRequest) -> dict[str, Any]:
    """持久化蓝图复用策略与极小残图过滤开关。"""
    strategy = user_settings.get_bp_reuse_strategy()
    ignore_tiny = user_settings.get_ignore_tiny_scraps()
    if body.bp_reuse_strategy is not None:
        strategy = user_settings.set_bp_reuse_strategy(body.bp_reuse_strategy)
    if body.ignore_tiny_scraps is not None:
        ignore_tiny = user_settings.set_ignore_tiny_scraps(body.ignore_tiny_scraps)
    get_event_bus().publish(
        EVENT_PLANS_CHANGED,
        {"action": "bp_strategy", "bp_reuse_strategy": strategy, "ignore_tiny_scraps": ignore_tiny},
    )
    return {"ok": True, "bp_reuse_strategy": strategy, "ignore_tiny_scraps": ignore_tiny}


@router.patch("/pricing/override")
def set_pricing_override(body: PricingOverrideRequest) -> dict[str, Any]:
    """设置或清除单品采购定价方向覆写（buy/sell，传空/auto 恢复分级默认）。"""
    if int(body.type_id) <= 0:
        raise HTTPException(status_code=400, detail="无效的 type_id")
    overrides = user_settings.set_material_price_override(int(body.type_id), body.order_type)
    get_event_bus().publish(
        EVENT_PLANS_CHANGED,
        {"action": "pricing_override", "type_id": int(body.type_id), "order_type": body.order_type},
    )
    return {"ok": True, "overrides": {str(k): v for k, v in overrides.items()}}


def _auto_parallel_children_for_group(db: Any, gnum: int, target_hours: float) -> int:
    """按目标单线工期、max_production_limit 与复用策略自动规划子项并行及方案 A 异构绑图。"""
    if gnum <= 0:
        return 0
    adjusted = 0
    try:
        all_plans = [
            p
            for p in plan_service.load_plans("全部")
            if int(p.get("group_number") or 0) == int(gnum)
            and int(p.get("sub_level") or p.get("child_level") or 0) > 0
            and str(p.get("status") or "").lower() == PLAN_STATUS_PENDING
        ]
        for child in all_plans:
            cid = int(child.get("id") or 0)
            runs_i = max(1, int(child.get("runs") or 1))
            par_i = max(1, int(child.get("parallels") or 1))
            sec_f = float(child.get("calculated_time") or 0.0)
            total_runs = max(1, runs_i * par_i)
            unit_sec = (sec_f / runs_i) if sec_f > 0 else 60.0
            alloc = bp_flow_planner.plan_blueprint_flow_allocation(
                db,
                child,
                total_runs=total_runs,
                unit_sec=unit_sec,
                target_hours=float(target_hours),
                exclude_plan_id=cid,
            )
            new_p = int(alloc["parallels"])
            new_runs = int(alloc["runs"])
            time_runs = int(alloc.get("bottleneck_runs") or new_runs)
            new_sec = max(1, int(round(unit_sec * time_runs))) if sec_f > 0 else int(sec_f)
            if new_p != par_i or new_runs != runs_i:
                with db.connect("user") as conn:
                    conn.execute(
                        "UPDATE production_plans SET parallels = ?, runs = ?, calculated_time = ? WHERE id = ?",
                        (new_p, new_runs, new_sec, cid),
                    )
                adjusted += 1
            if alloc.get("runs_by_bp"):
                bp_ids = [int(a["id"]) for a in alloc["allocations"]]
                plan_execution.bind_blueprints(cid, bp_ids, runs_by_bp=alloc["runs_by_bp"])
    except Exception:
        log.debug("按流程复用策略自动拆分并行子项失败 group=%s", gnum, exc_info=True)
    return adjusted


@router.post("/plans/{plan_id}/decision-apply")
def apply_plan_decision(plan_id: int, body: DecisionApplyRequest) -> dict[str, Any]:
    """按选中的自制组件集合一键应用母项 BOM 拆解并移除未选中的外购子项。"""
    plan = _load_plan_or_404(plan_id)
    if int(plan.get("sub_level") or plan.get("child_level") or 0) != 0:
        raise HTTPException(status_code=400, detail="仅母项（sub_level=0）可执行拆解决策")
    dt = bom_decision_service.build_plan_decision_tree(plan, price_mode=None)
    all_makeable = {int(t) for t in dt.get("all_makeable_ids") or [] if t}
    keep_make = {int(t) for t in body.make_type_ids if int(t) > 0}
    removed_type_ids = sorted(all_makeable - keep_make)
    user_settings.set_plan_manual_decision(plan_id, body.is_manual)
    res = apply_decompose_plan(plan_id, DecomposeApplyRequest(removed_type_ids=removed_type_ids))
    gnum = int(res.get("group_number") or 0)
    if gnum > 0:
        _auto_parallel_children_for_group(get_container().db, gnum, user_settings.get_target_child_hours())
    return {**res, "is_manual_decision": body.is_manual}


@router.post("/plans/apply-optimal-all")
def apply_optimal_all_plans() -> dict[str, Any]:
    """一键将全表未手调的待产母项按当前分级口径与省钱门槛应用最优拆解方案。"""
    c = get_container()
    manual_ids = user_settings.get_manual_decision_plan_ids()
    all_plans = plan_service.load_plans("全部")
    mothers = [
        p
        for p in all_plans
        if int(p.get("sub_level") or p.get("child_level") or 0) == 0
        and str(p.get("status") or "").lower() == PLAN_STATUS_PENDING
        and plan_job_kinds.normalize(p.get("activity")) in ("manufacturing", "reaction")
    ]
    applied = 0
    unchanged = 0
    skipped_manual = 0
    skipped_names: list[str] = []
    touched_groups: set[int] = set()
    for plan in mothers:
        pid = int(plan.get("id") or 0)
        if pid in manual_ids:
            skipped_manual += 1
            skipped_names.append(str(plan.get("product_name") or pid))
            continue
        dt = bom_decision_service.build_plan_decision_tree(plan, price_mode=None)
        rec = {int(t) for t in dt.get("recommended_make_ids") or [] if t}
        cur = {int(t) for t in dt.get("existing_make_ids") or [] if t}
        if rec == cur:
            unchanged += 1
            continue
        all_makeable = {int(t) for t in dt.get("all_makeable_ids") or [] if t}
        removed_type_ids = sorted(all_makeable - rec)
        res = apply_decompose_plan(pid, DecomposeApplyRequest(removed_type_ids=removed_type_ids))
        gnum = int(res.get("group_number") or 0)
        if gnum > 0:
            touched_groups.add(gnum)
        applied += 1

    target_hours = user_settings.get_target_child_hours()
    split_children = 0
    for gnum in sorted(touched_groups):
        split_children += _auto_parallel_children_for_group(c.db, gnum, target_hours)
    if applied > 0:
        try:
            _recalculate_active_plans(c.db)
        except Exception:
            log.debug("全表最优后重算计划利润率失败", exc_info=True)
        get_event_bus().publish(
            EVENT_PLANS_CHANGED,
            {"action": "apply_optimal_all", "applied": applied, "skipped_manual": skipped_manual},
        )
    return {
        "ok": True,
        "applied": applied,
        "unchanged": unchanged,
        "skipped_manual": skipped_manual,
        "skipped_names": skipped_names,
        "split_children": split_children,
    }


@router.post("/plans/auto-bind-all")
def auto_bind_all_plans() -> dict[str, Any]:
    """为所有活跃待产计划一键自动绑定库存中可用的最佳蓝图。"""
    plans = [
        p
        for p in plan_service.load_plans("全部")
        if str(p.get("status") or "").lower() == PLAN_STATUS_PENDING and p.get("id")
    ]
    bound_plans = 0
    for p in plans:
        pid = int(p["id"])
        try:
            if plan_execution.ensure_plan_auto_bind(pid):
                bound_plans += 1
        except Exception:
            log.debug("批量自动绑图失败 plan_id=%s", pid, exc_info=True)
    if bound_plans > 0:
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "auto_bind_all", "bound_plans": bound_plans})
    return {"ok": True, "bound_plans": bound_plans, "total_checked": len(plans)}
