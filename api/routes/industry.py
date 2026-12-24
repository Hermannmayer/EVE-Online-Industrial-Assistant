"""生产计划、启动占用、成本核算、汇总与待采购路由。"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from core.constants import (
    PLAN_AWAITING_STATUSES,
    PLAN_RUNNING_STATUSES,
    PLAN_STATUS_PENDING,
    PLAN_TERMINAL_STATUSES,
)
from core.container import get_container
from core.logger import log
from services import (
    industry_dialog_queries,
    industry_plan_ops,
    industry_view_service,
    item_valuation_service,
    launcher_service,
    plan_completion_service,
    plan_execution,
    plan_service,
    procurement_service,
    research_plans,
)
from services.event_bus import EVENT_INVENTORY_CHANGED, EVENT_PLANS_CHANGED, get_event_bus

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
    notes: str | None = None


class PlanStatusRequest(BaseModel):
    action: Literal["start", "revert", "complete", "finish", "partial_start"]
    lines: int | None = Field(default=None, ge=1, le=1000)
    mat_hangar_id: int | None = None
    deposit_hangar_id: int | None = None
    char_name: str | None = None
    facility: str | None = None
    allow_short: bool = False
    allow_bp_short: bool = False
    actual_output_runs: int | None = Field(default=None, ge=0)
    actual_bpc_count: int | None = Field(default=None, ge=0)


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
    """读取生产计划并附带缺料/等子项派生标注。"""
    rows = plan_service.load_plans("全部")
    industry_view_service.annotate_material_status(rows)
    visible = industry_view_service.filter_visible_plans(rows, status, category, _STATUS_FILTERS)
    return {"items": visible, "total": len(rows), "shown": len(visible)}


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
    """编辑计划的流程/并行/ME/TE/人物/备注/机库等字段并尝试重算派生指标。"""
    existing = _load_plan_or_404(plan_id)
    updates = body.model_dump(exclude_unset=True)
    if not updates:
        return {"ok": True, "plan": existing, "updated": False}

    c = get_container()
    c.plan_repo.update(plan_id, **updates)
    merged = {**existing, **updates}

    recalc_keys = {"runs", "parallels", "me_level", "te_level", "char_name", "facility", "mat_hub", "sell_hub"}
    if recalc_keys.intersection(updates.keys()):
        metrics = _recalculate_plan_metrics_safe(merged)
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
    """返回产线启动小助手所需的占用快照及计划列表（含剩余秒数与缺料种数）。"""
    all_plans = plan_service.load_plans("全部")
    industry_view_service.annotate_material_status(all_plans)
    occupancy = _compute_occupancy_payload(all_plans)

    cats = frozenset({category}) if category and category != "全部" else None
    char_filter = char_name.strip() or None
    _full, visible = launcher_service.filter_launcher_plans(
        all_plans,
        cats=cats,
        char_filter=char_filter,
        collapsed=set(),
    )

    hangar_ids = {int(p["mat_hangar_id"]) for p in visible if p.get("mat_hangar_id")}
    stocks = industry_view_service.fetch_material_stock(hangar_ids) if hangar_ids else {}

    enriched: list[dict[str, Any]] = []
    for p in visible:
        row = dict(p)
        rem = plan_execution.remaining_seconds(row)
        row["remaining_sec"] = rem
        row["remaining_text"] = launcher_service.fmt_remaining(row)
        hid = row.get("mat_hangar_id")
        if (row.get("status") or "pending") == PLAN_STATUS_PENDING and hid:
            row["shortfall_count"] = launcher_service.compute_shortfall_count(
                row,
                mat_hangar_id=int(hid),
                stock=stocks.get(int(hid)),
                all_plans=all_plans,
            )
        else:
            row["shortfall_count"] = 0
        enriched.append(row)

    return {
        "occupancy": occupancy,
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
