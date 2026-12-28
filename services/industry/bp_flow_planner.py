"""蓝图流程复用规划器（方案 A：单行子计划 + 逐张蓝图异构 runs_used）、max_production_limit 约束与角色槽位统筹。"""

from __future__ import annotations

import math
from typing import Any

from core.constants import PLAN_STATUS_PENDING
from core.logger import log
from services.esi import char_capacity
from services.industry import industry_dialog_queries, plan_execution, plan_job_kinds
from services.infra import user_settings


def get_blueprint_max_limit(
    db: Any,
    blueprint_type_id: int | None,
    activity: str = "manufacturing",
) -> int:
    """查询 blueprint_activities.max_production_limit；缺失或异常返回 0。"""
    if not blueprint_type_id:
        return 0
    act = plan_job_kinds.normalize(activity)
    try:
        with db.connect("bp") as conn:
            row = conn.execute(
                "SELECT max_production_limit FROM blueprint_activities "
                "WHERE blueprint_type_id = ? AND activity = ? LIMIT 1",
                (int(blueprint_type_id), act),
            ).fetchone()
            if not row:
                row = conn.execute(
                    "SELECT max_production_limit FROM blueprint_activities WHERE blueprint_type_id = ? LIMIT 1",
                    (int(blueprint_type_id),),
                ).fetchone()
            return max(0, int(row[0] or 0)) if row else 0
    except Exception:
        log.debug("读取蓝图 max_production_limit 失败 bp=%s", blueprint_type_id, exc_info=True)
        return 0


def is_tiny_scrap_bpc(
    avail_runs: int,
    *,
    total_needed_runs: int,
    unit_sec: float,
    has_larger_alt: bool,
) -> bool:
    """判断 BPC 是否为不值得白占一条角色槽位的极小残图。"""
    if not has_larger_alt:
        return False
    if avail_runs <= 0:
        return True
    dur_sec = float(avail_runs) * max(0.0, float(unit_sec))
    if avail_runs < 5 and dur_sec < 1800.0:
        return True
    if avail_runs < max(2, int(total_needed_runs * 0.05)) and dur_sec < 1800.0:
        return True
    return False


def _waterfill_bpc_runs(bpc_caps: list[tuple[int, int]], target_runs: int) -> dict[int, int]:
    """对 (bp_id, avail_runs) 做水位均衡分配，使单张最大用量最小化且总量不超过可用容量之和。"""
    if not bpc_caps:
        return {}
    remaining = max(0, int(target_runs))
    ordered = sorted(((int(bid), max(0, int(cap))) for bid, cap in bpc_caps), key=lambda x: (x[1], x[0]))
    result: dict[int, int] = {}
    for idx, (bid, cap) in enumerate(ordered):
        left_count = len(ordered) - idx
        if remaining <= 0:
            result[bid] = 0
            continue
        fair = remaining // left_count
        rem = remaining % left_count
        if cap <= fair:
            take = cap
        else:
            take = min(cap, fair + (1 if rem > 0 else 0))
        result[bid] = take
        remaining -= take
    return result


