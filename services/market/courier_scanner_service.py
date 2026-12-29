"""公开快递合同后台异步同步、玩家建筑 403 负缓存与秒读本地扫描服务。"""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime, timedelta
from typing import Any

from core.logger import log
from services.esi.client import APIClient
from services.esi.esi_oauth_service import (
    ESI_BASE,
)
from services.infra.database_manager import get_db
from services.market import logistics
from services.market.courier_scoring import (
    _PUBLIC_STRUCTURE_TTL_S,
    _STRUCTURE_403_TTL_S,
    STRUCTURE_ACCESS_DDL,
    _cache_fresh,
    _ensure_tables,
    _get_public_structure_ids,
    _is_player_structure,
    _load_station_meta,
    _load_structure_cache,
    _save_structure_cache_row,
    resolve_structure_access,
)
from services.market.system_kills_service import get_system_kill_map


async def sync_region_courier_contracts(region_id: int) -> dict[str, Any]:
    """后台异步翻页拉取指定星域公开快递合同（`Semaphore(5)` + `X-ESI-Error-Limit-Remain`）。"""
    _ensure_tables()
    rid = int(region_id)
    now_str = datetime.now(UTC).isoformat(timespec="seconds")
    url = f"{ESI_BASE}/contracts/public/{rid}/"
    courier_rows: list[dict[str, Any]] = []
    sem = asyncio.Semaphore(5)

    async with APIClient(timeout=20) as client:
        assert client.session is not None
        async with client.session.get(url, params={"page": "1"}) as resp:
            if resp.status != 200:
                log.warning("拉取公开合同第 1 页失败 region=%s status=%s", rid, resp.status)
                return {"ok": False, "region_id": rid, "count": 0, "status": resp.status}
            try:
                pages = max(1, int(resp.headers.get("X-Pages") or "1"))
            except (TypeError, ValueError):
                pages = 1
            p1 = await resp.json()
            if isinstance(p1, list):
                courier_rows.extend(c for c in p1 if isinstance(c, dict) and c.get("type") == "courier")

        async def _fetch_page(page: int) -> tuple[bool, list[dict[str, Any]]]:
            async with sem:
                assert client.session is not None
                for attempt in range(3):
                    try:
                        async with client.session.get(url, params={"page": str(page)}) as r:
                            err_rem = r.headers.get("X-ESI-Error-Limit-Remain")
                            if err_rem and err_rem.isdigit() and int(err_rem) < 15:
                                await asyncio.sleep(2.0)
                            if r.status == 200:
                                data = await r.json()
                                if isinstance(data, list):
                                    return True, [c for c in data if isinstance(c, dict) and c.get("type") == "courier"]
                                return True, []
                            if r.status in (429, 502, 503, 504):
                                await asyncio.sleep(1.5 * (attempt + 1))
                                continue
                            log.warning("拉取公开合同页失败 region=%s page=%s status=%s", rid, page, r.status)
                            return False, []
                    except Exception:
                        await asyncio.sleep(1.0 * (attempt + 1))
                log.warning("拉取公开合同页重试耗尽 region=%s page=%s", rid, page)
                return False, []

        complete = True
        max_pages = 120
        truncated = pages > max_pages
        if truncated:
            complete = False
            log.warning("公开合同页数超过上限 region=%s pages=%s limit=%s，跳过旧记录清理", rid, pages, max_pages)

        if pages > 1:
            extra_pages = await asyncio.gather(*(_fetch_page(p) for p in range(2, min(pages, max_pages) + 1)))
            for page_ok, batch in extra_pages:
                if not page_ok:
                    complete = False
                courier_rows.extend(batch)

    records = [
        (
            int(c["contract_id"]),
            rid,
            "courier",
            str(c.get("title") or ""),
            float(c.get("price") or 0.0),
            float(c.get("buyout") or 0.0),
            float(c.get("reward") or 0.0),
            float(c.get("collateral") or 0.0),
            float(c.get("volume") or 0.0),
            int(c.get("days_to_complete") or 0),
            int(c.get("issuer_id") or 0),
            int(c.get("issuer_corporation_id") or 0),
            str(c.get("date_issued") or ""),
            str(c.get("date_expired") or ""),
            int(c.get("start_location_id") or 0),
            int(c.get("end_location_id") or 0),
            1 if c.get("for_corporation") else 0,
            now_str,
            None,
        )
        for c in courier_rows
        if c.get("contract_id")
    ]

    with get_db().connect("mkt") as conn:
        if complete:
            conn.execute("DELETE FROM public_contracts WHERE region_id = ? AND type = 'courier'", (rid,))
        conn.executemany(
            "INSERT OR REPLACE INTO public_contracts ("
            "contract_id, region_id, type, title, price, buyout, reward, collateral, volume, "
            "days_to_complete, issuer_id, issuer_corporation_id, date_issued, date_expired, "
            "start_location_id, end_location_id, for_corporation, fetch_time, items_fetched_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            records,
        )
    return {
        "ok": True,
        "region_id": rid,
        "count": len(records),
        "pages": pages,
        "complete": complete,
        "truncated": truncated,
    }


