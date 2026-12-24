"""生产计划、启动占用、成本核算、汇总与待采购路由。"""

from __future__ import annotations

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
from services import (
    industry_dialog_queries,
    industry_plan_ops,
    industry_view_service,
    inventory_clipboard_service,
    inventory_manager,
    item_valuation_service,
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
    user_settings,
)
from services.event_bus import (
    EVENT_INVENTORY_CHANGED,
    EVENT_PLANS_CHANGED,
    EVENT_PRICES_UPDATED,
    get_event_bus,
)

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
    mat_price_type: Literal["sell", "buy"] | None = None
    mat_mult: float | None = Field(default=None, gt=0, le=100)
    prod_hub: str | None = None
    prod_price_type: Literal["sell", "buy"] | None = None
    prod_mult: float | None = Field(default=None, gt=0, le=100)
    recalculate: bool = True


class RefreshPricesRequest(BaseModel):
    fetch_remote: bool = False
    regions: list[str] | None = None


class BlueprintBindingRequest(BaseModel):
    blueprint_ids: list[int] = Field(default_factory=list)


class DecomposePreviewRequest(BaseModel):
    mat_hangar_id: int | None = None


class DecomposeApplyRequest(BaseModel):
    group_number: int | None = Field(default=None, ge=1)
    removed_type_ids: list[int] = Field(default_factory=list)


class ChildParallelOverrideItem(BaseModel):
    plan_id: int = Field(gt=0)
    parallels: int = Field(ge=1, le=1000)


class ChildParallelPreviewRequest(BaseModel):
    overrides: list[ChildParallelOverrideItem] = Field(default_factory=list)


class ChildParallelApplyRequest(BaseModel):
    updates: list[ChildParallelOverrideItem] = Field(default_factory=list)