def plan_blueprint_flow_allocation(
    db: Any,
    plan: dict[str, Any],
    *,
    total_runs: int,
    unit_sec: float,
    target_hours: float = 24.0,
    strategy: str | None = None,
    ignore_tiny_scraps: bool | None = None,
    exclude_plan_id: int | None = None,
) -> dict[str, Any]:
    """按库存蓝图、max_production_limit 与复用策略规划单计划并行线数与每张蓝图分配流程。"""
    eff_total = max(1, int(total_runs))
    eff_strategy = strategy or user_settings.get_bp_reuse_strategy()
    eff_ignore_tiny = user_settings.get_ignore_tiny_scraps() if ignore_tiny_scraps is None else bool(ignore_tiny_scraps)
    act = plan_job_kinds.normalize(plan.get("activity"))
    data = industry_dialog_queries.get_blueprint_picker_data(db, plan)
    bp_tid = data.get("type_id")
    raw_options = list(data.get("options") or []) if bp_tid else []
    is_bp = bool(data.get("is_blueprint", True)) or bool(raw_options)
    max_limit = get_blueprint_max_limit(db, int(bp_tid) if bp_tid else None, act) if (bp_tid and is_bp) else 0
    if not is_bp:
        raw_options = []

    pid = exclude_plan_id if exclude_plan_id is not None else int(plan.get("id") or 0)
    occupied = plan_execution.get_occupied_blueprint_ids(db, exclude_plan_id=pid if pid > 0 else None)

    bpos: list[dict[str, Any]] = []
    bpcs: list[dict[str, Any]] = []
    for opt in raw_options:
        oid = int(opt["id"])
        is_bpo = bool(opt.get("is_bpo"))
        if is_bpo:
            bpos.append(
                {"id": oid, "me_level": int(opt.get("me_level") or 0), "te_level": int(opt.get("te_level") or 0)}
            )
        elif oid not in occupied:
            avail_r = int(opt.get("available_runs") or 0)
            if avail_r > 0:
                bpcs.append(
                    {
                        "id": oid,
                        "me_level": int(opt.get("me_level") or 0),
                        "te_level": int(opt.get("te_level") or 0),
                        "avail_runs": avail_r,
                    }
                )

    allocations: list[dict[str, Any]] = []
    runs_by_bp: dict[int, int] = {}
    skipped_tiny_count = 0

    if bpos:
        bpos.sort(key=lambda b: (-b["me_level"], -b["te_level"], b["id"]))
        if eff_strategy == "slot_saver" and target_hours <= 0:
            ideal_p = 1
        elif target_hours > 0 and unit_sec > 0:
            ideal_p = max(1, math.ceil((eff_total * float(unit_sec)) / (float(target_hours) * 3600.0)))
        else:
            ideal_p = 1
        if ideal_p <= len(bpos) or not bpcs:
            new_p = min(eff_total, max(1, ideal_p), len(bpos))
            chosen = bpos[:new_p]
            base = eff_total // new_p
            rem = eff_total % new_p
            for idx, b in enumerate(chosen):
                use_r = base + (1 if idx < rem else 0)
                if use_r <= 0:
                    continue
                allocations.append(
                    {"id": b["id"], "is_bpo": True, "runs_used": use_r, "avail_runs": None, "me_level": b["me_level"]}
                )
                runs_by_bp[b["id"]] = use_r
            line_runs = max(1, math.ceil(eff_total / new_p))
            bottleneck_runs = max(runs_by_bp.values()) if runs_by_bp else line_runs
            return {
                "parallels": new_p,
                "runs": line_runs,
                "bottleneck_runs": bottleneck_runs,
                "max_production_limit": max_limit,
                "has_bpo": True,
                "allocations": allocations,
                "runs_by_bp": runs_by_bp,
                "bound_runs": eff_total,
                "missing_runs": 0,
                "missing_full_copies": 0,
                "skipped_tiny_count": 0,
                "strategy": eff_strategy,
            }

        eff_limit = max_limit if max_limit > 0 else eff_total
        eligible_bpcs: list[dict[str, Any]] = []
        for b in bpcs:
            if (
                eff_strategy != "clear_scraps"
                and eff_ignore_tiny
                and is_tiny_scrap_bpc(
                    b["avail_runs"],
                    total_needed_runs=eff_total,
                    unit_sec=unit_sec,
                    has_larger_alt=True,
                )
            ):
                skipped_tiny_count += 1
                continue
            eligible_bpcs.append(b)
        eligible_bpcs.sort(key=lambda b: (-b["me_level"], -b["avail_runs"], -b["te_level"], b["id"]))
        new_p = min(eff_total, ideal_p, len(bpos) + len(eligible_bpcs))
        pick_bpcs = eligible_bpcs[: max(0, new_p - len(bpos))]
        share = max(1, math.ceil(eff_total / max(1, new_p)))
        remaining = eff_total
        for b in pick_bpcs:
            use_r = min(b["avail_runs"], share, remaining)
            if use_r <= 0:
                continue
            allocations.append(
                {
                    "id": b["id"],
                    "is_bpo": False,
                    "runs_used": use_r,
                    "avail_runs": b["avail_runs"],
                    "me_level": b["me_level"],
                }
            )
            runs_by_bp[b["id"]] = use_r
            remaining -= use_r
        bpo_count = len(bpos)
        base = remaining // bpo_count
        rem = remaining % bpo_count
        for idx, b in enumerate(bpos):
            use_r = base + (1 if idx < rem else 0)
            if use_r <= 0:
                continue
            allocations.append(
                {"id": b["id"], "is_bpo": True, "runs_used": use_r, "avail_runs": None, "me_level": b["me_level"]}
            )
            runs_by_bp[b["id"]] = use_r
        new_p_mix = max(1, len(allocations))
        line_runs = max(1, math.ceil(eff_total / new_p_mix))
        bottleneck_runs = max(runs_by_bp.values()) if runs_by_bp else line_runs
        return {
            "parallels": new_p_mix,
            "runs": line_runs,
            "bottleneck_runs": bottleneck_runs,
            "max_production_limit": max_limit,
            "has_bpo": True,
            "allocations": allocations,
            "runs_by_bp": runs_by_bp,
            "bound_runs": sum(runs_by_bp.values()),
            "missing_runs": max(0, eff_total - sum(runs_by_bp.values())),
            "missing_full_copies": 0,
            "skipped_tiny_count": skipped_tiny_count,
            "strategy": eff_strategy,
        }

    eff_limit = max_limit if max_limit > 0 else eff_total
    max_avail = max((b["avail_runs"] for b in bpcs), default=0)
    pool: list[dict[str, Any]] = []
    for b in bpcs:
        if (
            eff_strategy != "clear_scraps"
            and eff_ignore_tiny
            and is_tiny_scrap_bpc(
                b["avail_runs"],
                total_needed_runs=eff_total,
                unit_sec=unit_sec,
                has_larger_alt=(max_avail > b["avail_runs"]),
            )
        ):
            skipped_tiny_count += 1
            continue
        pool.append(b)

    if eff_strategy == "clear_scraps":
        pool.sort(key=lambda b: (-b["me_level"], b["avail_runs"], -b["te_level"], b["id"]))
    else:
        pool.sort(key=lambda b: (-b["me_level"], -b["avail_runs"], -b["te_level"], b["id"]))

    remaining = eff_total
    if eff_strategy == "speed" and pool:
        min_lines_limit = max(1, math.ceil(eff_total / max(max_avail, eff_limit)))
        if target_hours > 0 and unit_sec > 0:
            target_p = max(min_lines_limit, math.ceil((eff_total * float(unit_sec)) / (float(target_hours) * 3600.0)))
        else:
            target_p = min_lines_limit
        target_p = min(eff_total, target_p, len(pool))
        chosen_pool = pool[:target_p]
        caps = {b["id"]: b["avail_runs"] for b in chosen_pool}
        share = max(1, math.ceil(eff_total / max(1, target_p)))
        for b in chosen_pool:
            if remaining <= 0:
                break
            use_r = min(caps[b["id"]], share, remaining)
            if use_r <= 0:
                continue
            allocations.append(
                {
                    "id": b["id"],
                    "is_bpo": False,
                    "runs_used": use_r,
                    "avail_runs": b["avail_runs"],
                    "me_level": b["me_level"],
                }
            )
            runs_by_bp[b["id"]] = use_r
            remaining -= use_r
        used_ids = set(runs_by_bp)
        for b in pool:
            if remaining <= 0:
                break
            if b["id"] in used_ids:
                cur_u = runs_by_bp[b["id"]]
                extra = min(b["avail_runs"] - cur_u, remaining)
                if extra > 0:
                    runs_by_bp[b["id"]] = cur_u + extra
                    for a in allocations:
                        if a["id"] == b["id"]:
                            a["runs_used"] = cur_u + extra
                            break
                    remaining -= extra
            else:
                use_r = min(b["avail_runs"], remaining)
                if use_r <= 0:
                    continue
                allocations.append(
                    {
                        "id": b["id"],
                        "is_bpo": False,
                        "runs_used": use_r,
                        "avail_runs": b["avail_runs"],
                        "me_level": b["me_level"],
                    }
                )
                runs_by_bp[b["id"]] = use_r
                used_ids.add(b["id"])
                remaining -= use_r
    else:
        unused = list(pool)
        while remaining > 0 and unused:
            exact_fit = [b for b in unused if b["avail_runs"] >= remaining]
            if eff_strategy == "slot_saver" and exact_fit:
                pick = min(exact_fit, key=lambda b: (-b["me_level"], b["avail_runs"], b["id"]))
            else:
                pick = unused[0]
            unused.remove(pick)
            use_r = min(pick["avail_runs"], remaining)
            if use_r <= 0:
                continue
            allocations.append(
                {
                    "id": pick["id"],
                    "is_bpo": False,
                    "runs_used": use_r,
                    "avail_runs": pick["avail_runs"],
                    "me_level": pick["me_level"],
                }
            )
            runs_by_bp[pick["id"]] = use_r
            remaining -= use_r

    bound_runs = sum(a["runs_used"] for a in allocations)
    missing_runs = max(0, eff_total - bound_runs)
    missing_full_copies = math.ceil(missing_runs / eff_limit) if missing_runs > 0 else 0
    new_p = max(len(allocations) + missing_full_copies, 1)
    line_runs = max(1, math.ceil(eff_total / new_p))
    bottleneck_runs = max((a["runs_used"] for a in allocations), default=min(eff_limit, line_runs))
    return {
        "parallels": new_p,
        "runs": line_runs,
        "bottleneck_runs": bottleneck_runs,
        "max_production_limit": max_limit,
        "has_bpo": False,
        "allocations": allocations,
        "runs_by_bp": runs_by_bp,
        "bound_runs": bound_runs,
        "missing_runs": missing_runs,
        "missing_full_copies": missing_full_copies,
        "skipped_tiny_count": skipped_tiny_count,
        "strategy": eff_strategy,
    }


