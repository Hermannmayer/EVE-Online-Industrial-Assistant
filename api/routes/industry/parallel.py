"""批量拆解与大规模产线并行调度路由。"""

from __future__ import annotations

import heapq
import math
from typing import Any

from fastapi import APIRouter, HTTPException

from core.constants import (
    PLAN_RUNNING_STATUSES,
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
    plan_job_kinds,
    plan_rebuild,
    plan_service,
)
from services.infra import name_resolver, user_settings
from services.infra.event_bus import EVENT_PLANS_CHANGED, get_event_bus

from .._i18n_text import text as t
from .blueprints import _count_free_blueprints, _estimate_decompose_line_summary
from .schemas import (
    DecomposeApplyRequest,
    DecomposeBatchApplyRequest,
    DecomposeBatchPreviewRequest,
    DecomposePreviewRequest,
    MassParallelRequest,
    _collect_group_plans_for_ids,
    _load_plan_or_404,
    _recalculate_active_plans,
)

router = APIRouter()


def _item_display_name(tid: int) -> str:
    """按当前显示语言解析单个物品名（缺名回退 str(type_id)）。"""
    with get_container().db.connect("ref") as conn:
        return name_resolver.resolve_item_display_names_batch(conn, [tid]).get(int(tid), str(tid))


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
            check_text = (
                t(f"在产只读（还差 {gap:,}）", f"Read-only while running (short {gap:,})")
                if short
                else t("在产只读", "Read-only while running")
            )
            check_token = "ACCENT_RED" if short else "ACCENT_YELLOW"
        elif short:
            check_text = t(f"不足（还差 {gap:,}）", f"Insufficient ({gap:,} short)")
            check_token = "ACCENT_RED"
        elif bp_short:
            check_text = t(
                f"缺 {parallels - bp_avail} 张蓝图",
                f"Missing {parallels - bp_avail} blueprints",
            )
            check_token = "ACCENT_YELLOW"
        else:
            check_text = "✓"
            check_token = "ACCENT_GREEN"
        rows.append(
            {
                "plan_id": cid,
                "product_type_id": tid,
                "name": str(target.get("product_name") or _item_display_name(tid)),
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
