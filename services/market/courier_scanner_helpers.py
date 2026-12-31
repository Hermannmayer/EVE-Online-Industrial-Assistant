"""快递合同扫描参数数据类与过滤、安全评估、排序纯辅助叶模块。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from core.logger import log
from services.infra.database_manager import get_db

_VALID_SORT_KEYS = frozenset(
    {
        "isk_per_jump",
        "total_isk_per_jump",
        "reward",
        "isk_per_m3_jump",
        "jumps",
        "approach_jumps",
        "detour_jumps",
        "isk_per_detour_jump",
        "volume",
        "collateral",
    }
)


@dataclass(slots=True)
class CourierScanParams:
    """快递合同扫描归一化参数。"""

    effective_mode: str
    eff_highsec: bool
    whitelist: set[int]
    start_sys: int
    dest_sys: int
    detour_limit: int
    sc_max_kills: int
    gank_thr: int
    avoid_systems: set[int] | None
    avoid_gank_systems: bool
    npc_only: bool
    direction: str
    kw: str
    max_approach_jumps: int | None
    corridor_only: bool
    min_isk_per_jump: float
    sort_by: str
    limit: int


def build_scan_sql(
    *,
    region_id: int | None,
    region_ids: list[int] | None,
    npc_only: bool,
    start_sys: int,
    max_approach_jumps: int | None,
    min_hours_left: float | None,
    max_volume_m3: float,
    max_collateral_isk: float,
    min_reward_isk: float,
    limit: int,
) -> tuple[str, tuple[Any, ...]]:
    """构建公开快递合同 SQLite 预筛选查询。"""
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    where = ["type = 'courier'", "(date_expired IS NULL OR date_expired = '' OR date_expired > ?)"]
    params: list[Any] = [now_iso]
    if min_hours_left is not None and float(min_hours_left) > 0:
        min_exp_iso = (datetime.now(UTC) + timedelta(hours=float(min_hours_left))).strftime("%Y-%m-%dT%H:%M:%SZ")
        where.append("(date_expired IS NULL OR date_expired = '' OR date_expired >= ?)")
        params.append(min_exp_iso)
    rids = [int(x) for x in (region_ids or []) if int(x) > 0]
    if rids:
        placeholders = ",".join("?" for _ in rids)
        where.append(f"region_id IN ({placeholders})")
        params.extend(rids)
    elif region_id and int(region_id) > 0:
        where.append("region_id = ?")
        params.append(int(region_id))
    elif start_sys > 0 and max_approach_jumps is not None and int(max_approach_jumps) >= 0:
        _append_nearby_region_filter(where, params, start_sys, int(max_approach_jumps))
    if npc_only:
        where.append("start_location_id < 1000000000000 AND end_location_id < 1000000000000")
    if max_volume_m3 > 0:
        where.append("COALESCE(volume, 0) <= ?")
        params.append(float(max_volume_m3))
    if max_collateral_isk > 0:
        where.append("COALESCE(collateral, 0) <= ?")
        params.append(float(max_collateral_isk))
    if min_reward_isk > 0:
        where.append("COALESCE(reward, 0) >= ?")
        params.append(float(min_reward_isk))

    sql = (
        "SELECT contract_id, region_id, title, reward, collateral, volume, days_to_complete, "
        "date_issued, date_expired, start_location_id, end_location_id, issuer_id, fetch_time "
        "FROM public_contracts WHERE " + " AND ".join(where) + " ORDER BY reward DESC LIMIT ?"
    )
    params.append(min(max(limit * 4, 2000), 10000))
    return sql, tuple(params)


def _append_nearby_region_filter(where: list[str], params: list[Any], start_sys: int, max_jumps: int) -> None:
    try:
        radius = min(30, max_jumps)
        near_sys: set[int] = {start_sys}
        frontier: set[int] = {start_sys}
        from services.market.logistics_routing import _load_gate_graph

        graph, _sec = _load_gate_graph()
        for _ in range(radius):
            nxt: set[int] = set()
            for u in frontier:
                for v in graph.get(u, ()):
                    if v not in near_sys:
                        near_sys.add(v)
                        nxt.add(v)
            if not nxt:
                break
            frontier = nxt
        if near_sys and len(near_sys) <= 1500:
            nph = ",".join("?" for _ in near_sys)
            near_regions = [
                int(row[0])
                for row in get_db().query_all(
                    "ref",
                    f"SELECT DISTINCT region_id FROM solar_system WHERE solar_system_id IN ({nph}) AND region_id IS NOT NULL",
                    tuple(sorted(near_sys)),
                )
            ]
            if near_regions:
                rph = ",".join("?" for _ in near_regions)
                where.append(f"region_id IN ({rph})")
                params.extend(near_regions)
    except Exception:
        log.debug("跳数邻域预筛失败，回退全宇宙扫描", exc_info=True)


def load_struct_sys_meta(struct_cache: dict[int, dict[str, Any]]) -> dict[int, tuple[str, float]]:
    """批量加载玩家建筑所在星系名称与安等。"""
    if not struct_cache:
        return {}
    struct_sys_ids = sorted(
        {int(sc.get("solar_system_id") or 0) for sc in struct_cache.values() if int(sc.get("solar_system_id") or 0) > 0}
    )
    if not struct_sys_ids:
        return {}
    sys_rows = get_db().query_by_ids(
        "ref",
        "SELECT solar_system_id, solar_system_name, security "
        "FROM solar_system WHERE solar_system_id IN ({placeholders})",
        struct_sys_ids,
    )
    return {
        int(sr["solar_system_id"]): (str(sr["solar_system_name"] or ""), float(sr["security"] or 0.0))
        for sr in sys_rows
    }


def filter_and_tag_candidates(
    rows: list[Any],
    scan_params: CourierScanParams,
    station_meta: dict[int, tuple[str, int, str, float]],
    struct_cache: dict[int, dict[str, Any]],
    struct_sys_meta: dict[int, tuple[str, float]],
    *,
    is_player_structure_fn: Any,
    highsec_min_security: float,
) -> tuple[list[tuple[Any, ...]], list[tuple[int, int]]]:
    """过滤候选合同、标注玩家建筑风险标签并收集去重星系对。"""
    candidates: list[tuple[Any, ...]] = []
    pair_order: list[tuple[int, int]] = []
    pair_seen: set[tuple[int, int]] = set()
    dir_norm = str(scan_params.direction or "all").strip().lower()

    for r in rows:
        sl = int(r["start_location_id"] or 0)
        el = int(r["end_location_id"] or 0)
        s_is_struct = is_player_structure_fn(sl)
        e_is_struct = is_player_structure_fn(el)
        if scan_params.npc_only and (s_is_struct or e_is_struct):
            continue

        s_name, s_sys, s_sys_name, s_sec = station_meta.get(sl, ("", 0, "", 0.0))
        e_name, e_sys, e_sys_name, e_sec = station_meta.get(el, ("", 0, "", 0.0))
        risk_flags: list[str] = []

        if s_is_struct:
            sc = struct_cache.get(sl)
            s_name = (sc or {}).get("name") or f"Structure #{sl}"
            s_sys = int((sc or {}).get("solar_system_id") or 0)
            if s_sys and s_sys in struct_sys_meta:
                s_sys_name, s_sec = struct_sys_meta[s_sys]
            risk_flags.append(
                "structure_private_403" if (sc and sc["access_status"] == "private_403") else "structure_origin_warning"
            )
        if e_is_struct:
            ec = struct_cache.get(el)
            e_name = (ec or {}).get("name") or f"Structure #{el}"
            e_sys = int((ec or {}).get("solar_system_id") or 0)
            if e_sys and e_sys in struct_sys_meta:
                e_sys_name, e_sec = struct_sys_meta[e_sys]
            risk_flags.append(
                "structure_private_403" if (ec and ec["access_status"] == "private_403") else "structure_dest_warning"
            )

        if scan_params.kw:
            hay = f"{s_name} {e_name} {s_sys_name} {e_sys_name} {r['title'] or ''} {r['contract_id']}".lower()
            if scan_params.kw not in hay:
                continue
        if scan_params.start_sys > 0:
            if dir_norm == "outbound" and s_sys != scan_params.start_sys:
                continue
            if dir_norm == "inbound" and e_sys != scan_params.start_sys:
                continue
        if (
            scan_params.eff_highsec
            and s_sys
            and e_sys
            and (s_sec < highsec_min_security or e_sec < highsec_min_security)
        ):
            continue

        if s_sys and e_sys:
            jk = (s_sys, e_sys)
            if jk not in pair_seen and len(pair_order) < 2500:
                pair_seen.add(jk)
                pair_order.append(jk)
        candidates.append(
            (
                r,
                sl,
                el,
                s_is_struct,
                e_is_struct,
                s_name,
                s_sys,
                s_sys_name,
                s_sec,
                e_name,
                e_sys,
                e_sys_name,
                e_sec,
                risk_flags,
            )
        )
    return candidates, pair_order


def sort_courier_items(out: list[dict[str, Any]], sort_by: str) -> list[dict[str, Any]]:
    """按指定排序字段排序快递合同结果。"""
    sort_key = sort_by if sort_by in _VALID_SORT_KEYS else "isk_per_jump"
    if sort_key in ("jumps", "approach_jumps", "detour_jumps"):
        out.sort(key=lambda x: int(x[sort_key]) if x.get(sort_key) is not None else 99999)
    else:
        out.sort(key=lambda x: float(x.get(sort_key) or 0.0), reverse=True)
    return out
