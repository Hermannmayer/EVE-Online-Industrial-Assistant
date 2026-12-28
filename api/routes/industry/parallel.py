"""批量拆解与大规模产线并行调度路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from core.constants import (
    PLAN_STATUS_PENDING,
    TRADE_HUB_IDS,
)
from core.container import get_container
from core.logger import log
from services.industry import (
    bp_flow_planner,
    industry_dialog_queries,
    plan_decompose,
    plan_execution,
    plan_rebuild,
    plan_service,
)
from services.infra import user_settings
from services.infra.event_bus import EVENT_PLANS_CHANGED, get_event_bus

from .._i18n_text import text as t
from .blueprints import _estimate_decompose_line_summary
from .schemas import (
    DecomposeApplyRequest,
    DecomposeBatchApplyRequest,
    DecomposeBatchPreviewRequest,
    DecomposePreviewRequest,
    MassParallelRequest,
    _load_plan_or_404,
    _recalculate_active_plans,
)

router = APIRouter()


from .parallel_mass import (  # noqa: E402
    _build_mass_parallel_rows,
    _compute_parallel_by_duration,
    _compute_parallel_by_lines,
    _compute_parallel_makespan,
    _item_display_name,
)

__all__ = [
    "router",
    "_build_mass_parallel_rows",
    "_compute_parallel_by_duration",
    "_compute_parallel_by_lines",
    "_compute_parallel_makespan",
    "_item_display_name",
]


@router.post("/plans/{plan_id}/decompose/preview")
def preview_decompose_plan(plan_id: int, body: DecomposePreviewRequest | None = None) -> dict[str, Any]:
    """预览母项递归拆解结果（复用 `services/plan_decompose.py`）。"""
    plan = _load_plan_or_404(plan_id)
    if int(plan.get("sub_level") or plan.get("child_level") or 0) != 0:
        raise HTTPException(
            status_code=400,
            detail=t("仅母项（sub_level=0）可执行拆解", "Only parent plans (sub_level=0) can be decomposed"),
        )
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
        qty_needed = float(
            line.get("demand") or line.get("net_qty") or line.get("quantity") or line.get("required_qty") or 0.0
        )
        if qty_needed <= 0:
            qty_needed = float(int(line.get("runs") or 1) * int(line.get("parallels") or 1))
        save_amount: float | None = None
        if m_price is not None and s_cost is not None and m_price > 0 and s_cost > 0:
            save_amount = round((m_price - s_cost) * qty_needed, 2)
        items.append(
            {
                **line,
                "group_number": gnum,
                "name": _item_display_name(tid),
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
        raise HTTPException(
            status_code=400,
            detail=t("仅母项（sub_level=0）可执行拆解", "Only parent plans (sub_level=0) can be decomposed"),
        )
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
        raise HTTPException(
            status_code=400,
            detail=t("未选中有效的母项计划（sub_level=0）", "No valid parent plans (sub_level=0) selected"),
        )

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
                "name": _item_display_name(tid),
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
        raise HTTPException(
            status_code=400,
            detail=t("未选中有效的母项计划（sub_level=0）", "No valid parent plans (sub_level=0) selected"),
        )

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