def compute_slot_summary(plans: list[dict[str, Any]]) -> dict[str, Any]:
    """复用 char_capacity 汇总制造/反应/科研三类产线的总槽位、在产与已规划占用。"""
    run_rows, _ = char_capacity.char_line_usage(plans, statuses=char_capacity.RUNNING_STATUSES)
    plan_rows, _ = char_capacity.char_line_usage(plans, statuses=char_capacity.PLANNED_STATUSES)
    run_map = dict(run_rows)
    plan_map = dict(plan_rows)
    all_names = list(dict.fromkeys([*run_map.keys(), *plan_map.keys()]))

    totals: dict[str, dict[str, int]] = {}
    for lt in char_capacity.LINE_TYPES:
        cap_sum = 0
        run_sum = 0
        plan_sum = 0
        for name in all_names:
            if not name:
                r_used = int((run_map.get(name) or {}).get(lt, (0, 0))[0])
                p_used = int((plan_map.get(name) or {}).get(lt, (0, 0))[0])
                run_sum += r_used
                plan_sum += p_used
                continue
            r_pair = (run_map.get(name) or {}).get(lt, (0, 0))
            p_pair = (plan_map.get(name) or {}).get(lt, (0, 0))
            cap_sum += max(int(r_pair[1] or 0), int(p_pair[1] or 0))
            run_sum += int(r_pair[0] or 0)
            plan_sum += int(p_pair[0] or 0)
        if cap_sum <= 0:
            cap_sum = 11 if lt == char_capacity.CAPACITY_LINE_MANUFACTURING else 10
        totals[lt] = {
            "total": cap_sum,
            "running": run_sum,
            "planned": plan_sum,
            "free_running": max(0, cap_sum - run_sum),
            "free_planned": max(0, cap_sum - plan_sum),
            "overloaded": max(0, plan_sum - cap_sum),
        }

    chars: list[dict[str, Any]] = []
    for name in all_names:
        if not name:
            continue
        p_entry = plan_map.get(name) or {}
        r_entry = run_map.get(name) or {}
        chars.append(
            {
                "name": name,
                "lines": {
                    lt: {
                        "total": int((p_entry.get(lt) or (0, 0))[1]),
                        "running": int((r_entry.get(lt) or (0, 0))[0]),
                        "planned": int((p_entry.get(lt) or (0, 0))[0]),
                    }
                    for lt in char_capacity.LINE_TYPES
                },
            }
        )
    return {"lines": totals, "chars": chars}