def scan_courier_contracts(
    *,
    region_id: int | None = None,
    region_ids: list[int] | None = None,
    npc_only: bool = True,
    highsec_only: bool = True,
    avoid_gank_systems: bool = True,
    avoid_systems: set[int] | None = None,
    route_mode: str | None = None,
    safe_whitelist: set[int] | None = None,
    shortcut_max_kills: int = 1,
    start_system_id: int = 0,
    dest_system_id: int = 0,
    max_detour_jumps: int = 3,
    max_approach_jumps: int | None = None,
    min_hours_left: float | None = None,
    corridor_only: bool = False,
    direction: str = "all",
    max_volume_m3: float = 0.0,
    max_collateral_isk: float = 0.0,
    min_reward_isk: float = 0.0,
    min_isk_per_jump: float = 0.0,
    q: str = "",
    sort_by: str = "isk_per_jump",
    limit: int = 500,
) -> dict[str, Any]:
    """纯本地秒读公开快递合同快照（目标 10,000 条 `< 50ms`），附加三档路由避险跳数、离我跳数、沿途绕路与建筑风险标签。"""
    t0 = time.perf_counter()
    _ensure_tables()
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")

    effective_mode = (
        str(route_mode).strip().lower()
        if route_mode and str(route_mode).strip().lower() in ("highsec", "safe_shortcut", "shortest")
        else ("highsec" if highsec_only else "shortest")
    )
    eff_highsec = effective_mode == "highsec"
    whitelist = {int(x) for x in (safe_whitelist or set())}
    start_sys = int(start_system_id or 0)
    dest_sys = int(dest_system_id or 0)
    detour_limit = max(0, int(max_detour_jumps if max_detour_jumps is not None else 3))
    sc_max_kills = max(0, int(shortcut_max_kills))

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
        try:
            radius = min(30, int(max_approach_jumps))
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
    rows = get_db().query_all("mkt", sql, tuple(params))

    npc_ids: set[int] = set()
    for r in rows:
        sl = int(r["start_location_id"] or 0)
        el = int(r["end_location_id"] or 0)
        if 0 < sl < 1_000_000_000_000:
            npc_ids.add(sl)
        if 0 < el < 1_000_000_000_000:
            npc_ids.add(el)

    station_meta = _load_station_meta(npc_ids)
    struct_cache = {} if npc_only else _load_structure_cache()
    struct_sys_meta: dict[int, tuple[str, float]] = {}
    if not npc_only and struct_cache:
        struct_sys_ids = sorted(
            {
                int(sc.get("solar_system_id") or 0)
                for sc in struct_cache.values()
                if int(sc.get("solar_system_id") or 0) > 0
            }
        )
        if struct_sys_ids:
            sys_rows = get_db().query_by_ids(
                "ref",
                "SELECT solar_system_id, solar_system_name, security "
                "FROM solar_system WHERE solar_system_id IN ({placeholders})",
                struct_sys_ids,
            )
            struct_sys_meta = {
                int(sr["solar_system_id"]): (str(sr["solar_system_name"] or ""), float(sr["security"] or 0.0))
                for sr in sys_rows
            }
    kill_map = get_system_kill_map() if (avoid_gank_systems or effective_mode in ("highsec", "safe_shortcut")) else {}
    kw = q.strip().lower()

    out: list[dict[str, Any]] = []
    # 只对前 limit*2 行按需算星门跳数，避免 10,000 行全算 Dijkstra 拖慢首屏
    jump_cache: dict[tuple[int, int], dict[str, Any]] = {}
    hs_jump_cache: dict[tuple[int, int], int | None] = {}
    _route_dist_cache: dict[tuple[int, int], int | None] = {}

    def _get_route_dist(src: int, dst: int) -> int | None:
        if not src or not dst:
            return None
        if src == dst:
            return 0
        key = (src, dst)
        if key not in _route_dist_cache:
            if len(_route_dist_cache) >= 3500:
                return None
            _route_dist_cache[key] = logistics.compute_safe_route(
                src,
                dst,
                highsec_only=eff_highsec,
                avoid_systems=avoid_systems,
                gank_kill_threshold=5 if avoid_gank_systems else 0,
                kill_map=kill_map,
                route_mode=effective_mode,
                safe_whitelist=whitelist,
                shortcut_max_kills=sc_max_kills,
            )["jumps"]
        return _route_dist_cache.get(key)

    corridor: dict[str, Any] | None = None
    corridor_base_jumps: int | None = None
    if start_sys > 0 and dest_sys > 0:
        base_route = logistics.compute_safe_route(
            start_sys,
            dest_sys,
            highsec_only=eff_highsec,
            avoid_systems=avoid_systems,
            gank_kill_threshold=5 if avoid_gank_systems else 0,
            kill_map=kill_map,
            route_mode=effective_mode,
            safe_whitelist=whitelist,
            shortcut_max_kills=sc_max_kills,
        )
        corridor_base_jumps = base_route["jumps"]
        _route_dist_cache[(start_sys, dest_sys)] = corridor_base_jumps
        hs_base_jumps: int | None = None
        if effective_mode == "highsec":
            hs_base_jumps = corridor_base_jumps
        elif effective_mode == "safe_shortcut" and corridor_base_jumps is not None:
            hs_base_jumps = logistics.compute_safe_route(
                start_sys,
                dest_sys,
                route_mode="highsec",
                avoid_systems=avoid_systems,
                gank_kill_threshold=5 if avoid_gank_systems else 0,
                kill_map=kill_map,
            )["jumps"]
        corridor = {
            "start_system_id": start_sys,
            "dest_system_id": dest_sys,
            "start_system_name": logistics.get_system_name(start_sys),
            "dest_system_name": logistics.get_system_name(dest_sys),
            "base_jumps": corridor_base_jumps,
            "highsec_base_jumps": hs_base_jumps,
            "lowsec_systems": base_route.get("lowsec_systems") or [],
        }

    candidates: list[tuple[Any, int, int, bool, bool, str, int, str, float, str, int, str, float, list[str]]] = []
    pair_order: list[tuple[int, int]] = []
    pair_seen: set[tuple[int, int]] = set()
    for r in rows:
        sl = int(r["start_location_id"] or 0)
        el = int(r["end_location_id"] or 0)
        s_is_struct = _is_player_structure(sl)
        e_is_struct = _is_player_structure(el)
        if npc_only and (s_is_struct or e_is_struct):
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
            if sc and sc["access_status"] == "private_403":
                risk_flags.append("structure_private_403")
            else:
                risk_flags.append("structure_origin_warning")
        if e_is_struct:
            ec = struct_cache.get(el)
            e_name = (ec or {}).get("name") or f"Structure #{el}"
            e_sys = int((ec or {}).get("solar_system_id") or 0)
            if e_sys and e_sys in struct_sys_meta:
                e_sys_name, e_sec = struct_sys_meta[e_sys]
            if ec and ec["access_status"] == "private_403":
                risk_flags.append("structure_private_403")
            else:
                risk_flags.append("structure_dest_warning")

        if kw:
            hay = f"{s_name} {e_name} {s_sys_name} {e_sys_name} {r['title'] or ''} {r['contract_id']}".lower()
            if kw not in hay:
                continue

        dir_norm = str(direction or "all").strip().lower()
        if start_sys > 0:
            if dir_norm == "outbound" and s_sys != start_sys:
                continue
            if dir_norm == "inbound" and e_sys != start_sys:
                continue

        if (
            eff_highsec
            and s_sys
            and e_sys
            and (s_sec < logistics.HIGHSEC_MIN_SECURITY or e_sec < logistics.HIGHSEC_MIN_SECURITY)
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

    gank_thr = 5 if avoid_gank_systems else 0
    if pair_order:
        jump_cache.update(
            logistics.compute_safe_routes_batch(
                pair_order,
                highsec_only=eff_highsec,
                avoid_systems=avoid_systems,
                gank_kill_threshold=gank_thr,
                kill_map=kill_map,
                route_mode=effective_mode,
                safe_whitelist=whitelist,
                shortcut_max_kills=sc_max_kills,
            )
        )
        if effective_mode == "safe_shortcut":
            hs_pairs = [jk for jk in pair_order if (jump_cache.get(jk) or {}).get("jumps") is not None]
            if hs_pairs:
                hs_res = logistics.compute_safe_routes_batch(
                    hs_pairs,
                    route_mode="highsec",
                    avoid_systems=avoid_systems,
                    gank_kill_threshold=gank_thr,
                    kill_map=kill_map,
                )
                for jk, info in hs_res.items():
                    hs_jump_cache[jk] = info["jumps"]

    if start_sys > 0 or (corridor is not None and corridor_base_jumps is not None):
        aux_pairs: list[tuple[int, int]] = []
        aux_seen = set(_route_dist_cache.keys())
        budget = 3500 - len(_route_dist_cache)
        for _r, _sl, _el, _ss, _es, _sn, s_sys, _ssn, _ssec, _en, e_sys, _esn, _esec, _rf in candidates:
            if budget <= 0:
                break
            if start_sys > 0 and s_sys > 0 and start_sys != s_sys:
                ak = (start_sys, s_sys)
                if ak not in aux_seen:
                    aux_seen.add(ak)
                    aux_pairs.append(ak)
                    budget -= 1
            if (
                budget > 0
                and corridor is not None
                and corridor_base_jumps is not None
                and s_sys > 0
                and e_sys > 0
                and (jump_cache.get((s_sys, e_sys)) or {}).get("jumps") is not None
                and e_sys != dest_sys
            ):
                tk = (e_sys, dest_sys)
                if tk not in aux_seen:
                    aux_seen.add(tk)
                    aux_pairs.append(tk)
                    budget -= 1
        if aux_pairs:
            aux_res = logistics.compute_safe_routes_batch(
                aux_pairs,
                highsec_only=eff_highsec,
                avoid_systems=avoid_systems,
                gank_kill_threshold=gank_thr,
                kill_map=kill_map,
                route_mode=effective_mode,
                safe_whitelist=whitelist,
                shortcut_max_kills=sc_max_kills,
            )
            for ak, info in aux_res.items():
                _route_dist_cache[ak] = info["jumps"]

    for (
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
    ) in candidates:
        jumps: int | None = None
        high_risk: list[dict[str, Any]] = []
        lowsec_systems: list[dict[str, Any]] = []
        highsec_jumps: int | None = None
        shortcut_saved_jumps: int | None = None
        approach_jumps: int | None = None

        if s_sys and e_sys:
            jk = (s_sys, e_sys)
            rinfo = jump_cache.get(jk)
            if rinfo is None:
                if len(jump_cache) < 2500:
                    rinfo = logistics.compute_safe_route(
                        s_sys,
                        e_sys,
                        highsec_only=eff_highsec,
                        avoid_systems=avoid_systems,
                        gank_kill_threshold=5 if avoid_gank_systems else 0,
                        kill_map=kill_map,
                        route_mode=effective_mode,
                        safe_whitelist=whitelist,
                        shortcut_max_kills=sc_max_kills,
                    )
                    jump_cache[jk] = rinfo
            if rinfo is not None:
                jumps = rinfo["jumps"]
                high_risk = rinfo["high_risk_systems"]
                lowsec_systems = rinfo.get("lowsec_systems") or []
                if eff_highsec and jumps is None:
                    continue
                if effective_mode == "highsec":
                    highsec_jumps = jumps
                elif effective_mode == "safe_shortcut" and jumps is not None:
                    if jk not in hs_jump_cache:
                        if len(hs_jump_cache) < 2500:
                            hs_jump_cache[jk] = logistics.compute_safe_route(
                                s_sys,
                                e_sys,
                                route_mode="highsec",
                                avoid_systems=avoid_systems,
                                gank_kill_threshold=5 if avoid_gank_systems else 0,
                                kill_map=kill_map,
                            )["jumps"]
                    hs_j = hs_jump_cache.get(jk)
                    if hs_j is not None:
                        highsec_jumps = hs_j
                        shortcut_saved_jumps = max(0, hs_j - jumps)

        if start_sys > 0 and s_sys > 0:
            approach_jumps = _get_route_dist(start_sys, s_sys)
        if (
            max_approach_jumps is not None
            and int(max_approach_jumps) >= 0
            and start_sys > 0
            and (approach_jumps is None or approach_jumps > int(max_approach_jumps))
        ):
            continue

        via_jumps: int | None = None
        detour_jumps: int | None = None
        isk_per_detour_jump: float | None = None
        reward = float(r["reward"] or 0.0)
        if corridor is not None and corridor_base_jumps is not None and s_sys > 0 and e_sys > 0 and jumps is not None:
            tail_jumps = _get_route_dist(e_sys, dest_sys)
            if approach_jumps is not None and tail_jumps is not None:
                via_jumps = approach_jumps + jumps + tail_jumps
                detour_jumps = via_jumps - corridor_base_jumps
                isk_per_detour_jump = round(reward / max(1, max(0, detour_jumps)), 0)
        if corridor_only and corridor is not None and (detour_jumps is None or detour_jumps > detour_limit):
            continue

        collateral = float(r["collateral"] or 0.0)
        volume = float(r["volume"] or 0.0)
        isk_per_jump = round(reward / max(1, jumps), 0) if jumps is not None else 0.0
        total_j = (
            ((approach_jumps or 0) + jumps)
            if (jumps is not None and (start_sys <= 0 or approach_jumps is not None))
            else None
        )
        total_isk_per_jump = round(reward / max(1, total_j), 0) if total_j is not None else 0.0
        isk_per_m3_jump = round(reward / (volume * max(1, jumps)), 2) if (jumps is not None and volume > 0) else 0.0
        if min_isk_per_jump > 0 and isk_per_jump < min_isk_per_jump:
            continue

        out.append(
            {
                "contract_id": int(r["contract_id"]),
                "region_id": int(r["region_id"]),
                "title": str(r["title"] or ""),
                "reward": reward,
                "collateral": collateral,
                "volume": volume,
                "days_to_complete": int(r["days_to_complete"] or 0),
                "date_issued": str(r["date_issued"] or ""),
                "date_expired": str(r["date_expired"] or ""),
                "start_location_id": sl,
                "end_location_id": el,
                "start_name": s_name or str(sl),
                "end_name": e_name or str(el),
                "start_system_id": s_sys,
                "end_system_id": e_sys,
                "start_system_name": s_sys_name or logistics.get_system_name(s_sys) if s_sys else "",
                "end_system_name": e_sys_name or logistics.get_system_name(e_sys) if e_sys else "",
                "start_security": round(s_sec, 2),
                "end_security": round(e_sec, 2),
                "start_is_structure": s_is_struct,
                "end_is_structure": e_is_struct,
                "jumps": jumps,
                "approach_jumps": approach_jumps,
                "via_jumps": via_jumps,
                "detour_jumps": detour_jumps,
                "isk_per_detour_jump": isk_per_detour_jump,
                "highsec_jumps": highsec_jumps,
                "shortcut_saved_jumps": shortcut_saved_jumps,
                "isk_per_jump": isk_per_jump,
                "total_isk_per_jump": total_isk_per_jump,
                "isk_per_m3_jump": isk_per_m3_jump,
                "high_risk_systems": high_risk,
                "lowsec_systems": lowsec_systems,
                "risk_flags": risk_flags,
            }
        )

    valid_sorts = {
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
    sort_key = sort_by if sort_by in valid_sorts else "isk_per_jump"
    if sort_key in ("jumps", "approach_jumps", "detour_jumps"):
        out.sort(key=lambda x: int(x[sort_key]) if x.get(sort_key) is not None else 99999)
    else:
        out.sort(key=lambda x: float(x.get(sort_key) or 0.0), reverse=True)

    return {
        "total_matched": len(out),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "route_mode": effective_mode,
        "corridor": corridor,
        "items": out[:limit],
        "cutoff_date": (datetime.now(UTC) - timedelta(days=1)).isoformat(timespec="seconds"),
    }


__all__ = [
    "STRUCTURE_ACCESS_DDL",
    "_PUBLIC_STRUCTURE_TTL_S",
    "_STRUCTURE_403_TTL_S",
    "_cache_fresh",
    "_ensure_tables",
    "_get_public_structure_ids",
    "_is_player_structure",
    "_load_station_meta",
    "_load_structure_cache",
    "_save_structure_cache_row",
    "resolve_structure_access",
    "scan_courier_contracts",
    "sync_region_courier_contracts",
]
