"""生产计划列表、增删改、状态流转、分类汇总与重算路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.constants import (
    PLAN_RUNNING_STATUSES,
)
from core.container import get_container
from core.logger import log
from services.industry import (
    bp_flow_planner,
    industry_dialog_queries,
    industry_plan_ops,
    industry_view_service,
    plan_aggregator,
    plan_completion_service,
    plan_execution,
    plan_service,
    research_plans,
)
from services.infra import user_settings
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

    eff_char_name = (body.char_name or "").strip()
    if not eff_char_name:
        try:
            from services.esi.char_capacity import capacity_line_for_category
            from services.industry import esi_job_dedup

            line_type = capacity_line_for_category(research_activity or body.activity or "manufacturing")
            eff_char_name = esi_job_dedup.pick_least_loaded_character(
                plan_service.load_plans_for_wizard(),
                line_type,
            )
        except Exception:
            log.debug("自动分配空闲角色跳过，保持未指定", exc_info=True)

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
            char_name=eff_char_name,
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
                "char_name": eff_char_name,
                "solar_system_id": body.solar_system_id,
            },
            char_name=eff_char_name,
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
            "char": eff_char_name,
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
        deposit_hid = (
            body.deposit_hangar_id
            if body.deposit_hangar_id is not None
            else (plan.get("deposit_hangar_id") or inventory_manager.get_default_finished_hangar_id())
        )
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
            from services.storage import asset_snapshot_service

            try:
                asset_snapshot_service.record_snapshot()
            except Exception:
                log.debug("计划完工后记录资产快照失败 plan_id=%s", plan_id, exc_info=True)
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


from .plans_enrich import (  # noqa: E402
    _attach_children_bp_short_summary,
    _attach_children_sub_savings,
    _compute_plan_stats,
    _enrich_plan_list_rows,
    _on_plan_stats_invalidation,
    _plan_stats_cache,
    invalidate_plan_stats_cache,
)

__all__ = [
    "router",
    "inventory_manager",
    "plan_aggregator",
    "_attach_children_bp_short_summary",
    "_attach_children_sub_savings",
    "_compute_plan_stats",
    "_enrich_plan_list_rows",
    "_on_plan_stats_invalidation",
    "_plan_stats_cache",
    "invalidate_plan_stats_cache",
]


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
