"""快递单智能串联参数模型、候选过滤与标签格式化辅助（自 logistics_chains.py 拆分）。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class ChainSearchParams:
    """快递串联推荐引擎的规范化查询参数。"""

    start_system_id: int
    dest_system_id: int
    ship_capacity_m3: float
    max_collateral_isk: float
    effective_mode: str
    avoid_set: set[int]
    whitelist: set[int]
    shortcut_max_kills: int
    gank_threshold: int
    kill_map: dict[int, Any]
    strategy: str
    is_corridor: bool
    is_roundtrip_mode: bool
    first_pickup_limit: int | None
    max_jumps_limit: int
    detour_limit: int
    min_reward: float
    min_ipj: float


def format_isk_short(amount: float) -> str:
    """将 ISK 金额格式化为紧凑摘要字符串。"""
    val = float(amount or 0.0)
    if val >= 1_000_000_000:
        return f"{val / 1_000_000_000:.2f}B"
    if val >= 1_000_000:
        return f"{val / 1_000_000:.1f}M"
    if val >= 1_000:
        return f"{val / 1_000:.0f}K"
    return f"{val:.0f}"


def build_route_label(start_name: str, steps: list[dict[str, Any]], *, dest_name: str = "") -> tuple[str, str]:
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
    return " → ".join([seq[0], mid, seq[-1]]), end_name


def parse_chain_search_params(
    start_system_id: int,
    *,
    ship_capacity_m3: float,
    max_collateral_isk: float,
    route_opts: dict[str, Any] | None,
    dest_system_id: int,
    strategy: str,
    max_total_jumps: int,
    max_detour_jumps: int,
    min_reward_isk: float,
    min_isk_per_jump: float,
    max_approach_jumps: int | None,
    return_to_start: bool,
    resolve_route_mode_fn: Any,
) -> ChainSearchParams:
    """将扁平参数归一化为不可变 `ChainSearchParams`。"""
    opts = dict(route_opts or {})
    dest_sys = int(dest_system_id or 0)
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
    return ChainSearchParams(
        start_system_id=int(start_system_id),
        dest_system_id=dest_sys,
        ship_capacity_m3=float(ship_capacity_m3),
        max_collateral_isk=float(max_collateral_isk),
        effective_mode=resolve_route_mode_fn(opts.get("route_mode"), bool(opts.get("highsec_only", True))),
        avoid_set=set(opts.get("avoid_systems") or ()),
        whitelist={int(x) for x in (opts.get("safe_whitelist") or set())},
        shortcut_max_kills=max(0, int(opts.get("shortcut_max_kills", 1))),
        gank_threshold=int(opts.get("gank_kill_threshold", 5)),
        kill_map=opts.get("kill_map") or {},
        strategy=strategy_norm,
        is_corridor=is_corridor,
        is_roundtrip_mode=is_roundtrip_mode,
        first_pickup_limit=first_pickup_limit,
        max_jumps_limit=max(0, int(max_total_jumps or 0)),
        detour_limit=max(0, int(max_detour_jumps if max_detour_jumps is not None else 5)),
        min_reward=max(0.0, float(min_reward_isk or 0.0)),
        min_ipj=max(0.0, float(min_isk_per_jump or 0.0)),
    )


def filter_valid_chain_candidates(
    candidates: list[dict[str, Any]],
    params: ChainSearchParams,
) -> list[dict[str, Any]]:
    """过滤私有建筑 403、超容、超押金与低于最低赏金/跳效阈值的候选合同。"""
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
        if vol > params.ship_capacity_m3 + 1e-6 or col > params.max_collateral_isk + 1e-6:
            continue
        if params.min_reward > 0 and reward < params.min_reward:
            continue
        raw_ipj = float(c.get("isk_per_jump") or 0.0)
        if params.min_ipj > 0 and raw_ipj < params.min_ipj:
            continue
        valid.append(c)
    return valid


__all__ = [
    "ChainSearchParams",
    "build_route_label",
    "filter_valid_chain_candidates",
    "format_isk_short",
    "parse_chain_search_params",
]
