"""生产计划列表、增删改、状态流转、分类汇总与重算路由。"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any, cast

from fastapi import APIRouter, HTTPException, Query

from core.cache import TtlLRUCache
from core.constants import (
    PLAN_RUNNING_STATUSES,
    PLAN_STATUS_PENDING,
    PLAN_TERMINAL_STATUSES,
    TRADE_HUB_IDS,
)
from core.container import get_container
from core.logger import log
from services.industry import (
    bp_flow_planner,
    industry_dialog_queries,
    industry_plan_ops,
    industry_view_service,
    launcher_service,
    plan_aggregator,
    plan_completion_service,
    plan_execution,
    plan_job_kinds,
    plan_service,
    research_plans,
)
from services.infra import name_resolver, user_settings
from services.infra.event_bus import EVENT_INVENTORY_CHANGED, EVENT_PLANS_CHANGED, get_event_bus
from services.storage import inventory_manager

from .._i18n_text import text as t
from .schemas import (
    _LOCKED_EDIT_FIELDS,
    _RESEARCH_ACTIVITY_MAP,
    _STATUS_FILTERS,
    _ZERO_COST_STATUSES,
    AutoAssignCharsRequest,
    PlanCreateRequest,
    PlanPatchRequest,
    PlanStatusRequest,
    _activity_label,
    _load_plan_or_404,
    _recalculate_plan_metrics_safe,
)

router = APIRouter()


@router.get("/plans")
def list_plans(status: str = Query(default="全部"), category: str = Query(default="")) -> dict[str, Any]:
    """读取生产计划（到期自动转 ready、事件驱动缓存、父子树形排序与状态栏统计）。"""
    from services.industry.plan_view_cache import get_or_compute_plans

    c = get_container()
    expired = 0
    try:
        expired = int(plan_execution.expire_overdue_plans(c.db) or 0)
    except Exception:
        log.debug("同步到期运行中计划失败", exc_info=True)

    def _compute() -> dict[str, Any]:
        rows = plan_service.load_plans("全部")
        industry_view_service.annotate_material_status(rows)
        enriched = _enrich_plan_list_rows(plan_service.group_and_sort_plans(rows), c.db)
        if status == "全部" and not category:
            visible = enriched
        else:
            matched = industry_view_service.filter_visible_plans(enriched, status, category, _STATUS_FILTERS)
            has_shared = any(
                int(r.get("group_id") or r.get("group_number") or 0) == -1 and not r.get("_synthetic") for r in matched
            )
            visible = [r for r in matched if not r.get("_synthetic") or has_shared]
        return {"items": visible, "total": len(rows), "shown": len(visible), "stats": _compute_plan_stats(rows, c.db)}

    return get_or_compute_plans(status, category, _compute, expired_count=expired)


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
            raise HTTPException(
                status_code=500,
                detail=t("插入科研计划失败", "Failed to insert research plan"),
            )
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
        raise HTTPException(
            status_code=500,
            detail=t("插入生产计划失败", "Failed to insert production plan"),
        )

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
                detail=t(
                    f"生产中计划已锁定快照字段，不可修改: {', '.join(sorted(changed_locked))}",
                    "Running plans have locked snapshot fields that cannot be modified: "
                    f"{', '.join(sorted(changed_locked))}",
                ),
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
    if "mat_hangar_id" in updates:
        from services.storage.inventory_manager import get_hangar_system_id

        updates["solar_system_id"] = get_hangar_system_id(updates["mat_hangar_id"])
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
        "mat_hangar_id",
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
                detail=t(
                    f"部分启动线数必须介于 1 与 {max(parallels - 1, 1)} 之间（当前并行 {parallels}）",
                    f"Partial start line count must be between 1 and {max(parallels - 1, 1)} "
                    f"(current parallelism {parallels})",
                ),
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

    raise HTTPException(
        status_code=400,
        detail=t(f"不支持的状态动作: {action}", f"Unsupported status action: {action}"),
    )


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
        row["activity_label"] = _activity_label(act)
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
    with db.connect("ref") as ref_conn:
        name_resolver.localize_stored_item_names(ref_conn, enriched, id_key="product_type_id", name_key="product_name")
        name_resolver.localize_stored_item_names(
            ref_conn, enriched, id_key="downstream_product_type_id", name_key="downstream_product_name"
        )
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
            r["sub_reason"] = t("盘口缺货", "No sell orders")
            continue
        outsource_total = total_qty * unit_price
        savings = outsource_total - cost
        sell_short = bool(sell_vol > 0 and total_qty > sell_vol)
        r["sub_outsource_total"] = round(outsource_total, 2)
        r["sub_savings"] = round(savings, 2)
        r["sub_sell_short"] = sell_short
        if sell_short:
            r["sub_reason"] = t("盘口缺货", "No sell orders")
        elif savings >= 0:
            r["sub_reason"] = t("比外购省", "Cheaper than outsourcing")
        else:
            r["sub_reason"] = t("比外购贵", "Costlier than outsourcing")


def _attach_children_bp_short_summary(rows: list[dict[str, Any]], db: Any) -> None:
    """将每行实际蓝图流程缺口与子项（含共享子项）蓝图缺口聚合透出到首页母项行（统一复用 evaluate_binding_coverage）。"""
    from services.industry.plan_bp_binding_analysis import evaluate_binding_coverage

    bp_cov_map: dict[int, dict[str, Any]] = {}
    bound_by_plan: dict[int, list[int]] = {}
    runs_by_plan: dict[int, dict[int, int]] = {}
    with db.connect("user") as conn:
        try:
            for pid_r, bid_r, runs_used_r in conn.execute(
                "SELECT b.plan_id, b.blueprint_id, COALESCE(b.runs_used, 0) "
                "FROM plan_blueprint_bindings b "
                "ORDER BY b.blueprint_id"
            ).fetchall():
                pi, bi = int(pid_r), int(bid_r)
                bound_by_plan.setdefault(pi, []).append(bi)
                if runs_used_r and int(runs_used_r) > 0:
                    runs_by_plan.setdefault(pi, {})[bi] = int(runs_used_r)
        except Exception:
            log.debug("读取计划蓝图绑定汇总失败", exc_info=True)

        for r in rows:
            if r.get("_synthetic"):
                continue
            rid = int(r.get("id") or 0)
            par = max(1, int(r.get("parallels") or 1))
            runs = max(1, int(r.get("runs") or 1))
            activity = str(r.get("activity") or "")
            cov = evaluate_binding_coverage(
                conn,
                bound_by_plan.get(rid, []),
                par,
                runs,
                activity=activity,
                runs_map=runs_by_plan.get(rid),
            )
            bp_cov_map[rid] = cov
            r["bp_total_runs_needed"] = cov["total_runs_needed"]
            r["bp_bound_runs"] = cov["total_bound_runs"]
            r["bp_missing_runs"] = cov["missing_runs"]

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
        cov_c = bp_cov_map.get(cid) or {}
        par, bound_c = int(cov_c.get("need") or max(1, int(ch.get("parallels") or 1))), int(cov_c.get("capacity") or 0)
        miss_r, is_short = int(ch.get("bp_missing_runs") or 0), not bool(cov_c.get("ready", False))
        if not is_short:
            continue
        bp_tid = ch.get("blueprint_type_id")
        max_lim = bp_flow_planner.get_blueprint_max_limit(
            db, int(bp_tid) if bp_tid else None, str(ch.get("activity") or "manufacturing")
        )
        copies_est = math.ceil(miss_r / max_lim) if (max_lim > 0 and miss_r > 0) else max(1, par - bound_c)
        detail = {
            "child_id": cid,
            "text": t(
                f"{ch.get('product_name') or cid}: 缺 {miss_r} 流程(约{copies_est}张)",
                f"{ch.get('product_name') or cid}: short {miss_r} runs (about {copies_est} BPCs)",
            ),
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


_plan_stats_cache = TtlLRUCache(max_size=16, ttl_seconds=120)


def invalidate_plan_stats_cache() -> None:
    """清理生产计划状态栏统计缓存。"""
    _plan_stats_cache.invalidate()


def _on_plan_stats_invalidation(_payload: dict[str, Any]) -> None:
    invalidate_plan_stats_cache()


for _stats_evt in (EVENT_PLANS_CHANGED, EVENT_INVENTORY_CHANGED, "prices_updated"):
    get_event_bus().subscribe(_stats_evt, _on_plan_stats_invalidation)


def _compute_plan_stats(rows: list[dict[str, Any]], db: Any) -> dict[str, Any]:
    """计算状态栏统计及备料中待采购金额/体积（带版本化短期缓存，变更事件自动失效）。"""
    cache_key = "stats:" + ",".join(
        f"{p.get('id')}:{p.get('status')}:{p.get('materials_ready', 0)}:{p.get('parallels', 0)}" for p in rows
    )
    cached = _plan_stats_cache.get(cache_key)
    if cached is not None:
        return cast(dict[str, Any], cached)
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

    result = {
        "total": len(rows),
        "running": running,
        "pending": pending,
        "ready": ready,
        "prepared_lines": prepared_lines,
        "prep_buy_isk": round(prep_buy_isk, 2),
        "prep_buy_vol": round(prep_buy_vol, 2),
    }
    _plan_stats_cache.set(cache_key, result)
    return result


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
