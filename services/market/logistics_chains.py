"""智能派单与主单顺路串联推荐引擎。"""

from __future__ import annotations

import time
from typing import Any


def _format_isk_short(amount: float) -> str:
    """将 ISK 金额格式化为紧凑中文摘要字符串。"""
    val = float(amount or 0.0)
    if val >= 1_000_000_000:
        return f"{val / 1_000_000_000:.2f}B"
    if val >= 1_000_000:
        return f"{val / 1_000_000:.1f}M"
    if val >= 1_000:
        return f"{val / 1_000:.0f}K"
    return f"{val:.0f}"


def _build_route_label(start_name: str, steps: list[dict[str, Any]], *, dest_name: str = "") -> tuple[str, str]:
    """根据步骤序列生成紧凑可读的起止路线标签与终点星系名。"""
    seq: list[str] = []
    if start_name:
        seq.append(start_name)
    for st in steps:
        sname = str(st.get("system_name") or "").strip()
        if sname and (not seq or seq[-1] != sname):
            seq.append(sname)
    if dest_name and (not seq or seq[-1] != dest_name):
        seq.append(dest_name)
    end_name = seq[-1] if seq else dest_name or start_name
    if len(seq) <= 3:
        return " → ".join(seq), end_name
    mid = seq[len(seq) // 2]
    compact = [seq[0], mid, seq[-1]]
    return " → ".join(compact), end_name


def recommend_courier_chains(
    start_system_id: int,
    candidates: list[dict[str, Any]],
    *,
    ship_capacity_m3: float,
    max_collateral_isk: float,
    route_opts: dict[str, Any] | None = None,
    anchor_contract_id: int | None = None,
    max_chains: int = 5,
    max_contracts_per_chain: int = 12,
    dest_system_id: int = 0,
    strategy: str = "balanced",
    max_total_jumps: int = 0,
    max_detour_jumps: int = 5,
    min_reward_isk: float = 0.0,
    min_isk_per_jump: float = 0.0,
    max_approach_jumps: int | None = None,
    return_to_start: bool = False,
) -> dict[str, Any]:
    """智能派单与主单找顺路推荐器。

    - 若指定 `anchor_contract_id`：锁定主单并评估其他候选加入后的边际跳数与 `marginal_isk_per_jump`；
    - 若指定 `dest_system_id > 0`：沿 `start_system_id -> dest_system_id` 主干线筛选沿途合同并计入收尾跳数；
    - 若指定 `return_to_start=True`：执行往返闭环模式，在最终汇总中计入返回起点的收尾跳数；
    - `max_approach_jumps` 仅约束首单取货距离 `start_system_id` 的跳数，不误杀回程单或沿途单。
    """
    from . import logistics_multi_route as _lmr
    from . import logistics_routing as _mod

    t0 = time.perf_counter()
    opts = dict(route_opts or {})
    start_sys = int(start_system_id)
    dest_sys = int(dest_system_id or 0)
    cap = float(ship_capacity_m3)
    col_cap = float(max_collateral_isk)
    effective_mode = _mod._resolve_route_mode(opts.get("route_mode"), bool(opts.get("highsec_only", True)))
    avoid_set = set(opts.get("avoid_systems") or ())
    whitelist = {int(x) for x in (opts.get("safe_whitelist") or set())}
    shortcut_max_kills = max(0, int(opts.get("shortcut_max_kills", 1)))
    gank_threshold = int(opts.get("gank_kill_threshold", 5))
    kill_map = opts.get("kill_map") or {}
    strategy_norm = str(strategy or "balanced").strip().lower()
    if strategy_norm not in ("balanced", "corridor", "roundtrip", "quick"):
        strategy_norm = "balanced"
    is_corridor = dest_sys > 0
    is_roundtrip_mode = bool(return_to_start and not is_corridor)
    if is_roundtrip_mode and strategy_norm == "balanced":
        strategy_norm = "roundtrip"
    first_pickup_limit = (
        int(max_approach_jumps) if max_approach_jumps is not None and int(max_approach_jumps) >= 0 else None
    )
    max_jumps_limit = max(0, int(max_total_jumps or 0))
    detour_limit = max(0, int(max_detour_jumps if max_detour_jumps is not None else 5))
    min_reward = max(0.0, float(min_reward_isk or 0.0))
    min_ipj = max(0.0, float(min_isk_per_jump or 0.0))

    valid: list[dict[str, Any]] = []
    for c in candidates:
        if not isinstance(c, dict):
            continue
        s_sys = int(c.get("start_system_id") or 0)
        e_sys = int(c.get("end_system_id") or 0)
        vol = float(c.get("volume") or 0.0)
        col = float(c.get("collateral") or 0.0)
        reward = float(c.get("reward") or 0.0)
        if not s_sys or not e_sys:
            continue
        if "structure_private_403" in (c.get("risk_flags") or ()):
            continue
        if vol > cap + 1e-6 or col > col_cap + 1e-6:
            continue
        if min_reward > 0 and reward < min_reward:
            continue
        raw_ipj = float(c.get("isk_per_jump") or 0.0)
        if min_ipj > 0 and raw_ipj < min_ipj:
            continue
        valid.append(c)

    def _pair_jumps(
        a: int,
        b: int,
        cache: dict[tuple[int, int], int | None],
        *,
        mode_override: str | None = None,
    ) -> int | None:
        key = (a, b)
        if key not in cache:
            cache[key] = _mod.compute_safe_route(
                a,
                b,
                route_mode=mode_override or effective_mode,
                avoid_systems=avoid_set,
                gank_kill_threshold=gank_threshold,
                kill_map=kill_map,
                safe_whitelist=whitelist,
                shortcut_max_kills=shortcut_max_kills,
            )["jumps"]
        return cache[key]

    jcache: dict[tuple[int, int], int | None] = {}
    hs_jcache: dict[tuple[int, int], int | None] = {}

    if anchor_contract_id is not None:
        aid = int(anchor_contract_id)
        anchor = next((c for c in valid if int(c.get("contract_id") or 0) == aid), None)
        if anchor is None:
            anchor = next(
                (c for c in candidates if isinstance(c, dict) and int(c.get("contract_id") or 0) == aid), None
            )
        if anchor is None:
            return {
                "mode": "anchor",
                "anchor_contract_id": aid,
                "base_plan": None,
                "nearby_additions": [],
                "error": f"未在候选中找到主单 #{aid}",
            }
        base_plan = _lmr.plan_multi_courier_route(
            start_sys,
            [anchor],
            ship_capacity_m3=cap,
            max_collateral_isk=col_cap,
            route_opts=opts,
            timeout_ms=40.0,
        )
        if base_plan.get("unfeasible"):
            return {
                "mode": "anchor",
                "anchor_contract_id": aid,
                "base_plan": base_plan,
                "nearby_additions": [],
            }
        base_jumps = int(base_plan["total_jumps"])
        others = [c for c in valid if int(c.get("contract_id") or 0) != aid]
        a_start = int(anchor["start_system_id"])
        a_end = int(anchor["end_system_id"])
        # 先按起终点距离+报酬做初筛取前 40 笔做精确 TSP 评估
        others.sort(
            key=lambda x: (
                min(
                    ja if (ja := _pair_jumps(a_start, int(x["start_system_id"]), jcache)) is not None else 999,
                    jb if (jb := _pair_jumps(a_end, int(x["start_system_id"]), jcache)) is not None else 999,
                ),
                -float(x.get("reward") or 0.0),
            )
        )
        additions: list[dict[str, Any]] = []
        for c in others[:40]:
            new_plan = _lmr.plan_multi_courier_route(
                start_sys,
                [anchor, c],
                ship_capacity_m3=cap,
                max_collateral_isk=col_cap,
                route_opts=opts,
                timeout_ms=25.0,
            )
            if new_plan.get("unfeasible"):
                continue
            extra_jumps = max(0, int(new_plan["total_jumps"]) - base_jumps)
            reward = float(c.get("reward") or 0.0)
            marginal_ipj = round(reward / max(1, extra_jumps), 0)
            additions.append(
                {
                    "contract_id": int(c.get("contract_id") or 0),
                    "start_system_name": str(
                        c.get("start_system_name") or _mod.get_system_name(int(c["start_system_id"]))
                    ),
                    "end_system_name": str(c.get("end_system_name") or _mod.get_system_name(int(c["end_system_id"]))),
                    "reward": reward,
                    "volume": float(c.get("volume") or 0.0),
                    "collateral": float(c.get("collateral") or 0.0),
                    "extra_jumps": extra_jumps,
                    "marginal_isk_per_jump": marginal_ipj,
                    "risk_flags": list(c.get("risk_flags") or []),
                }
            )
        additions.sort(key=lambda x: (x["marginal_isk_per_jump"], x["reward"]), reverse=True)
        return {
            "mode": "anchor",
            "anchor_contract_id": aid,
            "base_plan": base_plan,
            "nearby_additions": additions[:20],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    # 一键智能派单模式
    if not valid:
        return {
            "mode": "smart",
            "start_system_id": start_sys,
            "dest_system_id": dest_sys or None,
            "strategy": strategy_norm,
            "chains": [],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }
    corridor_base_jumps: int | None = None
    corridor_hs_base_jumps: int | None = None
    if is_corridor:
        base_route = _mod.compute_safe_route(
            start_sys,
            dest_sys,
            route_mode=effective_mode,
            avoid_systems=avoid_set,
            gank_kill_threshold=gank_threshold,
            kill_map=kill_map,
            safe_whitelist=whitelist,
            shortcut_max_kills=shortcut_max_kills,
        )
        corridor_base_jumps = base_route["jumps"]
        jcache[(start_sys, dest_sys)] = corridor_base_jumps
        if effective_mode == "highsec":
            corridor_hs_base_jumps = corridor_base_jumps
        elif effective_mode == "safe_shortcut" and corridor_base_jumps is not None:
            corridor_hs_base_jumps = _pair_jumps(start_sys, dest_sys, hs_jcache, mode_override="highsec")

    detour_by_cid: dict[int, int] = {}
    pool_source: list[dict[str, Any]] = valid
    if is_corridor and corridor_base_jumps is not None:
        core_pool: list[dict[str, Any]] = []
        for c in valid:
            s_sys = int(c["start_system_id"])
            e_sys = int(c["end_system_id"])
            d_s = _pair_jumps(start_sys, s_sys, jcache)
            d_m = _pair_jumps(s_sys, e_sys, jcache)
            d_e = _pair_jumps(e_sys, dest_sys, jcache)
            if d_s is None or d_m is None or d_e is None:
                continue
            detour_j = d_s + d_m + d_e - corridor_base_jumps
            cid = int(c.get("contract_id") or 0)
            detour_by_cid[cid] = max(0, detour_j)
            if detour_j <= detour_limit:
                core_pool.append(c)
        pool_source = core_pool

    def _pool_key(x: dict[str, Any]) -> tuple[float, ...]:
        ipj = float(x.get("isk_per_jump") or (float(x.get("reward") or 0.0) / max(1, int(x.get("jumps") or 1))))
        tot_ipj = float(x.get("total_isk_per_jump") or 0.0) or ipj
        app = x.get("approach_jumps")
        app_j = float(app) if app is not None else 999.0
        detour = float(detour_by_cid.get(int(x.get("contract_id") or 0), 999)) if is_corridor else 0.0
        reward = float(x.get("reward") or 0.0)
        if strategy_norm == "quick":
            return (detour, app_j, -tot_ipj, -reward)
        if strategy_norm == "roundtrip":
            return (detour, -tot_ipj, app_j, -reward)
        if strategy_norm == "corridor" and is_corridor:
            return (detour, -ipj, -reward)
        return (detour, -tot_ipj, -reward)

    top_single = sorted(pool_source, key=_pool_key)[:40]

    # 大货仓同路线聚合：按 (start_system_id, end_system_id) 模拟装箱计算整组效率，避免单笔截断丢掉中小单拼车组
    route_groups: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for c in pool_source:
        rk = (int(c["start_system_id"]), int(c["end_system_id"]))
        route_groups.setdefault(rk, []).append(c)

    bundle_ipj_by_route: dict[tuple[int, int], float] = {}
    ranked_routes: list[tuple[float, tuple[int, int], list[dict[str, Any]]]] = []
    for rk, items_in_route in route_groups.items():
        if len(items_in_route) < 2 and len(pool_source) <= 40:
            continue
        sorted_items = sorted(
            items_in_route,
            key=lambda x: (
                float(x.get("reward") or 0.0)
                / max(
                    1e-6,
                    max(
                        float(x.get("volume") or 0.0) / max(1.0, cap),
                        float(x.get("collateral") or 0.0) / max(1.0, col_cap),
                    ),
                )
            ),
            reverse=True,
        )
        b_vol = 0.0
        b_col = 0.0
        b_reward = 0.0
        for item in sorted_items:
            iv = float(item.get("volume") or 0.0)
            ic = float(item.get("collateral") or 0.0)
            if b_vol + iv <= cap + 1e-6 and b_col + ic <= col_cap + 1e-6:
                b_vol += iv
                b_col += ic
                b_reward += float(item.get("reward") or 0.0)
        sample_j = max(1, int(sorted_items[0].get("jumps") or 1))
        sample_app = max(0, int(sorted_items[0].get("approach_jumps") or 0))
        b_ipj = b_reward / max(1, sample_app + sample_j)
        bundle_ipj_by_route[rk] = b_ipj
        if len(items_in_route) >= 2:
            ranked_routes.append((b_ipj, rk, sorted_items))

    ranked_routes.sort(key=lambda x: x[0], reverse=True)
    pool: list[dict[str, Any]] = []
    pool_ids: set[int] = set()
    for c in top_single:
        cid = int(c.get("contract_id") or 0)
        if cid not in pool_ids:
            pool_ids.add(cid)
            pool.append(c)
    for _b_ipj, _rk, grp in ranked_routes[:15]:
        for c in grp:
            if len(pool) >= 140:
                break
            cid = int(c.get("contract_id") or 0)
            if cid not in pool_ids:
                pool_ids.add(cid)
                pool.append(c)
        if len(pool) >= 140:
            break

    scored_seeds: list[tuple[float, int, dict[str, Any]]] = []
    for c in pool:
        s_sys = int(c["start_system_id"])
        e_sys = int(c["end_system_id"])
        app_j = _pair_jumps(start_sys, s_sys, jcache)
        del_j = _pair_jumps(s_sys, e_sys, jcache)
        if app_j is None or del_j is None:
            continue
        if first_pickup_limit is not None and app_j > first_pickup_limit:
            continue
        reward = float(c.get("reward") or 0.0)
        tail_j = 0
        if is_corridor:
            t_j = _pair_jumps(e_sys, dest_sys, jcache)
            if t_j is None:
                continue
            tail_j = int(t_j)
        elif is_roundtrip_mode:
            r_j = _pair_jumps(e_sys, start_sys, jcache)
            if r_j is None:
                continue
            tail_j = int(r_j)
        total_j = app_j + del_j + tail_j
        if max_jumps_limit > 0 and total_j > max_jumps_limit:
            continue
        base_ipj = reward / max(1, total_j)
        grp_ipj = bundle_ipj_by_route.get((s_sys, e_sys), base_ipj)
        score_ipj = max(base_ipj, grp_ipj * 0.9) if not is_corridor else base_ipj
        if is_corridor and corridor_base_jumps is not None:
            detour_j = max(0, total_j - corridor_base_jumps)
            score_ipj = reward / max(1, detour_j + 1)
        elif strategy_norm == "roundtrip":
            ret_d = _pair_jumps(e_sys, start_sys, jcache)
            if ret_d is not None and ret_d <= 5:
                score_ipj *= 1.35
        elif strategy_norm == "quick" and total_j <= 15:
            score_ipj *= 1.25
        if not is_corridor and app_j == 0:
            score_ipj *= 1.15
        scored_seeds.append((score_ipj, app_j, c))

    scored_seeds.sort(key=lambda x: x[0], reverse=True)
    seed_items = scored_seeds[:10]
    if not seed_items:
        return {
            "mode": "smart",
            "start_system_id": start_sys,
            "dest_system_id": dest_sys or None,
            "strategy": strategy_norm,
            "chains": [],
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    seen_sets: set[frozenset[int]] = set()
    chains: list[dict[str, Any]] = []
    max_per_chain = max(1, min(int(max_contracts_per_chain), 20))

    start_name = _mod.get_system_name(start_sys)
    dest_name = _mod.get_system_name(dest_sys) if is_corridor else ""

    for seed_idx, (_seed_ipj, _seed_app, seed) in enumerate(seed_items, start=1):
        chosen: list[dict[str, Any]] = [seed]
        chosen_ids: set[int] = {int(seed.get("contract_id") or 0)}
        cur_plan = _lmr.plan_multi_courier_route(
            start_sys,
            chosen,
            ship_capacity_m3=cap,
            max_collateral_isk=col_cap,
            route_opts=opts,
            timeout_ms=25.0,
        )
        if cur_plan.get("unfeasible"):
            continue
        if is_corridor:
            cur_steps = cur_plan.get("steps") or []
            cur_last = int(cur_steps[-1]["system_id"]) if cur_steps else int(chosen[-1]["end_system_id"])
            cur_tail = _pair_jumps(cur_last, dest_sys, jcache)
            if cur_tail is None:
                continue
            cur_eff_total = int(cur_plan["total_jumps"]) + int(cur_tail)
            cur_ipj = float(cur_plan["total_reward"]) / max(1, cur_eff_total)
        elif is_roundtrip_mode:
            cur_steps = cur_plan.get("steps") or []
            cur_last = int(cur_steps[-1]["system_id"]) if cur_steps else int(chosen[-1]["end_system_id"])
            cur_tail = _pair_jumps(cur_last, start_sys, jcache)
            if cur_tail is None:
                continue
            cur_eff_total = int(cur_plan["total_jumps"]) + int(cur_tail)
            cur_ipj = float(cur_plan["total_reward"]) / max(1, cur_eff_total)
        else:
            cur_eff_total = int(cur_plan["total_jumps"])
            cur_ipj = float(cur_plan["isk_per_jump"])

        while len(chosen) < max_per_chain:
            start_systems = {int(x["start_system_id"]) for x in chosen}
            end_systems = {int(x["end_system_id"]) for x in chosen} | start_systems
            rem = [c for c in pool if int(c.get("contract_id") or 0) not in chosen_ids]
            if not rem:
                break
            rem.sort(
                key=lambda x: (
                    (detour_by_cid.get(int(x.get("contract_id") or 0), 999) if is_corridor else 0),
                    0
                    if (
                        int(x["start_system_id"]) in start_systems
                        and int(x["end_system_id"]) in {int(z["end_system_id"]) for z in chosen}
                    )
                    else (1 if int(x["start_system_id"]) in end_systems else 2),
                    min(
                        j if (j := _pair_jumps(es, int(x["start_system_id"]), jcache)) is not None else 999
                        for es in end_systems
                    ),
                    -float(x.get("reward") or 0.0),
                )
            )
            best_next: dict[str, Any] | None = None
            best_plan: dict[str, Any] | None = None
            best_eff_total = cur_eff_total
            best_eff_ipj = 0.0
            best_score = -1.0
            for cand in rem[:24]:
                trial_plan = _lmr.plan_multi_courier_route(
                    start_sys,
                    [*chosen, cand],
                    ship_capacity_m3=cap,
                    max_collateral_isk=col_cap,
                    route_opts=opts,
                    timeout_ms=20.0,
                )
                if trial_plan.get("unfeasible"):
                    continue
                if is_corridor:
                    t_steps = trial_plan.get("steps") or []
                    t_last = int(t_steps[-1]["system_id"]) if t_steps else int(cand["end_system_id"])
                    t_tail = _pair_jumps(t_last, dest_sys, jcache)
                    if t_tail is None:
                        continue
                    t_total = int(trial_plan["total_jumps"]) + int(t_tail)
                    if max_jumps_limit > 0 and t_total > max_jumps_limit:
                        continue
                    if corridor_base_jumps is not None and (t_total - corridor_base_jumps) > detour_limit:
                        continue
                    trial_ipj = float(trial_plan["total_reward"]) / max(1, t_total)
                    score = trial_ipj
                elif is_roundtrip_mode:
                    t_steps = trial_plan.get("steps") or []
                    t_last = int(t_steps[-1]["system_id"]) if t_steps else int(cand["end_system_id"])
                    t_tail = _pair_jumps(t_last, start_sys, jcache)
                    if t_tail is None:
                        continue
                    t_total = int(trial_plan["total_jumps"]) + int(t_tail)
                    if max_jumps_limit > 0 and t_total > max_jumps_limit:
                        continue
                    trial_ipj = float(trial_plan["total_reward"]) / max(1, t_total)
                    ret_dist = _pair_jumps(int(cand["end_system_id"]), start_sys, jcache)
                    bonus = 1.4 if (ret_dist is not None and ret_dist <= 5) else 1.0
                    score = trial_ipj * bonus
                else:
                    t_total = int(trial_plan["total_jumps"])
                    if max_jumps_limit > 0 and t_total > max_jumps_limit:
                        continue
                    trial_ipj = float(trial_plan["isk_per_jump"])
                    ret_dist = _pair_jumps(int(cand["end_system_id"]), start_sys, jcache)
                    if strategy_norm == "roundtrip":
                        bonus = 1.6 if (ret_dist is not None and ret_dist <= 5) else 1.0
                    else:
                        bonus = 1.15 if (ret_dist is not None and ret_dist <= 5) else 1.0
                    score = trial_ipj * bonus
                    if strategy_norm == "quick" and t_total > 15:
                        score *= 0.75

                extra_jumps = max(0, t_total - cur_eff_total)
                cand_reward = float(cand.get("reward") or 0.0)
                marginal_ipj = cand_reward / max(1, extra_jumps)
                zero_detour_accept = extra_jumps == 0 and cand_reward > 0
                marginal_accept = (
                    extra_jumps > 0
                    and marginal_ipj >= cur_ipj * 0.65
                    and float(trial_plan.get("volume_utilization") or 0.0)
                    > float(cur_plan.get("volume_utilization") or 0.0)
                )
                if (zero_detour_accept or trial_ipj >= cur_ipj * 0.85 or marginal_accept) and score > best_score:
                    best_score = score
                    best_eff_total = t_total
                    best_eff_ipj = trial_ipj
                    best_next = cand
                    best_plan = trial_plan
            if best_next is None or best_plan is None:
                break
            chosen.append(best_next)
            chosen_ids.add(int(best_next.get("contract_id") or 0))
            cur_plan = best_plan
            cur_eff_total = best_eff_total
            cur_ipj = best_eff_ipj

        key_set = frozenset(chosen_ids)
        if key_set in seen_sets:
            continue
        seen_sets.add(key_set)

        final_plan = _lmr.plan_multi_courier_route(
            start_sys,
            chosen,
            ship_capacity_m3=cap,
            max_collateral_isk=col_cap,
            route_opts=opts,
            timeout_ms=50.0,
        )
        if final_plan.get("unfeasible"):
            continue
        steps = final_plan.get("steps") or []
        first_pickup_sys = int(steps[0]["system_id"]) if steps else int(chosen[0]["start_system_id"])
        last_delivery_sys = int(steps[-1]["system_id"]) if steps else int(chosen[-1]["end_system_id"])
        approach_j = _pair_jumps(start_sys, first_pickup_sys, jcache) or 0
        back_dist = _pair_jumps(last_delivery_sys, start_sys, jcache)
        chain_type = "roundtrip" if (back_dist is not None and back_dist <= 5) else "oneway"

        total_jumps = int(final_plan["total_jumps"])
        highsec_total_jumps = final_plan.get("highsec_total_jumps")
        shortcut_saved_jumps = final_plan.get("shortcut_saved_jumps")
        out_corridor_base: int | None = None
        out_corridor_detour: int | None = None
        final_steps = list(steps)

        if is_corridor:
            tail_j_opt = _pair_jumps(last_delivery_sys, dest_sys, jcache)
            if tail_j_opt is None:
                continue
            tail_jumps = int(tail_j_opt)
            total_jumps += tail_jumps
            out_corridor_base = corridor_base_jumps
            out_corridor_detour = max(0, total_jumps - corridor_base_jumps) if corridor_base_jumps is not None else None
            if out_corridor_detour is not None and out_corridor_detour > detour_limit:
                continue
            if highsec_total_jumps is not None:
                if effective_mode == "highsec":
                    highsec_total_jumps = int(highsec_total_jumps) + tail_jumps
                elif effective_mode == "safe_shortcut":
                    hs_tail = _pair_jumps(last_delivery_sys, dest_sys, hs_jcache, mode_override="highsec")
                    if hs_tail is not None:
                        highsec_total_jumps = int(highsec_total_jumps) + int(hs_tail)
                        shortcut_saved_jumps = max(0, int(highsec_total_jumps) - total_jumps)
                    else:
                        highsec_total_jumps = None
                        shortcut_saved_jumps = None
            elif effective_mode == "safe_shortcut" and corridor_hs_base_jumps is not None:
                shortcut_saved_jumps = None
        elif is_roundtrip_mode and last_delivery_sys != start_sys:
            ret_j_opt = _pair_jumps(last_delivery_sys, start_sys, jcache)
            if ret_j_opt is None:
                continue
            ret_tail = int(ret_j_opt)
            total_jumps += ret_tail
            chain_type = "roundtrip"
            final_steps.append(
                {
                    "step": len(final_steps) + 1,
                    "action": "destination",
                    "contract_id": None,
                    "system_id": start_sys,
                    "system_name": start_name,
                    "location_id": start_sys,
                    "location_name": start_name,
                    "segment_jumps": ret_tail,
                    "cargo_volume_m3": 0.0,
                    "cargo_collateral_isk": 0.0,
                    "reward": 0.0,
                    "high_risk_systems": [],
                    "lowsec_systems": [],
                }
            )

        if max_jumps_limit > 0 and total_jumps > max_jumps_limit:
            continue

        total_reward = float(final_plan["total_reward"])
        isk_per_jump = round(total_reward / max(1, total_jumps), 0)
        vol_util = float(final_plan.get("volume_utilization") or 0.0)
        col_util = float(final_plan.get("collateral_utilization") or 0.0)
        col_bottleneck = bool(final_plan.get("collateral_bottleneck"))

        if is_corridor:
            strategy_label = "沿途带货"
        elif is_roundtrip_mode or chain_type == "roundtrip":
            strategy_label = "往返闭环"
        elif strategy_norm == "quick":
            strategy_label = "短途快跑"
        else:
            strategy_label = "顺路拼单"

        route_label, end_sys_name = _build_route_label(start_name, final_steps, dest_name=dest_name)
        reward_str = _format_isk_short(total_reward)
        detail_parts: list[str] = []
        if is_corridor and out_corridor_detour is not None:
            detail_parts.append(f"绕 {out_corridor_detour} 跳")
        if shortcut_saved_jumps is not None and int(shortcut_saved_jumps) > 0:
            detail_parts.append(f"省 {int(shortcut_saved_jumps)} 跳")
        detail_suffix = f"（{'，'.join(detail_parts)}）" if detail_parts else ""
        load_pct = round(vol_util * 100)
        summary = f"{route_label} · {strategy_label} {len(chosen)} 单 · 满载 {load_pct}% · 赚 {reward_str} · 走 {total_jumps} 跳{detail_suffix}"

        chains.append(
            {
                "chain_id": f"chain-{seed_idx}",
                "chain_type": chain_type,
                "strategy_label": strategy_label,
                "route_label": route_label,
                "end_system_name": end_sys_name,
                "corridor_base_jumps": out_corridor_base,
                "corridor_detour_jumps": out_corridor_detour,
                "summary": summary,
                "contract_ids": [int(x.get("contract_id") or 0) for x in chosen],
                "contracts": chosen,
                "approach_jumps": approach_j,
                "total_jumps": total_jumps,
                "highsec_total_jumps": highsec_total_jumps,
                "shortcut_saved_jumps": shortcut_saved_jumps,
                "saved_jumps": final_plan.get("saved_jumps"),
                "naive_jumps": final_plan.get("naive_jumps"),
                "high_risk_systems": final_plan.get("high_risk_systems") or [],
                "total_reward": total_reward,
                "isk_per_jump": isk_per_jump,
                "peak_volume_m3": final_plan["peak_volume_m3"],
                "peak_collateral_isk": final_plan["peak_collateral_isk"],
                "volume_utilization": vol_util,
                "collateral_utilization": col_util,
                "collateral_bottleneck": col_bottleneck,
                "lowsec_systems": final_plan.get("lowsec_systems") or [],
                "steps": final_steps,
                "solver_mode": final_plan["solver_mode"],
            }
        )

    if strategy_norm == "quick":
        short_chains = [x for x in chains if int(x["total_jumps"]) <= 15]
        if short_chains:
            short_chains.sort(key=lambda x: (float(x["isk_per_jump"]), float(x["total_reward"])), reverse=True)
            other_chains = [x for x in chains if int(x["total_jumps"]) > 15]
            other_chains.sort(
                key=lambda x: float(x["isk_per_jump"]) / max(1.0, float(x["total_jumps"]) ** 0.25),
                reverse=True,
            )
            chains = short_chains + other_chains
        else:
            chains.sort(
                key=lambda x: float(x["isk_per_jump"]) / max(1.0, float(x["total_jumps"]) ** 0.25),
                reverse=True,
            )
    elif strategy_norm == "roundtrip":
        chains.sort(
            key=lambda x: (
                float(x["isk_per_jump"]) * (1.5 if x.get("chain_type") == "roundtrip" else 1.0),
                float(x["total_reward"]),
            ),
            reverse=True,
        )
    else:
        chains.sort(key=lambda x: (float(x["isk_per_jump"]), float(x["total_reward"])), reverse=True)

    return {
        "mode": "smart",
        "start_system_id": start_sys,
        "dest_system_id": dest_sys or None,
        "strategy": strategy_norm,
        "chains": chains[: max(1, int(max_chains))],
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }
