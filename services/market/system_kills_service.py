"""ESI 星系击毁雷达服务 — 缓存 /universe/system_kills/（1 小时 TTL），供避险路由使用。"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime

from core.logger import log
from services.esi.client import APIClient
from services.esi.esi_oauth_service import ESI_BASE
from services.infra.database_manager import get_db

_CACHE_TTL_S = 3600.0
_CACHE_LOCK = threading.Lock()
_KILL_MAP_MEM: dict[int, tuple[int, int]] = {}
_KILL_MAP_TS: float = 0.0

SYSTEM_KILLS_DDL = """
    CREATE TABLE IF NOT EXISTS system_kills_cache (
        system_id INTEGER PRIMARY KEY,
        ship_kills INTEGER NOT NULL DEFAULT 0,
        pod_kills INTEGER NOT NULL DEFAULT 0,
        npc_kills INTEGER NOT NULL DEFAULT 0,
        fetched_at TEXT NOT NULL
    )
"""


def _ensure_table() -> None:
    with get_db().connect("mkt") as conn:
        conn.execute(SYSTEM_KILLS_DDL)


def _load_from_db() -> tuple[dict[int, tuple[int, int]], str]:
    _ensure_table()
    rows = get_db().query_all(
        "mkt",
        "SELECT system_id, ship_kills, pod_kills, fetched_at FROM system_kills_cache",
    )
    out: dict[int, tuple[int, int]] = {}
    latest = ""
    for r in rows:
        out[int(r["system_id"])] = (int(r["ship_kills"] or 0), int(r["pod_kills"] or 0))
        ts = str(r["fetched_at"] or "")
        if ts > latest:
            latest = ts
    return out, latest


def _db_fetched_age_seconds(latest_iso: str) -> float | None:
    if not latest_iso:
        return None
    try:
        dt = datetime.fromisoformat(latest_iso.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return max(0.0, (datetime.now(UTC) - dt).total_seconds())
    except ValueError:
        return None


def get_system_kill_map() -> dict[int, tuple[int, int]]:
    """同步读取内存或 SQLite 缓存中的星系近 1 小时击毁映射 `{system_id: (ship_kills, pod_kills)}`。"""
    global _KILL_MAP_MEM, _KILL_MAP_TS
    now = time.monotonic()
    with _CACHE_LOCK:
        if _KILL_MAP_MEM and now - _KILL_MAP_TS < _CACHE_TTL_S:
            return dict(_KILL_MAP_MEM)
    data, latest = _load_from_db()
    age_s = _db_fetched_age_seconds(latest)
    with _CACHE_LOCK:
        if data:
            _KILL_MAP_MEM = data
            # 仅当 DB 抓取时间仍在 TTL 内时按真实剩余寿命回填缓存时间戳，避免陈旧 DB 被标记为全新
            _KILL_MAP_TS = (now - age_s) if (age_s is not None and age_s < _CACHE_TTL_S) else 0.0
        return dict(_KILL_MAP_MEM)


async def refresh_system_kills(force: bool = False) -> dict[int, tuple[int, int]]:
    """异步刷新 ESI `/universe/system_kills/`（无需鉴权），写入 `market.db.system_kills_cache`。"""
    global _KILL_MAP_MEM, _KILL_MAP_TS
    now = time.monotonic()
    if not force:
        with _CACHE_LOCK:
            if _KILL_MAP_MEM and now - _KILL_MAP_TS < _CACHE_TTL_S:
                return dict(_KILL_MAP_MEM)

    url = f"{ESI_BASE}/universe/system_kills/"
    try:
        async with APIClient(timeout=20) as client:
            payload = await client.fetch_raw(url)
    except Exception:
        log.warning("刷新 ESI 星系击毁数据失败，保留现有缓存", exc_info=True)
        return get_system_kill_map()

    if not isinstance(payload, list):
        return get_system_kill_map()

    fetched_at = datetime.now(UTC).isoformat(timespec="seconds")
    records: list[tuple[int, int, int, int, str]] = []
    new_map: dict[int, tuple[int, int]] = {}
    for row in payload:
        if not isinstance(row, dict):
            continue
        sys_id = int(row.get("system_id") or 0)
        if sys_id <= 0:
            continue
        ships = int(row.get("ship_kills") or 0)
        pods = int(row.get("pod_kills") or 0)
        npcs = int(row.get("npc_kills") or 0)
        records.append((sys_id, ships, pods, npcs, fetched_at))
        if ships or pods:
            new_map[sys_id] = (ships, pods)

    try:
        _ensure_table()
        with get_db().connect("mkt") as conn:
            conn.execute("DELETE FROM system_kills_cache")
            conn.executemany(
                "INSERT OR REPLACE INTO system_kills_cache "
                "(system_id, ship_kills, pod_kills, npc_kills, fetched_at) VALUES (?, ?, ?, ?, ?)",
                records,
            )
    except Exception:
        log.warning("写入 system_kills_cache 失败", exc_info=True)

    with _CACHE_LOCK:
        _KILL_MAP_MEM = new_map
        _KILL_MAP_TS = time.monotonic()
    return dict(new_map)
