"""智能派单与主单顺路串联推荐引擎。"""

from __future__ import annotations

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


def recommend_courier_chains(
    start_system_id: int,
    candidates: list[dict[str, Any]],
    *,
    ship_capacity_m3: float,
    max_collateral_isk: float,
    route_opts: dict[str, Any] | None = None,
    anchor_contract_id: int | None = None,
    max_chains: int = 5,
    max_contracts_per_chain: int = 8,
    dest_system_id: int = 0,
    strategy: str = "balanced",
    max_total_jumps: int = 0,
    max_detour_jumps: int = 5,
    min_reward_isk: float = 0.0,
    min_isk_per_jump: float = 0.0,
) -> dict[str, Any]:
    """智能派单与主单找顺路推荐器。

    - 若指定 `anchor_contract_id`：锁定主单并评估其他候选加入后的边际跳数与 `marginal_isk_per_jump`；
    - 若指定 `dest_system_id > 0`：沿 `start_system_id -> dest_system_id` 主干线筛选沿途合同并计入收尾跳数；
    - 否则从 `start_system_id` 出发，取综合 `ISK/跳` 最高的种子并贪心扩展顺路/返程单。
    """
    from . import logistics as _mod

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
        base_plan = _mod.plan_multi_courier_route(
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
            new_plan = _mod.plan_multi_courier_route(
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
        }

    # 一键智能派单模式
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
        if core_pool:
            pool_source = core_pool

    pool = sorted(
        pool_source,
        key=lambda x: (
            (detour_by_cid.get(int(x.get("contract_id") or 0), 999) if is_corridor else 0),
            -float(x.get("isk_per_jump") or (float(x.get("reward") or 0.0) / max(1, int(x.get("jumps") or 1)))),
            -float(x.get("reward") or 0.0),
        ),
    )[:40]

    scored_seeds: list[tuple[float, int, dict[str, Any]]] = []
    for c in pool:
        s_sys = int(c["start_system_id"])
        e_sys = int(c["end_system_id"])
        app_j = _pair_jumps(start_sys, s_sys, jcache)
        del_j = _pair_jumps(s_sys, e_sys, jcache)
        if app_j is None or del_j is None:
            continue
        reward = float(c.get("reward") or 0.0)
        tail_j = 0
        if is_corridor:
            t_j = _pair_jumps(e_sys, dest_sys, jcache)
            if t_j is None:
                continue
            tail_j = int(t_j)
        total_j = app_j + del_j + tail_j
        if max_jumps_limit > 0 and total_j > max_jumps_limit:
            continue
        score_ipj = reward / max(1, total_j)
        if is_corridor and corridor_base_jumps is not None:
            detour_j = max(0, total_j - corridor_base_jumps)
            score_ipj = reward / max(1, detour_j + 1)
        elif strategy_norm == "roundtrip":
            ret_d = _pair_jumps(e_sys, start_sys, jcache)
            if ret_d is not None and ret_d <= 5:
                score_ipj *= 1.5
        elif strategy_norm == "quick" and total_j <= 15:
            score_ipj *= 1.25
        scored_seeds.append((score_ipj, app_j, c))

    scored_seeds.sort(key=lambda x: x[0], reverse=True)
    seed_items = scored_seeds[:10]

    seen_sets: set[frozenset[int]] = set()
    chains: list[dict[str, Any]] = []
    max_per_chain = max(1, min(int(max_contracts_per_chain), 10))

    start_name = _mod.get_system_name(start_sys)
    dest_name = _mod.get_system_name(dest_sys) if is_corridor else ""

    for seed_idx, (_seed_ipj, _seed_app, seed) in enumerate(seed_items, start=1):
        chosen: list[dict[str, Any]] = [seed]
        chosen_ids: set[int] = {int(seed.get("contract_id") or 0)}
        cur_plan = _mod.plan_multi_courier_route(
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
        else:
            cur_ipj = float(cur_plan["isk_per_jump"])

        while len(chosen) < max_per_chain:
            end_systems = {int(x["end_system_id"]) for x in chosen} | {int(x["start_system_id"]) for x in chosen}
            rem = [c for c in pool if int(c.get("contract_id") or 0) not in chosen_ids]
            if not rem:
                break
            rem.sort(
                key=lambda x: (
                    (detour_by_cid.get(int(x.get("contract_id") or 0), 999) if is_corridor else 0),
                    min(
                        j if (j := _pair_jumps(es, int(x["start_system_id"]), jcache)) is not None else 999
                        for es in end_systems
                    ),
                    -float(x.get("reward") or 0.0),
                )
            )
            best_next: dict[str, Any] | None = None
            best_plan: dict[str, Any] | None = None
            best_eff_ipj = 0.0
            best_score = -1.0
            for cand in rem[:12]:
                trial_plan = _mod.plan_multi_courier_route(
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
                # 至少维持 85% 原效率才吸收顺路单，防止被低效单拖垮
                if trial_ipj >= cur_ipj * 0.85 and score > best_score:
                    best_score = score
                    best_eff_ipj = trial_ipj
                    best_next = cand
                    best_plan = trial_plan
            if best_next is None or best_plan is None:
                break
            chosen.append(best_next)
            chosen_ids.add(int(best_next.get("contract_id") or 0))
            cur_plan = best_plan
            cur_ipj = best_eff_ipj

        key_set = frozenset(chosen_ids)
        if key_set in seen_sets:
            continue
        seen_sets.add(key_set)

        final_plan = _mod.plan_multi_courier_route(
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

        if is_corridor:
            tail_j_opt = _pair_jumps(last_delivery_sys, dest_sys, jcache)
            if tail_j_opt is None:
                continue
            tail_jumps = int(tail_j_opt)
            total_jumps += tail_jumps
            out_corridor_base = corridor_base_jumps
            out_corridor_detour = max(0, total_jumps - corridor_base_jumps) if corridor_base_jumps is not None else None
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

        if max_jumps_limit > 0 and total_jumps > max_jumps_limit:
            continue

        total_reward = float(final_plan["total_reward"])
        isk_per_jump = round(total_reward / max(1, total_jumps), 0)

        if is_corridor:
            strategy_label = "沿途带货"
        elif chain_type == "roundtrip":
            strategy_label = "往返闭环"
        elif strategy_norm == "quick":
            strategy_label = "短途快跑"
        else:
            strategy_label = "顺路拼单"

        reward_str = _mod._format_isk_short(total_reward)
        detail_parts: list[str] = []
        if is_corridor and out_corridor_detour is not None:
            detail_parts.append(f"绕 {out_corridor_detour} 跳")
        if shortcut_saved_jumps is not None and int(shortcut_saved_jumps) > 0:
            detail_parts.append(f"省 {int(shortcut_saved_jumps)} 跳")
        detail_suffix = f"（{'，'.join(detail_parts)}）" if detail_parts else ""
        if is_corridor:
            summary = f"{start_name} → {dest_name} · {strategy_label} {len(chosen)} 单 · 赚 {reward_str} · 走 {total_jumps} 跳{detail_suffix}"
        else:
            summary = f"{start_name} · {strategy_label} {len(chosen)} 单 · 赚 {reward_str} · 走 {total_jumps} 跳{detail_suffix}"

        chains.append(
            {
                "chain_id": f"chain-{seed_idx}",
                "chain_type": chain_type,
                "strategy_label": strategy_label,
                "corridor_base_jumps": out_corridor_base,
                "corridor_detour_jumps": out_corridor_detour,
                "summary": summary,
                "contract_ids": [int(x.get("contract_id") or 0) for x in chosen],
                "contracts": chosen,
                "approach_jumps": approach_j,
                "total_jumps": total_jumps,
                "highsec_total_jumps": highsec_total_jumps,
                "shortcut_saved_jumps": shortcut_saved_jumps,
                "total_reward": total_reward,
                "isk_per_jump": isk_per_jump,
                "peak_volume_m3": final_plan["peak_volume_m3"],
                "peak_collateral_isk": final_plan["peak_collateral_isk"],
                "lowsec_systems": final_plan.get("lowsec_systems") or [],
                "steps": steps,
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
    }
