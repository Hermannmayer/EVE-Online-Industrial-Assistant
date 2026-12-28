"""工业计划列表与甘特排期的事件驱动 + user.db 状态签名进程内缓存。"""

from __future__ import annotations

import copy
import os
import threading
from collections.abc import Callable
from typing import Any

from core.cache import TtlLRUCache
from core.logger import log
from core.paths import db_path
from services.infra.event_bus import (
    EVENT_CHAR_CONFIG_CHANGED,
    EVENT_HANGAR_CONFIG_CHANGED,
    EVENT_INVENTORY_CHANGED,
    EVENT_PLANS_CHANGED,
    EVENT_PRICES_UPDATED,
    get_event_bus,
)

_plans_cache = TtlLRUCache(max_size=64, ttl_seconds=60)
_gantt_cache = TtlLRUCache(max_size=4, ttl_seconds=30)
_wire_lock = threading.Lock()
_wired = False

_INVALIDATE_EVENTS = (
    EVENT_PLANS_CHANGED,
    EVENT_INVENTORY_CHANGED,
    EVENT_PRICES_UPDATED,
    EVENT_HANGAR_CONFIG_CHANGED,
    EVENT_CHAR_CONFIG_CHANGED,
)


def _user_db_sig() -> str:
    """读取当前 user.db 路径、文件状态与 production_plans 轻量内容签名，防直写 SQL 读到陈旧快照。"""
    target = db_path("user")
    parts = [str(target)]
    for candidate in (target, f"{target}-wal"):
        try:
            st = os.stat(candidate)
            parts.append(f"{st.st_mtime_ns}:{st.st_size}")
        except OSError:
            parts.append("0:0")
    try:
        from bootstrap.container import get_container

        row = get_container().db.query_one(
            "user",
            "SELECT COUNT(*), COALESCE(MAX(id), 0), "
            "TOTAL(COALESCE(margin, 0) + COALESCE(market_margin, 0) + COALESCE(runs, 0) + COALESCE(parallels, 0)), "
            "COALESCE(GROUP_CONCAT(status, ','), '') "
            "FROM production_plans",
        )
        if row is not None:
            parts.append(f"{row[0]}:{row[1]}:{round(float(row[2] or 0.0), 4)}:{hash(row[3])}")
    except Exception:
        log.debug("读取 production_plans 缓存签名失败，仅使用文件状态签名", exc_info=True)
    return "|".join(parts)


def invalidate_plan_view_cache(_payload: dict[str, Any] | None = None) -> None:
    """清空计划列表与甘特排期缓存，供领域事件与到期自动转 ready 路径调用。"""
    _plans_cache.invalidate()
    _gantt_cache.invalidate()


def ensure_plan_view_cache_wired() -> None:
    """幂等订阅相关领域事件，确保任一写路径变更后自动失效缓存。"""
    global _wired
    with _wire_lock:
        if _wired:
            return
        _wired = True
    bus = get_event_bus()
    for evt in _INVALIDATE_EVENTS:
        bus.subscribe(evt, invalidate_plan_view_cache)


def get_or_compute_plans(
    status: str,
    category: str,
    compute_fn: Callable[[], dict[str, Any]],
    *,
    expired_count: int = 0,
) -> dict[str, Any]:
    """按筛选条件与 user.db 签名读取或计算计划列表缓存；命中返回深拷贝避免调用方污染缓存。"""
    ensure_plan_view_cache_wired()
    if expired_count > 0:
        invalidate_plan_view_cache()
    key = f"{status}|{category}|{_user_db_sig()}"
    cached = _plans_cache.get(key)
    if isinstance(cached, dict):
        return copy.deepcopy(cached)
    result = compute_fn()
    _plans_cache.set(key, copy.deepcopy(result))
    return result


def get_or_compute_gantt(
    compute_fn: Callable[[], dict[str, Any]],
    *,
    expired_count: int = 0,
) -> dict[str, Any]:
    """按 user.db 签名读取或计算甘特排期缓存；命中返回深拷贝避免调用方污染缓存。"""
    ensure_plan_view_cache_wired()
    if expired_count > 0:
        invalidate_plan_view_cache()
    key = f"gantt|{_user_db_sig()}"
    cached = _gantt_cache.get(key)
    if isinstance(cached, dict):
        return copy.deepcopy(cached)
    result = compute_fn()
    _gantt_cache.set(key, copy.deepcopy(result))
    return result
