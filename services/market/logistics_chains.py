"""智能派单与主单顺路串联推荐引擎。"""

from __future__ import annotations

import time
from typing import Any

from .logistics_chain_helpers import filter_valid_chain_candidates, parse_chain_search_params
from .logistics_chains_scoring import (
    build_anchor_additions,
    build_route_pool,
    evaluate_chain_extension,
    finalize_chain_record,
    score_seed_candidates,
    sort_recommended_chains,
)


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
    """智能派单与主单找顺路推荐器（编排层）。"""
    from . import logistics_multi_route as _lmr
    from . import logistics_routing as _mod

    t0 = time.perf_counter()
    opts = dict(route_opts or {})
    params = parse_chain_search_params(
        start_system_id,
        ship_capacity_m3=ship_capacity_m3,
        max_collateral_isk=max_collateral_isk,
        route_opts=route_opts,
        dest_system_id=dest_system_id,
        strategy=strategy,
        max_total_jumps=max_total_jumps,
        max_detour_jumps=max_detour_jumps,
        min_reward_isk=min_reward_isk,
        min_isk_per_jump=min_isk_per_jump,
        max_approach_jumps=max_approach_jumps,
        return_to_start=return_to_start,
        resolve_route_mode_fn=_mod._resolve_route_mode,
    )
    valid = filter_valid_chain_candidates(candidates, params)
    jcache: dict[tuple[int, int], int | None] = {}
    hs_jcache: dict[tuple[int, int], int | None] = {}

    def _pair_jumps(
        a: int, b: int, cache: dict[tuple[int, int], int | None], *, mode_override: str | None = None
    ) -> int | None:
        key = (a, b)
        if key not in cache:
            cache[key] = _mod.compute_safe_route(
                a,
                b,
                route_mode=mode_override or params.effective_mode,
                avoid_systems=params.avoid_set,
                gank_kill_threshold=params.gank_threshold,
                kill_map=params.kill_map,
                safe_whitelist=params.whitelist,
                shortcut_max_kills=params.shortcut_max_kills,
            )["jumps"]
        return cache[key]

    if anchor_contract_id is not None:
        aid = int(anchor_contract_id)
        anchor = next((c for c in valid if int(c.get("contract_id") or 0) == aid), None) or next(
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
        res = build_anchor_additions(
            params.start_system_id,
            anchor,
            valid,
            cap=params.ship_capacity_m3,
            col_cap=params.max_collateral_isk,
            opts=opts,
            pair_jumps=_pair_jumps,
            jcache=jcache,
            lmr=_lmr,
            routing_mod=_mod,
        )
        if res.get("nearby_additions") or res.get("base_plan") is None:
            res["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        return res

    empty_res = {
        "mode": "smart",
        "start_system_id": params.start_system_id,
        "dest_system_id": params.dest_system_id or None,
        "strategy": params.strategy,
        "chains": [],
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }
    if not valid:
        return empty_res

    corridor_base_jumps: int | None = None
    corridor_hs_base_jumps: int | None = None
    detour_by_cid: dict[int, int] = {}
    pool_source = valid
    if params.is_corridor:
        corridor_base_jumps = _pair_jumps(params.start_system_id, params.dest_system_id, jcache)
        if params.effective_mode == "highsec":
            corridor_hs_base_jumps = corridor_base_jumps
        elif params.effective_mode == "safe_shortcut" and corridor_base_jumps is not None:
            corridor_hs_base_jumps = _pair_jumps(
                params.start_system_id, params.dest_system_id, hs_jcache, mode_override="highsec"
            )
        if corridor_base_jumps is not None:
            core_pool: list[dict[str, Any]] = []
            for c in valid:
                d_s = _pair_jumps(params.start_system_id, int(c["start_system_id"]), jcache)
                d_m = _pair_jumps(int(c["start_system_id"]), int(c["end_system_id"]), jcache)
                d_e = _pair_jumps(int(c["end_system_id"]), params.dest_system_id, jcache)
                if d_s is None or d_m is None or d_e is None:
                    continue
                detour_j = d_s + d_m + d_e - corridor_base_jumps
                detour_by_cid[int(c.get("contract_id") or 0)] = max(0, detour_j)
                if detour_j <= params.detour_limit:
                    core_pool.append(c)
            pool_source = core_pool

    pool, bundle_ipj_by_route = build_route_pool(
        pool_source,
        cap=params.ship_capacity_m3,
        col_cap=params.max_collateral_isk,
        strategy_norm=params.strategy,
        is_corridor=params.is_corridor,
        detour_by_cid=detour_by_cid,
    )
    seed_items = score_seed_candidates(
        pool,
        bundle_ipj_by_route,
        params,
        corridor_base_jumps=corridor_base_jumps,
        pair_jumps=_pair_jumps,
        jcache=jcache,
    )
    if not seed_items:
        empty_res["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        return empty_res

    seen_sets: set[frozenset[int]] = set()
    chains: list[dict[str, Any]] = []
    max_per_chain = max(1, min(int(max_contracts_per_chain), 20))
    start_name = _mod.get_system_name(params.start_system_id)
    dest_name = _mod.get_system_name(params.dest_system_id) if params.is_corridor else ""

    for seed_idx, (_seed_ipj, _seed_app, seed) in enumerate(seed_items, start=1):
        chosen = [seed]
        chosen_ids = {int(seed.get("contract_id") or 0)}
        cur_plan = _lmr.plan_multi_courier_route(
            params.start_system_id,
            chosen,
            ship_capacity_m3=params.ship_capacity_m3,
            max_collateral_isk=params.max_collateral_isk,
            route_opts=opts,
            timeout_ms=25.0,
        )
        if cur_plan.get("unfeasible"):
            continue
        cur_steps = cur_plan.get("steps") or []
        cur_last = int(cur_steps[-1]["system_id"]) if cur_steps else int(chosen[-1]["end_system_id"])
        if params.is_corridor or params.is_roundtrip_mode:
            target = params.dest_system_id if params.is_corridor else params.start_system_id
            cur_tail = _pair_jumps(cur_last, target, jcache)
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
                    detour_by_cid.get(int(x.get("contract_id") or 0), 999) if params.is_corridor else 0,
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
                    params.start_system_id,
                    [*chosen, cand],
                    ship_capacity_m3=params.ship_capacity_m3,
                    max_collateral_isk=params.max_collateral_isk,
                    route_opts=opts,
                    timeout_ms=20.0,
                )
                accept, t_total, trial_ipj, score = evaluate_chain_extension(
                    trial_plan,
                    cand,
                    cur_plan,
                    cur_eff_total,
                    cur_ipj,
                    params,
                    corridor_base_jumps=corridor_base_jumps,
                    pair_jumps=_pair_jumps,
                    jcache=jcache,
                )
                if accept and score > best_score:
                    best_score, best_eff_total, best_eff_ipj = score, t_total, trial_ipj
                    best_next, best_plan = cand, trial_plan
            if best_next is None or best_plan is None:
                break
            chosen.append(best_next)
            chosen_ids.add(int(best_next.get("contract_id") or 0))
            cur_plan, cur_eff_total, cur_ipj = best_plan, best_eff_total, best_eff_ipj

        key_set = frozenset(chosen_ids)
        if key_set in seen_sets:
            continue
        seen_sets.add(key_set)
        final_plan = _lmr.plan_multi_courier_route(
            params.start_system_id,
            chosen,
            ship_capacity_m3=params.ship_capacity_m3,
            max_collateral_isk=params.max_collateral_isk,
            route_opts=opts,
            timeout_ms=50.0,
        )
        if final_plan.get("unfeasible"):
            continue
        record = finalize_chain_record(
            seed_idx,
            chosen,
            final_plan,
            params,
            start_name=start_name,
            dest_name=dest_name,
            corridor_base_jumps=corridor_base_jumps,
            corridor_hs_base_jumps=corridor_hs_base_jumps,
            pair_jumps=_pair_jumps,
            jcache=jcache,
            hs_jcache=hs_jcache,
        )
        if record is not None:
            chains.append(record)

    chains = sort_recommended_chains(chains, params.strategy)
    return {
        "mode": "smart",
        "start_system_id": params.start_system_id,
        "dest_system_id": params.dest_system_id or None,
        "strategy": params.strategy,
        "chains": chains[: max(1, int(max_chains))],
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }
