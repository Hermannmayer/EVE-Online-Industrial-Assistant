"""多单快递 Pickup & Delivery 约束 TSP 路径规划器。"""

from __future__ import annotations

import time
from typing import Any


def plan_multi_courier_route(
    start_system_id: int,
    contracts: list[dict[str, Any]],
    *,
    ship_capacity_m3: float,
    max_collateral_isk: float,
    route_opts: dict[str, Any] | None = None,
    timeout_ms: float = 50.0,
) -> dict[str, Any]:
    """多单快递 Pickup & Delivery 约束 TSP 求解器（先装后卸 + 动态舱容/抵押上限）。

    对 ≤10 单优先运行分枝定界精确求解；超时 `timeout_ms` ms 自动回退至贪心 + 2-opt 可行解。
    """
    from . import logistics_routing as _mod

    t0 = time.perf_counter()
    opts = route_opts or {}
    highsec_only = bool(opts.get("highsec_only", True))
    effective_mode = _mod._resolve_route_mode(opts.get("route_mode"), highsec_only)
    avoid_systems = set(opts.get("avoid_systems") or ())
    whitelist = {int(x) for x in (opts.get("safe_whitelist") or set())}
    shortcut_max_kills = max(0, int(opts.get("shortcut_max_kills", 1)))
    gank_threshold = int(opts.get("gank_kill_threshold", 5))
    kill_map = opts.get("kill_map")

    def _valid_sys_id(val: Any) -> int:
        if val is None or isinstance(val, bool):
            return 0
        try:
            n_val = int(val)
        except (TypeError, ValueError):
            return 0
        return n_val if n_val > 0 else 0

    items = [
        c
        for c in contracts
        if isinstance(c, dict)
        and _valid_sys_id(c.get("start_system_id")) > 0
        and _valid_sys_id(c.get("end_system_id")) > 0
    ][:20]
    n = len(items)
    if n == 0:
        return {
            "steps": [],
            "total_jumps": 0,
            "naive_jumps": 0,
            "saved_jumps": 0,
            "total_reward": 0.0,
            "isk_per_jump": 0.0,
            "peak_volume_m3": 0.0,
            "peak_collateral_isk": 0.0,
            "volume_utilization": 0.0,
            "collateral_utilization": 0.0,
            "collateral_bottleneck": False,
            "high_risk_systems": [],
            "lowsec_systems": [],
            "route_mode": effective_mode,
            "highsec_total_jumps": 0 if effective_mode == "highsec" else None,
            "shortcut_saved_jumps": None,
            "solver_mode": "bnb",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "unfeasible": False,
        }

    graph, security = _mod._load_gate_graph()
    blocked_global = {int(x) for x in avoid_systems}
    kills_local = kill_map or {}

    # 预计算涉及的所有星系对安全路线（每起点单次 Dijkstra，全部目标命中即提前终止）
    sys_set: set[int] = {int(start_system_id)}
    for c in items:
        sys_set.add(int(c["start_system_id"]))
        sys_set.add(int(c["end_system_id"]))
    sys_list = sorted(sys_set)
    route_cache: dict[tuple[int, int], dict[str, Any]] = {}

    for src in sys_list:
        targets = set(sys_list) - {src}
        route_cache[(src, src)] = {
            "jumps": 0,
            "path": [src],
            "high_risk_systems": [],
            "lowsec_systems": [],
            "route_mode": effective_mode,
        }
        non_blocked_targets = targets - blocked_global
        if non_blocked_targets:
            res_map = _mod._dijkstra_targets(
                src,
                non_blocked_targets,
                graph,
                security,
                effective_mode=effective_mode,
                blocked=blocked_global,
                whitelist=whitelist,
                shortcut_max_kills=shortcut_max_kills,
                gank_kill_threshold=gank_threshold,
                kills=kills_local,
                gank_penalty=50.0,
            )
            for dst, rinfo in res_map.items():
                route_cache[(src, dst)] = rinfo
        for b_dst in targets & blocked_global:
            res_map = _mod._dijkstra_targets(
                src,
                {b_dst},
                graph,
                security,
                effective_mode=effective_mode,
                blocked=blocked_global,
                whitelist=whitelist,
                shortcut_max_kills=shortcut_max_kills,
                gank_kill_threshold=gank_threshold,
                kills=kills_local,
                gank_penalty=50.0,
            )
            route_cache[(src, b_dst)] = res_map[b_dst]

    def _get_route(a: int, b: int) -> dict[str, Any]:
        return route_cache.get(
            (a, b),
            {
                "jumps": 0 if a == b else None,
                "path": [a] if a == b else [],
                "high_risk_systems": [],
                "lowsec_systems": [],
                "route_mode": effective_mode,
            },
        )

    # 检查单笔可行性与计算朴素顺序总跳数
    naive_jumps = 0
    cur_sys = int(start_system_id)
    for c in items:
        s_sys = int(c["start_system_id"])
        e_sys = int(c["end_system_id"])
        r1 = _get_route(cur_sys, s_sys)
        r2 = _get_route(s_sys, e_sys)
        if r1["jumps"] is None or r2["jumps"] is None:
            return {
                "steps": [],
                "total_jumps": 0,
                "naive_jumps": 0,
                "saved_jumps": 0,
                "total_reward": sum(float(x.get("reward") or 0.0) for x in items),
                "isk_per_jump": 0.0,
                "peak_volume_m3": 0.0,
                "peak_collateral_isk": 0.0,
                "volume_utilization": 0.0,
                "collateral_utilization": 0.0,
                "collateral_bottleneck": False,
                "high_risk_systems": [],
                "lowsec_systems": [],
                "route_mode": effective_mode,
                "highsec_total_jumps": None,
                "shortcut_saved_jumps": None,
                "solver_mode": "unfeasible",
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "unfeasible": True,
                "reason": f"合同 #{c.get('contract_id')} 在当前避险条件下不可达",
            }
        naive_jumps += int(r1["jumps"]) + int(r2["jumps"])
        cur_sys = e_sys

    # 每个动作表示为 (contract_idx, is_pickup)
    def _eval_seq(seq: list[tuple[int, bool]]) -> int | None:
        pos = int(start_system_id)
        total = 0
        for idx, is_p in seq:
            nxt = int(items[idx]["start_system_id" if is_p else "end_system_id"])
            rj = _get_route(pos, nxt)["jumps"]
            if rj is None:
                return None
            total += int(rj)
            pos = nxt
        return total

    def _feasible_seq(seq: list[tuple[int, bool]]) -> bool:
        vol = 0.0
        col = 0.0
        picked: set[int] = set()
        for idx, is_p in seq:
            c = items[idx]
            if is_p:
                if idx in picked:
                    return False
                picked.add(idx)
                vol += float(c.get("volume") or 0.0)
                col += float(c.get("collateral") or 0.0)
                if vol > ship_capacity_m3 + 1e-6 or col > max_collateral_isk + 1e-6:
                    return False
            else:
                if idx not in picked:
                    return False
                vol -= float(c.get("volume") or 0.0)
                col -= float(c.get("collateral") or 0.0)
        return True

    # 先构建贪心可行解作为初始上界
    greedy_seq: list[tuple[int, bool]] = []
    picked_mask = 0
    done_mask = 0
    g_vol = 0.0
    g_col = 0.0
    g_pos = int(start_system_id)
    while done_mask != (1 << n) - 1:
        best_act: tuple[int, bool] | None = None
        best_d = float("inf")
        for i in range(n):
            bit = 1 << i
            c = items[i]
            if not (picked_mask & bit):
                nv = g_vol + float(c.get("volume") or 0.0)
                nc = g_col + float(c.get("collateral") or 0.0)
                if nv <= ship_capacity_m3 + 1e-6 and nc <= max_collateral_isk + 1e-6:
                    d = _get_route(g_pos, int(c["start_system_id"]))["jumps"]
                    if d is not None and d < best_d:
                        best_d = d
                        best_act = (i, True)
            elif not (done_mask & bit):
                d = _get_route(g_pos, int(c["end_system_id"]))["jumps"]
                if d is not None and d < best_d:
                    best_d = d
                    best_act = (i, False)
        if best_act is None:
            break
        i, is_p = best_act
        bit = 1 << i
        c = items[i]
        if is_p:
            picked_mask |= bit
            g_vol += float(c.get("volume") or 0.0)
            g_col += float(c.get("collateral") or 0.0)
            g_pos = int(c["start_system_id"])
        else:
            done_mask |= bit
            g_vol = max(0.0, g_vol - float(c.get("volume") or 0.0))
            g_col = max(0.0, g_col - float(c.get("collateral") or 0.0))
            g_pos = int(c["end_system_id"])
        greedy_seq.append(best_act)

    if len(greedy_seq) != 2 * n:
        return {
            "steps": [],
            "total_jumps": 0,
            "naive_jumps": naive_jumps,
            "saved_jumps": 0,
            "total_reward": sum(float(x.get("reward") or 0.0) for x in items),
            "isk_per_jump": 0.0,
            "peak_volume_m3": 0.0,
            "peak_collateral_isk": 0.0,
            "volume_utilization": 0.0,
            "collateral_utilization": 0.0,
            "collateral_bottleneck": False,
            "high_risk_systems": [],
            "lowsec_systems": [],
            "route_mode": effective_mode,
            "highsec_total_jumps": None,
            "shortcut_saved_jumps": None,
            "solver_mode": "unfeasible",
            "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "unfeasible": True,
            "reason": "当前船型容量或安全抵押上限无法同时满足所选合同约束",
        }

    best_seq = greedy_seq
    eval_cost = _eval_seq(best_seq)
    assert eval_cost is not None
    best_cost: int = eval_cost

    # 对贪心解做轻量 2-opt 改进（严格受硬截止时间约束）
    hard_deadline = t0 + max(5.0, timeout_ms - 2.0) / 1000.0

    def _two_opt(seq: list[tuple[int, bool]], cost: int) -> tuple[list[tuple[int, bool]], int]:
        improved = True
        cur_seq = seq[:]
        cur_cost = cost
        while improved and time.perf_counter() < hard_deadline:
            improved = False
            for a in range(len(cur_seq) - 1):
                if time.perf_counter() >= hard_deadline:
                    break
                for b in range(a + 1, len(cur_seq)):
                    cand = cur_seq[:a] + list(reversed(cur_seq[a : b + 1])) + cur_seq[b + 1 :]
                    if not _feasible_seq(cand):
                        continue
                    cc = _eval_seq(cand)
                    if cc is not None and cc < cur_cost:
                        cur_seq, cur_cost = cand, cc
                        improved = True
                        break
                if improved:
                    break
        return cur_seq, cur_cost

    # 分枝定界（严格受 timeout_ms 限制，预留 8ms 收尾余量）
    deadline = t0 + max(5.0, timeout_ms - 8.0) / 1000.0
    timed_out = False
    solver_mode = "bnb"
    if n <= 8:
        cur_seq: list[tuple[int, bool]] = []
        full_mask = (1 << n) - 1

        def _dfs(pos: int, cost: int, pmask: int, dmask: int, vol: float, col: float) -> None:
            nonlocal best_cost, best_seq, timed_out
            if cost >= best_cost:
                return
            if time.perf_counter() >= deadline:
                timed_out = True
                return
            if dmask == full_mask:
                best_cost = cost
                best_seq = cur_seq[:]
                return
            # 按到当前点的距离升序枚举以加速剪枝
            cands: list[tuple[int, int, bool, int]] = []
            for i in range(n):
                bit = 1 << i
                c = items[i]
                if not (pmask & bit):
                    nv = vol + float(c.get("volume") or 0.0)
                    nc = col + float(c.get("collateral") or 0.0)
                    if nv <= ship_capacity_m3 + 1e-6 and nc <= max_collateral_isk + 1e-6:
                        nxt = int(c["start_system_id"])
                        rj = _get_route(pos, nxt)["jumps"]
                        if rj is not None:
                            cands.append((int(rj), i, True, nxt))
                elif not (dmask & bit):
                    nxt = int(c["end_system_id"])
                    rj = _get_route(pos, nxt)["jumps"]
                    if rj is not None:
                        cands.append((int(rj), i, False, nxt))
            cands.sort(key=lambda x: x[0])
            for d, i, is_p, nxt in cands:
                if cost + d >= best_cost:
                    break
                bit = 1 << i
                c = items[i]
                cur_seq.append((i, is_p))
                if is_p:
                    _dfs(
                        nxt,
                        cost + d,
                        pmask | bit,
                        dmask,
                        vol + float(c.get("volume") or 0.0),
                        col + float(c.get("collateral") or 0.0),
                    )
                else:
                    _dfs(
                        nxt,
                        cost + d,
                        pmask,
                        dmask | bit,
                        max(0.0, vol - float(c.get("volume") or 0.0)),
                        max(0.0, col - float(c.get("collateral") or 0.0)),
                    )
                cur_seq.pop()
                if timed_out:
                    return

        _dfs(int(start_system_id), 0, 0, 0, 0.0, 0.0)
        if timed_out:
            solver_mode = "greedy_2opt"
            best_seq, best_cost = _two_opt(best_seq, best_cost)
    else:
        solver_mode = "greedy_2opt"
        best_seq, best_cost = _two_opt(best_seq, best_cost)

    # 展开逐步装卸清单
    gate_names = _mod._GATE_NAMES
    steps: list[dict[str, Any]] = []
    pos = int(start_system_id)
    vol = 0.0
    col = 0.0
    peak_vol = 0.0
    peak_col = 0.0
    risk_seen: dict[int, dict[str, Any]] = {}
    lowsec_seen: dict[int, dict[str, Any]] = {}
    for seq_idx, (i, is_p) in enumerate(best_seq, start=1):
        c = items[i]
        target_sys = int(c["start_system_id" if is_p else "end_system_id"])
        rinfo = _get_route(pos, target_sys)
        seg_jumps = int(rinfo["jumps"] or 0)
        for hr_item in rinfo["high_risk_systems"]:
            risk_seen[int(hr_item["system_id"])] = hr_item
        for ls_item in rinfo.get("lowsec_systems") or []:
            lowsec_seen[int(ls_item["system_id"])] = ls_item
        if is_p:
            vol += float(c.get("volume") or 0.0)
            col += float(c.get("collateral") or 0.0)
        else:
            vol = max(0.0, vol - float(c.get("volume") or 0.0))
            col = max(0.0, col - float(c.get("collateral") or 0.0))
        peak_vol = max(peak_vol, vol)
        peak_col = max(peak_col, col)
        steps.append(
            {
                "step": seq_idx,
                "action": "pickup" if is_p else "delivery",
                "contract_id": c.get("contract_id"),
                "system_id": target_sys,
                "system_name": gate_names.get(target_sys, str(target_sys)),
                "location_id": c.get("start_location_id" if is_p else "end_location_id"),
                "location_name": str(c.get("start_name" if is_p else "end_name") or ""),
                "segment_jumps": seg_jumps,
                "cargo_volume_m3": round(vol, 2),
                "cargo_collateral_isk": round(col, 0),
                "reward": float(c.get("reward") or 0.0) if not is_p else 0.0,
                "high_risk_systems": rinfo["high_risk_systems"],
                "lowsec_systems": rinfo.get("lowsec_systems") or [],
            }
        )
        pos = target_sys

    highsec_total_jumps: int | None = None
    shortcut_saved_jumps: int | None = None
    if effective_mode == "highsec":
        highsec_total_jumps = best_cost
    elif effective_mode == "safe_shortcut":
        hs_sum = 0
        hs_pos = int(start_system_id)
        hs_ok = True
        for i, is_p in best_seq:
            nxt = int(items[i]["start_system_id" if is_p else "end_system_id"])
            hs_r = _mod.compute_safe_route(
                hs_pos,
                nxt,
                route_mode="highsec",
                avoid_systems=blocked_global,
                gank_kill_threshold=gank_threshold,
                kill_map=kills_local,
            )
            if hs_r["jumps"] is None:
                hs_ok = False
                break
            hs_sum += int(hs_r["jumps"])
            hs_pos = nxt
        if hs_ok:
            highsec_total_jumps = hs_sum
            shortcut_saved_jumps = max(0, hs_sum - best_cost)

    total_reward = sum(float(x.get("reward") or 0.0) for x in items)
    volume_utilization = round(peak_vol / ship_capacity_m3, 4) if ship_capacity_m3 > 0 else 0.0
    collateral_utilization = round(peak_col / max_collateral_isk, 4) if max_collateral_isk > 0 else 0.0
    collateral_bottleneck = bool(volume_utilization < 0.6 and collateral_utilization >= 0.85)
    return {
        "steps": steps,
        "total_jumps": best_cost,
        "naive_jumps": naive_jumps,
        "saved_jumps": max(0, naive_jumps - best_cost),
        "total_reward": round(total_reward, 0),
        "isk_per_jump": round(total_reward / max(1, best_cost), 0),
        "peak_volume_m3": round(peak_vol, 2),
        "peak_collateral_isk": round(peak_col, 0),
        "volume_utilization": volume_utilization,
        "collateral_utilization": collateral_utilization,
        "collateral_bottleneck": collateral_bottleneck,
        "high_risk_systems": list(risk_seen.values()),
        "lowsec_systems": list(lowsec_seen.values()),
        "route_mode": effective_mode,
        "highsec_total_jumps": highsec_total_jumps,
        "shortcut_saved_jumps": shortcut_saved_jumps,
        "solver_mode": solver_mode,
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "unfeasible": False,
    }