def allocate_runs_across_selected_blueprints(
    db: Any,
    plan: dict[str, Any],
    blueprint_ids: list[int],
    total_runs: int,
) -> tuple[int, int, dict[int, int]]:
    """按用户勾选的蓝图集合（可混 BPO/BPC）均摊分配总流程，返回 (new_parallels, max_line_runs, runs_by_bp)。"""
    cleaned = list(dict.fromkeys(int(bid) for bid in blueprint_ids if int(bid) > 0))
    eff_total = max(1, int(total_runs))
    if not cleaned:
        return 1, eff_total, {}
    act = plan_job_kinds.normalize(plan.get("activity"))
    bp_tid = plan.get("blueprint_type_id")
    if not bp_tid:
        bp_data = industry_dialog_queries.get_blueprint_picker_data(db, plan)
        bp_tid = bp_data.get("type_id")
    max_limit = get_blueprint_max_limit(db, int(bp_tid) if bp_tid else None, act) if bp_tid else 0
    eff_limit = max_limit if max_limit > 0 else eff_total

    ph = ",".join("?" for _ in cleaned)
    meta: dict[int, tuple[bool, int]] = {}
    with db.connect("user") as conn:
        for bid, is_bpo, qty, r in conn.execute(
            f"SELECT id, is_bpo, COALESCE(quantity, 1), COALESCE(runs, 0) FROM user_blueprints WHERE id IN ({ph})",
            tuple(cleaned),
        ).fetchall():
            avail = eff_total if bool(is_bpo) else max(0, int(qty or 0) * int(r or 0))
            meta[int(bid)] = (bool(is_bpo), avail)

    bpo_ids = [bid for bid in cleaned if meta.get(bid, (False, eff_total))[0]]
    bpc_ids = [bid for bid in cleaned if not meta.get(bid, (False, eff_total))[0]]
    new_p = max(1, len(cleaned))
    new_runs = max(1, math.ceil(eff_total / new_p))
    saved_total = new_p * new_runs
    total_bpc_cap = sum(meta.get(bid, (False, eff_limit))[1] for bid in bpc_ids)
    target_total = saved_total if (bpo_ids or total_bpc_cap >= saved_total) else eff_total

    runs_by_bp: dict[int, int] = {}
    if bpo_ids:
        remaining = target_total
        share = max(1, math.ceil(target_total / new_p))
        for bid in bpc_ids:
            avail = meta.get(bid, (False, eff_limit))[1]
            if avail <= 0:
                runs_by_bp[bid] = 0
                continue
            use_r = min(avail, share, remaining) if remaining > 0 else 1
            runs_by_bp[bid] = max(1, use_r)
            remaining = max(0, remaining - use_r)
        base = remaining // len(bpo_ids)
        rem = remaining % len(bpo_ids)
        for idx, bid in enumerate(bpo_ids):
            use_r = base + (1 if idx < rem else 0)
            runs_by_bp[bid] = max(1, use_r)
    else:
        bpc_caps = [(bid, meta.get(bid, (False, eff_limit))[1]) for bid in bpc_ids]
        runs_by_bp = {
            bid: (0 if meta.get(bid, (False, eff_limit))[1] <= 0 else max(1, r))
            for bid, r in _waterfill_bpc_runs(bpc_caps, target_total).items()
        }

    return new_p, new_runs, runs_by_bp


