"""AI 简报本地市场快照采集与 60 秒 TTL 缓存。"""

from __future__ import annotations

import copy
import threading
import time
from typing import Any

from core.constants import TRADE_HUB_IDS
from services.ai.ai_brief_service.snapshot_collectors import (
    build_candidates_pool,
    collect_alerts_section,
    collect_inventory_section,
    collect_market_section,
    collect_watchlist_section,
)

_BRIEF_SNAPSHOT_CACHE: dict[tuple[str, int, int], tuple[float, dict[str, Any]]] = {}
_BRIEF_SNAPSHOT_LOCK = threading.Lock()
_BRIEF_SNAPSHOT_TTL_SEC = 60.0


def _collect_market_brief_snapshot(scope: str = "all") -> dict[str, Any]:
    """收集用于 AI 投资研判的有界只读本地快照（按 scope 差异化注入，绝不联网，60s TTL 缓存）。"""
    sc = str(scope or "market").strip().lower() or "market"
    region_id = int(TRADE_HUB_IDS.get("Jita", 10000002))
    cache_gen = 0
    try:
        from services.esi import data_sync_service

        if hasattr(data_sync_service, "get_cache_generation"):
            cache_gen = int(data_sync_service.get_cache_generation() or 0)
    except Exception:
        cache_gen = 0

    cache_key = (sc, region_id, cache_gen)
    now_mono = time.monotonic()
    with _BRIEF_SNAPSHOT_LOCK:
        cached_entry = _BRIEF_SNAPSHOT_CACHE.get(cache_key)
        if cached_entry is not None and (now_mono - cached_entry[0]) < _BRIEF_SNAPSHOT_TTL_SEC:
            return copy.deepcopy(cached_entry[1])

    snap: dict[str, Any] = {"scope": sc, "region_id": region_id}
    if sc in ("market", "all"):
        snap.update(collect_market_section(region_id))
    if sc in ("watchlist", "all"):
        snap["watchlist"] = collect_watchlist_section()
    if sc in ("inventory", "all"):
        snap.update(collect_inventory_section(region_id))
    if sc in ("inventory", "watchlist", "all"):
        snap["alerts"] = collect_alerts_section(region_id)

    snap["candidates"] = build_candidates_pool(snap, region_id)
    with _BRIEF_SNAPSHOT_LOCK:
        expired = [k for k, (ts, _) in _BRIEF_SNAPSHOT_CACHE.items() if (now_mono - ts) >= _BRIEF_SNAPSHOT_TTL_SEC]
        for k in expired:
            _BRIEF_SNAPSHOT_CACHE.pop(k, None)
        _BRIEF_SNAPSHOT_CACHE[cache_key] = (now_mono, copy.deepcopy(snap))
    return snap
