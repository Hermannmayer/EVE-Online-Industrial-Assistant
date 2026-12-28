"""大规模产线并行分配算法（Makespan / 目标工期）与预览明细构建。"""

from __future__ import annotations

import heapq
import math
from typing import Any

from core.constants import PLAN_RUNNING_STATUSES, PLAN_STATUS_PENDING
from core.container import get_container
from services.industry import bp_flow_planner, industry_dialog_queries, plan_job_kinds, plan_rebuild, plan_service
from services.infra import name_resolver

from .._i18n_text import text as t
from .blueprints import _count_free_blueprints
from .schemas import MassParallelRequest, _collect_group_plans_for_ids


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
        cap = total_runs if (not respect_blueprints or bp_cap <= 0) else max(1, min(total_runs, bp_cap))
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


def _build_mass_parallel_rows(req: MassParallelRequest) -> dict[str, Any]:
    """构建大规模并行调度预览表格行与槽位/蓝图缺口汇总。"""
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
        _compute_parallel_makespan(subitems, eff_line_budget, respect_blueprints=req.respect_blueprints)
        if is_lines
        else _compute_parallel_by_duration(
            subitems, min(3650, max(1, req.param)), respect_blueprints=req.respect_blueprints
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
            check_text = t(f"缺 {parallels - bp_avail} 张蓝图", f"Missing {parallels - bp_avail} blueprints")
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
