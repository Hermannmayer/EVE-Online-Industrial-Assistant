"""智能派单候选打分、装箱聚合、主单边际评估与链路输出格式化纯函数叶模块。"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .logistics_chain_helpers import build_route_label, format_isk_short

PairJumpsFn = Callable[..., int | None]


def build_anchor_additions(
    start_sys: int,
    anchor: dict[str, Any],
    valid: list[dict[str, Any]],
    *,
    cap: float,
    col_cap: float,
    opts: dict[str, Any],
    pair_jumps: PairJumpsFn,
    jcache: dict[tuple[int, int], int | None],
    lmr: Any,
    routing_mod: Any,
) -> dict[str, Any]:
    """锁定主单后评估其他候选加入的边际跳数与边际 ISK/跳。"""
    aid = int(anchor.get("contract_id") or 0)
    base_plan = lmr.plan_multi_courier_route(
        start_sys, [anchor], ship_capacity_m3=cap, max_collateral_isk=col_cap, route_opts=opts, timeout_ms=40.0
    )
    if base_plan.get("unfeasible"):
        return {"mode": "anchor", "anchor_contract_id": aid, "base_plan": base_plan, "nearby_additions": []}
    base_jumps = int(base_plan["total_jumps"])
    others = [c for c in valid if int(c.get("contract_id") or 0) != aid]
    a_start = int(anchor["start_system_id"])
    a_end = int(anchor["end_system_id"])
    others.sort(
        key=lambda x: (
            min(
                ja if (ja := pair_jumps(a_start, int(x["start_system_id"]), jcache)) is not None else 999,
                jb if (jb := pair_jumps(a_end, int(x["start_system_id"]), jcache)) is not None else 999,
            ),
            -float(x.get("reward") or 0.0),
        )
    )
    additions: list[dict[str, Any]] = []
    for c in others[:40]:
        new_plan = lmr.plan_multi_courier_route(
            start_sys, [anchor, c], ship_capacity_m3=cap, max_collateral_isk=col_cap, route_opts=opts, timeout_ms=25.0
        )
        if new_plan.get("unfeasible"):
            continue
        extra_jumps = max(0, int(new_plan["total_jumps"]) - base_jumps)
        reward = float(c.get("reward") or 0.0)
        additions.append(
            {
                "contract_id": int(c.get("contract_id") or 0),
                "start_system_name": str(
                    c.get("start_system_name") or routing_mod.get_system_name(int(c["start_system_id"]))
                ),
                "end_system_name": str(
                    c.get("end_system_name") or routing_mod.get_system_name(int(c["end_system_id"]))
                ),
                "reward": reward,
                "volume": float(c.get("volume") or 0.0),
                "collateral": float(c.get("collateral") or 0.0),
                "extra_jumps": extra_jumps,
                "marginal_isk_per_jump": round(reward / max(1, extra_jumps), 0),
                "risk_flags": list(c.get("risk_flags") or []),
            }
        )
    additions.sort(key=lambda x: (x["marginal_isk_per_jump"], x["reward"]), reverse=True)
    return {"mode": "anchor", "anchor_contract_id": aid, "base_plan": base_plan, "nearby_additions": additions[:20]}


def build_route_pool(
    pool_source: list[dict[str, Any]],
    *,
    cap: float,
    col_cap: float,
    strategy_norm: str,
    is_corridor: bool,
    detour_by_cid: dict[int, int],
) -> tuple[list[dict[str, Any]], dict[tuple[int, int], float]]:
    """结合单笔排行与同路线装箱效率排行构建最多 140 笔的拼单候选池。"""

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
    route_groups: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for c in pool_source:
        route_groups.setdefault((int(c["start_system_id"]), int(c["end_system_id"])), []).append(c)

    bundle_ipj_by_route: dict[tuple[int, int], float] = {}
    ranked_routes: list[tuple[float, tuple[int, int], list[dict[str, Any]]]] = []
    for rk, items in route_groups.items():
        if len(items) < 2 and len(pool_source) <= 40:
            continue
        sorted_items = sorted(
            items,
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
        if len(items) >= 2:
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
    return pool, bundle_ipj_by_route


def score_seed_candidates(
    pool: list[dict[str, Any]],
    bundle_ipj_by_route: dict[tuple[int, int], float],
    params: Any,
    *,
    corridor_base_jumps: int | None,
    pair_jumps: PairJumpsFn,
    jcache: dict[tuple[int, int], int | None],
) -> list[tuple[float, int, dict[str, Any]]]:
    """筛选并打分种子合同，返回按优先级降序排列的前 10 笔。"""
    scored: list[tuple[float, int, dict[str, Any]]] = []
    start_sys = params.start_system_id
    dest_sys = params.dest_system_id
    is_corridor = params.is_corridor
    is_roundtrip_mode = params.is_roundtrip_mode
    for c in pool:
        s_sys = int(c["start_system_id"])
        e_sys = int(c["end_system_id"])
        app_j = pair_jumps(start_sys, s_sys, jcache)
        del_j = pair_jumps(s_sys, e_sys, jcache)
        if app_j is None or del_j is None:
            continue
        if params.first_pickup_limit is not None and app_j > params.first_pickup_limit:
            continue
        tail_j = 0
        if is_corridor:
            t_j = pair_jumps(e_sys, dest_sys, jcache)
            if t_j is None:
                continue
            tail_j = int(t_j)
        elif is_roundtrip_mode:
            r_j = pair_jumps(e_sys, start_sys, jcache)
            if r_j is None:
                continue
            tail_j = int(r_j)
        total_j = app_j + del_j + tail_j
        if params.max_jumps_limit > 0 and total_j > params.max_jumps_limit:
            continue
        reward = float(c.get("reward") or 0.0)
        base_ipj = reward / max(1, total_j)
        grp_ipj = bundle_ipj_by_route.get((s_sys, e_sys), base_ipj)
        score_ipj = max(base_ipj, grp_ipj * 0.9) if not is_corridor else base_ipj
        if is_corridor and corridor_base_jumps is not None:
            score_ipj = reward / max(1, max(0, total_j - corridor_base_jumps) + 1)
        elif params.strategy == "roundtrip":
            ret_d = pair_jumps(e_sys, start_sys, jcache)
            if ret_d is not None and ret_d <= 5:
                score_ipj *= 1.35
        elif params.strategy == "quick" and total_j <= 15:
            score_ipj *= 1.25
        if not is_corridor and app_j == 0:
            score_ipj *= 1.15
        scored.append((score_ipj, app_j, c))
    scored.sort(key=lambda x: x[0], reverse=True)
    return scored[:10]


def evaluate_chain_extension(
    trial_plan: dict[str, Any],
    cand: dict[str, Any],
    cur_plan: dict[str, Any],
    cur_eff_total: int,
    cur_ipj: float,
    params: Any,
    *,
    corridor_base_jumps: int | None,
    pair_jumps: PairJumpsFn,
    jcache: dict[tuple[int, int], int | None],
) -> tuple[bool, int, float, float]:
    """评估在当前链路上追加 cand 是否可行且更优，返回 (accept, t_total, trial_ipj, score)。"""
    if trial_plan.get("unfeasible"):
        return False, 0, 0.0, -1.0
    t_steps = trial_plan.get("steps") or []
    t_last = int(t_steps[-1]["system_id"]) if t_steps else int(cand["end_system_id"])
    if params.is_corridor:
        t_tail = pair_jumps(t_last, params.dest_system_id, jcache)
        if t_tail is None:
            return False, 0, 0.0, -1.0
        t_total = int(trial_plan["total_jumps"]) + int(t_tail)
        if params.max_jumps_limit > 0 and t_total > params.max_jumps_limit:
            return False, 0, 0.0, -1.0
        if corridor_base_jumps is not None and (t_total - corridor_base_jumps) > params.detour_limit:
            return False, 0, 0.0, -1.0
        trial_ipj = float(trial_plan["total_reward"]) / max(1, t_total)
        score = trial_ipj
    elif params.is_roundtrip_mode:
        t_tail = pair_jumps(t_last, params.start_system_id, jcache)
        if t_tail is None:
            return False, 0, 0.0, -1.0
        t_total = int(trial_plan["total_jumps"]) + int(t_tail)
        if params.max_jumps_limit > 0 and t_total > params.max_jumps_limit:
            return False, 0, 0.0, -1.0
        trial_ipj = float(trial_plan["total_reward"]) / max(1, t_total)
        ret_dist = pair_jumps(int(cand["end_system_id"]), params.start_system_id, jcache)
        score = trial_ipj * (1.4 if (ret_dist is not None and ret_dist <= 5) else 1.0)
    else:
        t_total = int(trial_plan["total_jumps"])
        if params.max_jumps_limit > 0 and t_total > params.max_jumps_limit:
            return False, 0, 0.0, -1.0
        trial_ipj = float(trial_plan["isk_per_jump"])
        ret_dist = pair_jumps(int(cand["end_system_id"]), params.start_system_id, jcache)
        if params.strategy == "roundtrip":
            bonus = 1.6 if (ret_dist is not None and ret_dist <= 5) else 1.0
        else:
            bonus = 1.15 if (ret_dist is not None and ret_dist <= 5) else 1.0
        score = trial_ipj * bonus
        if params.strategy == "quick" and t_total > 15:
            score *= 0.75

    extra_jumps = max(0, t_total - cur_eff_total)
    cand_reward = float(cand.get("reward") or 0.0)
    marginal_ipj = cand_reward / max(1, extra_jumps)
    zero_detour_accept = extra_jumps == 0 and cand_reward > 0
    marginal_accept = (
        extra_jumps > 0
        and marginal_ipj >= cur_ipj * 0.65
        and float(trial_plan.get("volume_utilization") or 0.0) > float(cur_plan.get("volume_utilization") or 0.0)
    )
    accept = zero_detour_accept or trial_ipj >= cur_ipj * 0.85 or marginal_accept
    return accept, t_total, trial_ipj, score


def finalize_chain_record(
    seed_idx: int,
    chosen: list[dict[str, Any]],
    final_plan: dict[str, Any],
    params: Any,
    *,
    start_name: str,
    dest_name: str,
    corridor_base_jumps: int | None,
    corridor_hs_base_jumps: int | None,
    pair_jumps: PairJumpsFn,
    jcache: dict[tuple[int, int], int | None],
    hs_jcache: dict[tuple[int, int], int | None],
) -> dict[str, Any] | None:
    """计算最终收尾跳数、高安省跳对比与汇总文案，不满足约束时返回 None。"""
    steps = final_plan.get("steps") or []
    first_pickup_sys = int(steps[0]["system_id"]) if steps else int(chosen[0]["start_system_id"])
    last_delivery_sys = int(steps[-1]["system_id"]) if steps else int(chosen[-1]["end_system_id"])
    approach_j = pair_jumps(params.start_system_id, first_pickup_sys, jcache) or 0
    back_dist = pair_jumps(last_delivery_sys, params.start_system_id, jcache)
    chain_type = "roundtrip" if (back_dist is not None and back_dist <= 5) else "oneway"

    total_jumps = int(final_plan["total_jumps"])
    highsec_total_jumps = final_plan.get("highsec_total_jumps")
    shortcut_saved_jumps = final_plan.get("shortcut_saved_jumps")
    out_corridor_base: int | None = None
    out_corridor_detour: int | None = None
    final_steps = list(steps)

    if params.is_corridor:
        tail_j_opt = pair_jumps(last_delivery_sys, params.dest_system_id, jcache)
        if tail_j_opt is None:
            return None
        tail_jumps = int(tail_j_opt)
        total_jumps += tail_jumps
        out_corridor_base = corridor_base_jumps
        out_corridor_detour = max(0, total_jumps - corridor_base_jumps) if corridor_base_jumps is not None else None
        if out_corridor_detour is not None and out_corridor_detour > params.detour_limit:
            return None
        if highsec_total_jumps is not None:
            if params.effective_mode == "highsec":
                highsec_total_jumps = int(highsec_total_jumps) + tail_jumps
            elif params.effective_mode == "safe_shortcut":
                hs_tail = pair_jumps(last_delivery_sys, params.dest_system_id, hs_jcache, mode_override="highsec")
                if hs_tail is not None:
                    highsec_total_jumps = int(highsec_total_jumps) + int(hs_tail)
                    shortcut_saved_jumps = max(0, int(highsec_total_jumps) - total_jumps)
                else:
                    highsec_total_jumps = None
                    shortcut_saved_jumps = None
        elif params.effective_mode == "safe_shortcut" and corridor_hs_base_jumps is not None:
            shortcut_saved_jumps = None
    elif params.is_roundtrip_mode and last_delivery_sys != params.start_system_id:
        ret_j_opt = pair_jumps(last_delivery_sys, params.start_system_id, jcache)
        if ret_j_opt is None:
            return None
        ret_tail = int(ret_j_opt)
        total_jumps += ret_tail
        chain_type = "roundtrip"
        final_steps.append(
            {
                "step": len(final_steps) + 1,
                "action": "destination",
                "contract_id": None,
                "system_id": params.start_system_id,
                "system_name": start_name,
                "location_id": params.start_system_id,
                "location_name": start_name,
                "segment_jumps": ret_tail,
                "cargo_volume_m3": 0.0,
                "cargo_collateral_isk": 0.0,
                "reward": 0.0,
                "high_risk_systems": [],
                "lowsec_systems": [],
            }
        )

    if params.max_jumps_limit > 0 and total_jumps > params.max_jumps_limit:
        return None
    total_reward = float(final_plan["total_reward"])
    vol_util = float(final_plan.get("volume_utilization") or 0.0)
    strategy_label = (
        "沿途带货"
        if params.is_corridor
        else (
            "往返闭环"
            if (params.is_roundtrip_mode or chain_type == "roundtrip")
            else ("短途快跑" if params.strategy == "quick" else "顺路拼单")
        )
    )
    route_label, end_sys_name = build_route_label(start_name, final_steps, dest_name=dest_name)
    detail_parts: list[str] = []
    if params.is_corridor and out_corridor_detour is not None:
        detail_parts.append(f"绕 {out_corridor_detour} 跳")
    if shortcut_saved_jumps is not None and int(shortcut_saved_jumps) > 0:
        detail_parts.append(f"省 {int(shortcut_saved_jumps)} 跳")
    detail_suffix = f"（{'，'.join(detail_parts)}）" if detail_parts else ""
    summary = (
        f"{route_label} · {strategy_label} {len(chosen)} 单 · 满载 {round(vol_util * 100)}% "
        f"· 赚 {format_isk_short(total_reward)} · 走 {total_jumps} 跳{detail_suffix}"
    )
    return {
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
        "isk_per_jump": round(total_reward / max(1, total_jumps), 0),
        "peak_volume_m3": final_plan["peak_volume_m3"],
        "peak_collateral_isk": final_plan["peak_collateral_isk"],
        "volume_utilization": vol_util,
        "collateral_utilization": float(final_plan.get("collateral_utilization") or 0.0),
        "collateral_bottleneck": bool(final_plan.get("collateral_bottleneck")),
        "lowsec_systems": final_plan.get("lowsec_systems") or [],
        "steps": final_steps,
        "solver_mode": final_plan["solver_mode"],
    }


def sort_recommended_chains(chains: list[dict[str, Any]], strategy_norm: str) -> list[dict[str, Any]]:
    """按推荐策略对最终链路进行排序。"""
    if strategy_norm == "quick":
        short_chains = [x for x in chains if int(x["total_jumps"]) <= 15]
        if short_chains:
            short_chains.sort(key=lambda x: (float(x["isk_per_jump"]), float(x["total_reward"])), reverse=True)
            other_chains = [x for x in chains if int(x["total_jumps"]) > 15]
            other_chains.sort(
                key=lambda x: float(x["isk_per_jump"]) / max(1.0, float(x["total_jumps"]) ** 0.25),
                reverse=True,
            )
            return short_chains + other_chains
        chains.sort(
            key=lambda x: float(x["isk_per_jump"]) / max(1.0, float(x["total_jumps"]) ** 0.25),
            reverse=True,
        )
        return chains
    if strategy_norm == "roundtrip":
        chains.sort(
            key=lambda x: (
                float(x["isk_per_jump"]) * (1.5 if x.get("chain_type") == "roundtrip" else 1.0),
                float(x["total_reward"]),
            ),
            reverse=True,
        )
        return chains
    chains.sort(key=lambda x: (float(x["isk_per_jump"]), float(x["total_reward"])), reverse=True)
    return chains