class MassParallelRequest(BaseModel):
    plan_ids: list[int] = Field(default_factory=list)
    mode: Literal["lines", "duration", "days"] = "lines"
    param: int = Field(default=10, ge=1, le=3650)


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
    from services.char_capacity import (
        CAPACITY_LINE_MANUFACTURING as CAPACITY_LINE_MFG,
    )
    from services.char_capacity import (
        CAPACITY_LINE_REACTION,
        CAPACITY_LINE_RESEARCH,
        LINE_TYPES,
        PLANNED_STATUSES,
        capacity_line_for_category,
        char_line_usage,
        line_label,
    )
    from services.char_config_resolver import get_character_list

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
    from services.blueprint_reader import plan_output_qty
    from services.plan_metrics import (
        SubitemCost,
        adjust_mother_metrics,
        child_manufacturing_cost,
        mother_subitem_cost_map,
    )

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
    try:
        metrics = plan_service.calculate_plan_metrics(
            {
                "product_type_id": resolved_pid,
                "runs": body.runs,
                "parallels": body.parallels,
                "me": body.me_level,
                "te": body.te_level,
                "mat_hub": body.mat_hub,
                "sell_hub": body.sell_hub,
                "facility": body.facility,
                "char_name": body.char_name,
                "solar_system_id": body.solar_system_id,
            },
            char_name=body.char_name,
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


@router.get("/plans/{plan_id}/cost-breakdown")
def get_plan_cost_breakdown(
    plan_id: int,
    price_type_mat: str | None = Query(default=None),
    price_type_prod: str | None = Query(default=None),
    mat_mult: float = Query(default=1.0),
    prod_mult: float = Query(default=1.0),
) -> dict[str, Any]:
    """返回指定计划的统一成本明细（含子项自制折算与标准化材料列）及利润/ISK·h 指标。"""
    from domain.formulas import material_total_for_runs
    from services.char_config_resolver import resolve_char_config

    plan = _load_plan_or_404(plan_id)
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
            price_type_mat=price_type_mat,
            price_type_prod=price_type_prod,
            mat_mult=mat_mult,
            prod_mult=prod_mult,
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
                    price_type_mat=price_type_mat,
                    price_type_prod=price_type_prod,
                    mat_mult=mat_mult,
                    prod_mult=prod_mult,
                    need_by_type=_material_needs_map(metrics, total_mult),
                )
        except Exception:
            log.warning("计算拆解子项成本失败 plan_id=%s", plan_id, exc_info=True)
            sub_cost_map = {}

        if sub_cost_map:
            dto = item_valuation_service.evaluate_plan_cost_breakdown(
                plan_input,
                char_config=char_config,
                price_type_mat=price_type_mat,
                price_type_prod=price_type_prod,
                mat_mult=mat_mult,
                prod_mult=prod_mult,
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
                mat_hub=str(plan.get("mat_hub") or "Jita"),
                price_type_mat=str(price_type_mat or "sell"),
                mat_mult=float(mat_mult or 1.0),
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

    return {
        "plan_id": plan_id,
        "product_name": plan.get("product_name") or "",
        **dto,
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
    from services.char_capacity import capacity_line_for_category, line_label, max_lines_for_category
    from services.char_config_resolver import get_character_list
    from services.plan_start_check import can_force_start, plan_start_block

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
    price_type: str = Query(default="sell"),
) -> dict[str, Any]:
    """聚合当前活跃计划待采购材料（需采购/已备足双表、汇总与剪贴板文本）。"""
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
    in_stock = [r for r in rows if float(r.get("to_buy") or 0) <= 0]
    clipboard_text, total_buy_qty = procurement_service.format_buy_clipboard_lines(
        need_buy,
        display_name_fn=_display_procurement_name,
    )
    summary = procurement_service.format_summary_text(rows, hub_text=hub, price_type=price_type)
    ready_plan_ids = [int(p["id"]) for p in active_plans if p.get("status") == "ready" and p.get("id")]
    return {
        "title": title,
        "summary": summary,
        "complete_all_text": complete_all_text,
        "items": rows,
        "need_buy": need_buy,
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
                    "name": info.get("name") or str(bp_id),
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


def _compute_parallel_by_lines(subitems: list[dict[str, Any]], total_lines: int) -> list[dict[str, int]]:
    """按可用产线数分配并行数（最大余数法，与 `MassParallelBridge` 同口径）。"""
    n = len(subitems)
    if n == 0 or total_lines <= 0:
        return [{"id": int(s["id"]), "parallels": 1} for s in subitems]
    weights = [max(1, math.ceil(float(s.get("demand", 1)) / max(float(s.get("per_run", 1)), 1.0))) for s in subitems]
    remaining = max(0, int(total_lines) - n)
    total_w = sum(weights)
    if total_w <= 0 or remaining <= 0:
        return [{"id": int(s["id"]), "parallels": 1} for s in subitems]
    exact = [(w / total_w) * remaining for w in weights]
    alloc = [int(e) for e in exact]
    leftover = remaining - sum(alloc)
    order = sorted(range(n), key=lambda i: exact[i] - alloc[i], reverse=True)
    for k in range(leftover):
        alloc[order[k % n]] += 1
    return [{"id": int(s["id"]), "parallels": 1 + alloc[i]} for i, s in enumerate(subitems)]


def _compute_parallel_by_duration(subitems: list[dict[str, Any]], target_days: int) -> list[dict[str, int]]:
    """按目标完成天数反推并行数（与 `MassParallelBridge` 同口径）。"""
    target_secs = max(int(target_days), 1) * 86400
    result: list[dict[str, int]] = []
    for item in subitems:
        duration = int(item.get("duration_sec") or 0)
        parallels = 1 if duration <= 0 else max(1, math.ceil(duration / target_secs))
        result.append({"id": int(item["id"]), "parallels": parallels})
    return result


def _enrich_plan_list_rows(ordered: list[dict[str, Any]], db: Any) -> list[dict[str, Any]]:
    """为树形排序后的计划列表补齐 QML 20 列及前端扩展字段。"""
    from services.plan_category import category_symbol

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
        if not p.get("_synthetic") and int(p.get("child_level") or p.get("sub_level") or 0) > 0
    }
    has_shared = any(
        int(p.get("group_id") or p.get("group_number") or 0) == -1 and not p.get("_synthetic") for p in ordered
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
        gid = int(row.get("group_id") or row.get("group_number") or 0)
        lvl = int(row.get("child_level") or row.get("sub_level") or 0)
        is_syn = bool(row.get("_synthetic"))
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

        market_margin = row.get("market_margin")
        if market_margin is None:
            market_margin = row.get("margin", 0.0) or 0.0
        personal_margin = row.get("personal_margin")
        if personal_margin is None:
            personal_margin = market_margin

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
        row["mat_hangar_id"] = row.get("mat_hangar_id")
        row["deposit_hangar_id"] = row.get("deposit_hangar_id")
        row["decryptor_type_id"] = row.get("decryptor_type_id")
        row["success_rate"] = row.get("success_rate")
        enriched.append(row)
    return enriched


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
    from services.char_config_resolver import resolve_char_config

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
        plan_char = str(p.get("char_name") or "").strip()
        if plan_char not in char_cache:
            char_cache[plan_char] = resolve_char_config(char_name=plan_char) or {} if plan_char else {}
        char_config = char_cache[plan_char]
        try:
            plan_input = {
                **p,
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
    from services.bom_expander import reverse_lookup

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
    """返回当前工业价格源设置与可选项。"""
    return {
        **user_settings.get_price_settings(),
        "hubs": list(TRADE_HUBS),
        "price_types": list(_PRICE_TYPES),
    }


@router.patch("/price-settings")
def patch_price_settings_route(body: PriceSettingsPatchRequest) -> dict[str, Any]:
    """更新工业价格源设置并持久化到 settings.json，可选同步重算活跃计划。"""
    patch = body.model_dump(exclude_unset=True)
    should_recalc = bool(patch.pop("recalculate", True))
    current = dict(user_settings.get_price_settings())

    for hub_key in ("mat_hub", "prod_hub"):
        if hub_key in patch and patch[hub_key] is not None:
            if patch[hub_key] not in TRADE_HUBS:
                raise HTTPException(status_code=400, detail=f"不支持的贸易中心: {patch[hub_key]}")

    changed = False
    for k, v in patch.items():
        if v is not None and current.get(k) != v:
            current[k] = v
            changed = True

    if changed:
        user_settings.save_settings({"price_settings": current})

    recalculated = 0
    failed: list[str] = []
    if changed and should_recalc:
        recalculated, failed = _recalculate_active_plans(get_container().db)

    if changed:
        get_event_bus().publish(EVENT_PLANS_CHANGED, {"action": "price_settings", "recalculated": recalculated})

    return {
        "ok": True,
        "changed": changed,
        "recalculated": recalculated,
        "failed": failed,
        "settings": current,
        **current,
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
    occupied_others = plan_execution.get_occupied_blueprint_ids(c.db, exclude_plan_id=plan_id) if raw_options else set()
    if bp_tid is not None and is_blueprint and not raw_options:
        empty_hint = f"库存里没有「{bp_name}」{empty_kind_label}。可在蓝图管理里从游戏粘贴导入。"

    options: list[dict[str, Any]] = []
    for opt in raw_options:
        oid = int(opt["id"])
        is_bpo = bool(opt.get("is_bpo"))
        avail_raw = opt.get("available_runs")
        avail_int = _BIG_INFINITY if is_bpo else int(avail_raw or 0)
        runs_short = (not is_bpo) and (avail_int < db_runs)
        is_bound = oid in bound_set
        occupied_other = bool((opt.get("occupied") or oid in occupied_others) and not is_bound)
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
                "hangar_id": opt.get("hangar_id"),
                "hangar_name": str(opt.get("hangar_name") or ""),
                "bound": is_bound,
                "occupied": occupied_other,
                "disabled": occupied_other,
                "runs_short": runs_short,
                "status": status_text,
                "status_token": status_token,
            }
        )

    return {
        "plan_id": plan_id,
        "blueprint_type_id": bp_tid,
        "name": bp_name,
        "is_blueprint": is_blueprint,
        "kind_label": kind_label,
        "need": need,
        "runs": db_runs,
        "bound_ids": bound_ids,
        "capacity": int(state.get("capacity") or 0),
        "empty_hint": empty_hint,
        "options": options,
    }


@router.put("/plans/{plan_id}/blueprints")
def save_plan_blueprint_bindings(plan_id: int, body: BlueprintBindingRequest) -> dict[str, Any]:
    """全量替换计划绑定蓝图并发布事件；发生占用冲突返回 409。"""
    _load_plan_or_404(plan_id)
    cleaned_ids = [int(bid) for bid in body.blueprint_ids if int(bid) > 0]
    ok = plan_execution.bind_blueprints(plan_id, cleaned_ids)
    if not ok:
        raise HTTPException(
            status_code=409,
            detail="所选蓝图刚被其他活跃计划占用，请刷新后重新选择",
        )
    state = plan_execution.get_plan_binding_state(plan_id)
    get_event_bus().publish(
        EVENT_PLANS_CHANGED,
        {"action": "bind_blueprints", "plan_id": plan_id, "bound_ids": state.get("bound") or []},
    )
    return {
        "ok": True,
        "plan_id": plan_id,
        "bound_ids": list(state.get("bound") or []),
        "need": int(state.get("need") or 1),
        "capacity": int(state.get("capacity") or 0),
        "plan": _load_plan_or_404(plan_id),
    }


def _estimate_decompose_line_profit(mother: dict[str, Any], line: dict[str, Any], ps: dict[str, Any]) -> float | None:
    from services.char_config_resolver import resolve_char_config
    from services.scoring_service import ScoringService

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
        return float(profit) if isinstance(profit, int | float) else None
    except Exception:
        log.debug("拆解子项利润估算失败 product_type_id=%s", line.get("product_type_id"), exc_info=True)
        return None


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
    items: list[dict[str, Any]] = []
    for line in lines:
        tid = int(line["product_type_id"])
        items.append(
            {
                **line,
                "group_number": gnum,
                "name": industry_dialog_queries.get_item_name(c.db, tid),
                "profit": _estimate_decompose_line_profit(plan, line, ps),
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
    from services.bridge_queries import get_child_and_active_mother_plans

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


@router.post("/plans/{plan_id}/child-parallel/preview")
def preview_child_parallel(plan_id: int, body: ChildParallelPreviewRequest | None = None) -> dict[str, Any]:
    """按子项净缺口与目标并行上限预览子项并行配置（在产行锁定只读）。"""
    _load_plan_or_404(plan_id)
    all_plans = plan_service.load_plans("全部")
    parents, children = _collect_group_plans_for_ids(all_plans, [plan_id])
    if not children:
        return {"plan_id": plan_id, "rows": [], "can_accept": True, "count": 0}
    req = body or ChildParallelPreviewRequest()
    overrides = {int(o.plan_id): int(o.parallels) for o in req.overrides}
    rows, can_accept = _build_child_parallel_rows(parents, children, overrides)
    return {"plan_id": plan_id, "rows": rows, "can_accept": can_accept, "count": len(rows)}


@router.post("/plans/{plan_id}/child-parallel/apply")
def apply_child_parallel(plan_id: int, body: ChildParallelApplyRequest) -> dict[str, Any]:
    """应用子项并行配置：在产行锁定跳过，其余行同时写回 parallels 与 runs。"""
    _load_plan_or_404(plan_id)
    all_plans = plan_service.load_plans("全部")
    parents, children = _collect_group_plans_for_ids(all_plans, [plan_id])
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
    parents, children = _collect_group_plans_for_ids(all_plans, req.plan_ids)
    if not children:
        return {"mode": req.mode, "param": req.param, "any_short": False, "rows": [], "locked_ids": []}

    demand_map, per_run_map, duration_map, available_map = industry_dialog_queries.get_mass_parallel_data(
        c.db, parents + children, children
    )
    is_lines = req.mode == "lines"
    subitems: list[dict[str, Any]] = []
    locked_ids: list[int] = []
    for child in children:
        cid = int(child["id"])
        if str(child.get("status") or "").lower() in PLAN_RUNNING_STATUSES:
            locked_ids.append(cid)
            continue
        tid = int(child["product_type_id"])
        demand = int(demand_map.get(tid, 0))
        per_run = max(int(per_run_map.get(tid, 1)), 1)
        available = int(available_map.get(tid, 0))
        _par, _runs, net_lines = plan_rebuild.plan_net_runs(
            demand, per_run, available, int(child.get("parallels") or 1)
        )
        subitems.append(
            {
                "id": cid,
                "demand": net_lines * per_run,
                "per_run": per_run,
                "duration_sec": int(duration_map.get(tid, 0)),
            }
        )

    alloc = (
        _compute_parallel_by_lines(subitems, min(1000, max(1, req.param)))
        if is_lines
        else _compute_parallel_by_duration(subitems, min(3650, max(1, req.param)))
    )
    par_by_id = {int(r["id"]): int(r["parallels"]) for r in alloc}

    rows: list[dict[str, Any]] = []
    any_short = False
    locked_set = set(locked_ids)
    for child in children:
        cid = int(child["id"])
        tid = int(child["product_type_id"])
        per_run = max(int(per_run_map.get(tid, 1)), 1)
        demand = int(demand_map.get(tid, 0))
        available = int(available_map.get(tid, 0))
        cur_p = int(child.get("parallels") or 1)
        cur_r = int(child.get("runs") or 1)
        locked = cid in locked_set
        if locked:
            parallels, runs = cur_p, cur_r
        else:
            allocated = par_by_id.get(cid, 1)
            parallels, runs, _net_lines = plan_rebuild.plan_net_runs(demand, per_run, available, allocated)
        output = parallels * runs * per_run
        short = bool(demand and output + available < demand)
        gap = demand - available - output
        any_short = any_short or short
        if locked:
            check_text = f"在产，并行/流程数均只读（还差 {gap:,}）" if short else "在产，并行/流程数均只读"
            check_token = "ACCENT_RED" if short else "ACCENT_YELLOW"
        else:
            check_text = "✓" if not short else f"不足（还差 {gap:,}）"
            check_token = "ACCENT_RED" if short else "ACCENT_GREEN"
        rows.append(
            {
                "plan_id": cid,
                "product_type_id": tid,
                "name": industry_dialog_queries.get_item_name(c.db, tid),
                "demand": demand,
                "available": available,
                "net_demand": max(0, demand - available),
                "current_parallels": cur_p,
                "current_runs": cur_r,
                "current_output": cur_p * cur_r * per_run,
                "parallels": parallels,
                "runs": runs,
                "output": output,
                "locked": locked,
                "short": short,
                "check": check_text,
                "check_token": check_token,
            }
        )

    return {
        "mode": req.mode,
        "param": req.param,
        "any_short": any_short,
        "locked_ids": locked_ids,
        "rows": rows,
        "count": len(rows),
    }


@router.post("/plans/mass-parallel/preview")
def preview_mass_parallel(body: MassParallelRequest) -> dict[str, Any]:
    """批量并行预览：支持 `lines` 与 `days`/`duration` 双模式，锁定 `running` 行。"""
    return _build_mass_parallel_rows(body)


@router.post("/plans/mass-parallel/apply")
def apply_mass_parallel(body: MassParallelRequest) -> dict[str, Any]:
    """批量并行应用：锁定 `running` 行不改动，且同时更新 `parallels` 与 `runs` 保持净产出不放大。"""
    result = _build_mass_parallel_rows(body)
    updates: list[tuple[int, dict[str, Any]]] = []
    for row in result["rows"]:
        if row["locked"]:
            continue
        updates.append((int(row["plan_id"]), {"parallels": int(row["parallels"]), "runs": int(row["runs"])}))
    if updates:
        get_container().plan_repo.update_batch(updates)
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
    from services.inventory_import import compute_import_diff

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
    from services.char_config_resolver import resolve_char_config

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
