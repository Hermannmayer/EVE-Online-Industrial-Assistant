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
    EsiAuthRevoked,
    EsiScopeMissing,
    get_valid_access_token,
    list_token_rows,
)
from services.infra.database_manager import get_db
from services.market import logistics
from services.market.system_kills_service import get_system_kill_map

_STRUCTURE_403_TTL_S = 6 * 3600.0
_PUBLIC_STRUCTURE_TTL_S = 24 * 3600.0
_PUBLIC_STRUCTURES_CACHE: tuple[float, set[int]] = (0.0, set())

STRUCTURE_ACCESS_DDL = """
    CREATE TABLE IF NOT EXISTS structure_access_cache (
        structure_id INTEGER PRIMARY KEY,
        name TEXT,
        solar_system_id INTEGER,
        access_status TEXT NOT NULL,
        checked_at TEXT NOT NULL
    )
"""


def _ensure_tables() -> None:
    with get_db().connect("mkt") as conn:
        conn.execute(STRUCTURE_ACCESS_DDL)
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS public_contracts (
                contract_id INTEGER PRIMARY KEY,
                region_id INTEGER NOT NULL,
                type TEXT NOT NULL,
                title TEXT,
                price REAL DEFAULT 0,
                buyout REAL DEFAULT 0,
                reward REAL DEFAULT 0,
                collateral REAL DEFAULT 0,
                volume REAL DEFAULT 0,
                days_to_complete INTEGER DEFAULT 0,
                issuer_id INTEGER,
                issuer_corporation_id INTEGER,
                date_issued TEXT,
                date_expired TEXT,
                start_location_id INTEGER,
                end_location_id INTEGER,
                for_corporation INTEGER DEFAULT 0,
                fetch_time TEXT NOT NULL,
                items_fetched_at TEXT
            )
            """
        )


def _is_player_structure(location_id: int) -> bool:
    return int(location_id or 0) >= 1_000_000_000_000


async def _get_public_structure_ids(client: APIClient) -> set[int]:
    global _PUBLIC_STRUCTURES_CACHE
    ts, ids = _PUBLIC_STRUCTURES_CACHE
    if ids and time.monotonic() - ts < _PUBLIC_STRUCTURE_TTL_S:
        return ids
    try:
        raw = await client.fetch_raw(f"{ESI_BASE}/universe/structures/")
        if isinstance(raw, list):
            ids = {int(x) for x in raw if int(x) > 0}
            _PUBLIC_STRUCTURES_CACHE = (time.monotonic(), ids)
            return ids
    except Exception:
        log.warning("拉取 /universe/structures/ 公开建筑列表失败", exc_info=True)
    return ids


def _load_structure_cache() -> dict[int, dict[str, Any]]:
    _ensure_tables()
    rows = get_db().query_all(
        "mkt",
        "SELECT structure_id, name, solar_system_id, access_status, checked_at FROM structure_access_cache",
    )
    return {
        int(r["structure_id"]): {
            "name": str(r["name"] or ""),
            "solar_system_id": int(r["solar_system_id"] or 0),
            "access_status": str(r["access_status"] or ""),
            "checked_at": str(r["checked_at"] or ""),
        }
        for r in rows
    }


def _save_structure_cache_row(
    structure_id: int,
    name: str,
    solar_system_id: int,
    access_status: str,
) -> None:
    _ensure_tables()
    now_str = datetime.now(UTC).isoformat(timespec="seconds")
    with get_db().connect("mkt") as conn:
        conn.execute(
            "INSERT OR REPLACE INTO structure_access_cache "
            "(structure_id, name, solar_system_id, access_status, checked_at) VALUES (?, ?, ?, ?, ?)",
            (int(structure_id), name, int(solar_system_id), access_status, now_str),
        )


def _cache_fresh(checked_at: str, ttl_s: float) -> bool:
    if not checked_at:
        return False
    try:
        dt = datetime.fromisoformat(checked_at.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return (datetime.now(UTC) - dt).total_seconds() < ttl_s
    except ValueError:
        return False


async def resolve_structure_access(
    structure_id: int,
    character_id: int | None = None,
) -> dict[str, Any]:
    """解析单个玩家建筑访问状态，含 6h `403` 负缓存。"""
    sid = int(structure_id)
    cache = _load_structure_cache()
    existing = cache.get(sid)
    if existing:
        ttl = _STRUCTURE_403_TTL_S if existing["access_status"] == "private_403" else _PUBLIC_STRUCTURE_TTL_S
        if _cache_fresh(existing["checked_at"], ttl):
            return {"structure_id": sid, **existing}

    resolved_cid = int(character_id) if character_id else None
    if resolved_cid is None:
        tokens = list_token_rows()
        if tokens:
            resolved_cid = int(tokens[0]["character_id"])

    if resolved_cid is None:
        return {"structure_id": sid, "name": "", "solar_system_id": 0, "access_status": "unknown_no_auth"}

    try:
        access, _cid, _name = await get_valid_access_token(resolved_cid)
    except (EsiAuthRevoked, EsiScopeMissing):
        return {"structure_id": sid, "name": "", "solar_system_id": 0, "access_status": "unknown_no_auth"}

    url = f"{ESI_BASE}/universe/structures/{sid}/"
    async with APIClient(timeout=15) as client:
        assert client.session is not None
        try:
            async with client.session.get(url, headers={"Authorization": f"Bearer {access}"}) as resp:
                if resp.status == 403:
                    _save_structure_cache_row(sid, "", 0, "private_403")
                    return {"structure_id": sid, "name": "", "solar_system_id": 0, "access_status": "private_403"}
                if resp.status == 200:
                    data = await resp.json()
                    sname = str((data or {}).get("name") or "")
                    sys_id = int((data or {}).get("solar_system_id") or 0)
                    _save_structure_cache_row(sid, sname, sys_id, "accessible")
                    return {
                        "structure_id": sid,
                        "name": sname,
                        "solar_system_id": sys_id,
                        "access_status": "accessible",
                    }
        except Exception:
            log.warning("查询玩家建筑 %s 失败", sid, exc_info=True)
    return {"structure_id": sid, "name": "", "solar_system_id": 0, "access_status": "unknown"}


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
            pages = max(1, int(resp.headers.get("X-Pages") or "1"))
            p1 = await resp.json()
            if isinstance(p1, list):
                courier_rows.extend(c for c in p1 if isinstance(c, dict) and c.get("type") == "courier")

        async def _fetch_page(page: int) -> list[dict[str, Any]]:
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
                                    return [c for c in data if isinstance(c, dict) and c.get("type") == "courier"]
                                return []
                            if r.status in (429, 502, 503, 504):
                                await asyncio.sleep(1.5 * (attempt + 1))
                                continue
                            return []
                    except Exception:
                        await asyncio.sleep(1.0 * (attempt + 1))
                return []

        if pages > 1:
            extra_pages = await asyncio.gather(*(_fetch_page(p) for p in range(2, min(pages, 120) + 1)))
            for batch in extra_pages:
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
        conn.execute("DELETE FROM public_contracts WHERE region_id = ? AND type = 'courier'", (rid,))
        conn.executemany(
            "INSERT OR REPLACE INTO public_contracts ("
            "contract_id, region_id, type, title, price, buyout, reward, collateral, volume, "
            "days_to_complete, issuer_id, issuer_corporation_id, date_issued, date_expired, "
            "start_location_id, end_location_id, for_corporation, fetch_time, items_fetched_at"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            records,
        )
    return {"ok": True, "region_id": rid, "count": len(records), "pages": pages}


def _load_station_meta(station_ids: set[int]) -> dict[int, tuple[str, int, str, float]]:
    if not station_ids:
        return {}
    rows = get_db().query_by_ids(
        "ref",
        "SELECT st.station_id, st.station_name, st.solar_system_id, ss.solar_system_name, ss.security "
        "FROM station st LEFT JOIN solar_system ss ON ss.solar_system_id = st.solar_system_id "
        "WHERE st.station_id IN ({placeholders})",
        sorted(station_ids),
    )
    return {
        int(r["station_id"]): (
            str(r["station_name"] or ""),
            int(r["solar_system_id"] or 0),
            str(r["solar_system_name"] or ""),
            float(r["security"] or 0.0),
        )
        for r in rows
    }


def scan_courier_contracts(
    *,
    region_id: int | None = None,
    npc_only: bool = True,
    highsec_only: bool = True,
    avoid_gank_systems: bool = True,
    avoid_systems: set[int] | None = None,
    max_volume_m3: float = 0.0,
    max_collateral_isk: float = 0.0,
    min_reward_isk: float = 0.0,
    min_isk_per_jump: float = 0.0,
    q: str = "",
    sort_by: str = "isk_per_jump",
    limit: int = 500,
) -> dict[str, Any]:
    """纯本地秒读公开快递合同快照（目标 10,000 条 `< 50ms`），附加避险跳数与建筑风险标签。"""
    t0 = time.perf_counter()
    _ensure_tables()
    now_iso = datetime.now(UTC).isoformat(timespec="seconds")

    where = ["type = 'courier'", "(date_expired IS NULL OR date_expired = '' OR date_expired > ?)"]
    params: list[Any] = [now_iso]
    if region_id and int(region_id) > 0:
        where.append("region_id = ?")
        params.append(int(region_id))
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
    kill_map = get_system_kill_map() if avoid_gank_systems else {}
    kw = q.strip().lower()

    out: list[dict[str, Any]] = []
    # 只对前 limit*2 行按需算星门跳数，避免 10,000 行全算 Dijkstra 拖慢首屏
    jump_cache: dict[tuple[int, int], dict[str, Any]] = {}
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
            if sc and sc["access_status"] == "private_403":
                risk_flags.append("structure_private_403")
            else:
                risk_flags.append("structure_origin_warning")
        if e_is_struct:
            ec = struct_cache.get(el)
            e_name = (ec or {}).get("name") or f"Structure #{el}"
            e_sys = int((ec or {}).get("solar_system_id") or 0)
            if ec and ec["access_status"] == "private_403":
                risk_flags.append("structure_private_403")
            else:
                risk_flags.append("structure_dest_warning")

        if kw:
            hay = f"{s_name} {e_name} {s_sys_name} {e_sys_name} {r['title'] or ''} {r['contract_id']}".lower()
            if kw not in hay:
                continue

        if (
            highsec_only
            and s_sys
            and e_sys
            and (s_sec < logistics.HIGHSEC_MIN_SECURITY or e_sec < logistics.HIGHSEC_MIN_SECURITY)
        ):
            continue

        jumps: int | None = None
        high_risk: list[dict[str, Any]] = []
        if s_sys and e_sys:
            jk = (s_sys, e_sys)
            rinfo = jump_cache.get(jk)
            if rinfo is None:
                if len(jump_cache) < 2500:
                    rinfo = logistics.compute_safe_route(
                        s_sys,
                        e_sys,
                        highsec_only=highsec_only,
                        avoid_systems=avoid_systems,
                        gank_kill_threshold=5 if avoid_gank_systems else 0,
                        kill_map=kill_map,
                    )
                    jump_cache[jk] = rinfo
            if rinfo is not None:
                jumps = rinfo["jumps"]
                high_risk = rinfo["high_risk_systems"]
                if highsec_only and jumps is None:
                    continue

        reward = float(r["reward"] or 0.0)
        collateral = float(r["collateral"] or 0.0)
        volume = float(r["volume"] or 0.0)
        isk_per_jump = round(reward / max(1, jumps), 0) if jumps is not None else 0.0
        isk_per_m3_jump = round(reward / max(0.01, volume * max(1, jumps)), 2) if jumps is not None else 0.0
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
                "isk_per_jump": isk_per_jump,
                "isk_per_m3_jump": isk_per_m3_jump,
                "high_risk_systems": high_risk,
                "risk_flags": risk_flags,
            }
        )

    sort_key = (
        sort_by
        if sort_by in {"isk_per_jump", "reward", "isk_per_m3_jump", "jumps", "volume", "collateral"}
        else "isk_per_jump"
    )
    if sort_key == "jumps":
        out.sort(key=lambda x: int(x["jumps"]) if x["jumps"] is not None else 99999)
    else:
        out.sort(key=lambda x: float(x.get(sort_key) or 0.0), reverse=True)

    return {
        "total_matched": len(out),
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        "items": out[:limit],
        "cutoff_date": (datetime.now(UTC) - timedelta(days=1)).isoformat(timespec="seconds"),
    }
