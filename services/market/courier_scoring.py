"""快递合同扫描的玩家建筑访问权限缓存、建表与空间站元数据辅助模块。"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime
from typing import Any

from core.cache_generation import register_cache_invalidator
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

_STRUCTURE_403_TTL_S = 6 * 3600.0
_PUBLIC_STRUCTURE_TTL_S = 24 * 3600.0
_PUBLIC_STRUCTURES_LOCK = threading.Lock()
_PUBLIC_STRUCTURES_CACHE: tuple[float, set[int]] = (0.0, set())


def invalidate_public_structures_cache(*_args: Any, **_kwargs: Any) -> None:
    """清空公开玩家建筑 ID 集合缓存。"""
    global _PUBLIC_STRUCTURES_CACHE
    with _PUBLIC_STRUCTURES_LOCK:
        _PUBLIC_STRUCTURES_CACHE = (0.0, set())


register_cache_invalidator(invalidate_public_structures_cache)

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
    """确保 market.db 中存在公开合同表与玩家建筑访问缓存表。"""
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
    """判断给定位置 ID 是否为玩家自建建筑（>= 1e12）。"""
    return int(location_id or 0) >= 1_000_000_000_000


async def _get_public_structure_ids(client: APIClient) -> set[int]:
    """拉取并缓存公开玩家建筑 ID 集合（24h TTL）。"""
    global _PUBLIC_STRUCTURES_CACHE
    with _PUBLIC_STRUCTURES_LOCK:
        ts, ids = _PUBLIC_STRUCTURES_CACHE
        if ids and time.monotonic() - ts < _PUBLIC_STRUCTURE_TTL_S:
            return set(ids)
    try:
        raw = await client.fetch_raw(f"{ESI_BASE}/universe/structures/")
        if isinstance(raw, list):
            fresh = {int(x) for x in raw if int(x) > 0}
            with _PUBLIC_STRUCTURES_LOCK:
                _PUBLIC_STRUCTURES_CACHE = (time.monotonic(), fresh)
            return set(fresh)
    except Exception:
        log.warning("拉取 /universe/structures/ 公开建筑列表失败", exc_info=True)
    return set(ids)


def _load_structure_cache() -> dict[int, dict[str, Any]]:
    """读取本地玩家建筑访问权限缓存。"""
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
    """持久化单条玩家建筑访问状态记录。"""
    _ensure_tables()
    now_str = datetime.now(UTC).isoformat(timespec="seconds")
    with get_db().connect("mkt") as conn:
        conn.execute(
            "INSERT OR REPLACE INTO structure_access_cache "
            "(structure_id, name, solar_system_id, access_status, checked_at) VALUES (?, ?, ?, ?, ?)",
            (int(structure_id), name, int(solar_system_id), access_status, now_str),
        )


def _cache_fresh(checked_at: str, ttl_s: float) -> bool:
    """判断 ISO 时间戳是否在 TTL 有效期内。"""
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


def _load_station_meta(station_ids: set[int]) -> dict[int, tuple[str, int, str, float]]:
    """批量加载 NPC 空间站的名称、星系 ID、星系名与安等。"""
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