def auto_assign_characters(
    db: Any,
    plan_ids: list[int] | None = None,
    *,
    only_unassigned: bool = True,
) -> dict[str, Any]:
    """按长周期优先贪心分配空闲角色执行待产计划，返回已分配数与超载溢出数。"""
    from services.industry import plan_service

    all_plans = plan_service.load_plans("全部")
    summary = compute_slot_summary(all_plans)
    chars_state = summary.get("chars") or []
    if not chars_state:
        return {"ok": True, "assigned": 0, "overflow": 0, "reason": "no_characters"}

    remaining: dict[str, dict[str, int]] = {}
    for ch in chars_state:
        nm = str(ch["name"])
        remaining[nm] = {
            lt: max(0, int(ch["lines"][lt]["total"]) - int(ch["lines"][lt]["planned"]))
            for lt in char_capacity.LINE_TYPES
        }

    wanted = {int(pid) for pid in plan_ids if pid} if plan_ids else None
    targets: list[dict[str, Any]] = []
    for p in all_plans:
        pid = int(p.get("id") or 0)
        if not pid:
            continue
        if wanted is not None and pid not in wanted:
            continue
        if str(p.get("status") or "").lower() != PLAN_STATUS_PENDING:
            continue
        cur_char = str(p.get("char_name") or "").strip()
        if only_unassigned and cur_char and cur_char != "-":
            continue
        targets.append(p)

    targets.sort(key=lambda x: -int(x.get("calculated_time") or 0))
    updates: list[tuple[str, int]] = []
    overflow = 0
    for p in targets:
        pid = int(p["id"])
        lt = char_capacity.capacity_line_for_category(str(p.get("category") or ""))
        need_slots = max(1, int(p.get("parallels") or 1))
        best_char = max(remaining.keys(), key=lambda nm: (remaining[nm].get(lt, 0), nm))
        avail = remaining[best_char].get(lt, 0)
        if avail < need_slots:
            overflow += 1
        remaining[best_char][lt] = max(0, avail - need_slots)
        updates.append((best_char, pid))

    if updates:
        with db.connect("user") as conn:
            conn.executemany("UPDATE production_plans SET char_name = ? WHERE id = ?", updates)
    return {"ok": True, "assigned": len(updates), "overflow": overflow}
