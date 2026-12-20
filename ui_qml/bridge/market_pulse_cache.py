"""市场大盘设置/磁盘缓存 JSON I/O、TTL 与代际守卫、目录检索 LRU 缓存。"""

from __future__ import annotations

import json
import os
import time
from collections import OrderedDict
from collections.abc import Callable
from typing import Any

from core.logger import log
from core.paths import data_dir

#: 磁盘缓存的保鲜期（秒）：24h 内打开直接显示缓存、不再自动重算；
#: 超期/缺失才由页面 `refresh()` 拉一次新数据。
_CACHE_MAX_AGE_S = 24 * 3600
_CACHE_SCHEMA_VERSION = 8

#: 切页重读的 TTL（秒）：窗口内重复切到本页直接复用上次结果。
_REFRESH_TTL_S = 60.0


def _settings_path() -> str:
    """大盘页自己的设置文件（引导是否已读、折线粒度）。"""
    return os.path.join(data_dir(), "market_monitor_settings.json")


def _cache_path(region_id: int) -> str:
    """整页数据的磁盘缓存文件（按区域分开）—— 大盘的默认数据源。"""
    return os.path.join(data_dir(), f"market_monitor_cache_{int(region_id)}.json")


def _read_json(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            loaded = json.load(handle)
    except Exception:
        # 吞的是「读缓存/设置」这类失败（文件损坏、权限、半截写入）—— 退回默认值即可
        log.exception("读取 %s 失败，按默认值处理", os.path.basename(path))
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _atomic_write_json(path: str, payload: dict) -> None:
    """先写临时文件再 `os.replace` —— 半截写入会毁掉缓存/设置，用户下次启动直接报错。"""
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False)
    os.replace(tmp, path)


def _read_settings() -> dict:
    return _read_json(_settings_path())


def _write_settings(payload: dict) -> None:
    _atomic_write_json(_settings_path(), payload)


def _current_sync_cache_generation() -> int:
    """读取 data_sync_service 的全局缓存代际号（服务尚未就绪时返回 0）。"""
    try:
        from services import data_sync_service

        getter = getattr(data_sync_service, "get_cache_generation", None)
        if callable(getter):
            return int(getter() or 0)
    except Exception:
        log.debug("读取 data_sync_service 缓存代际号失败", exc_info=True)
    return 0


def load_cached_payload(
    region_id: int,
    *,
    cache_path_fn: Callable[[int], Any] | None = None,
    latest_data_day_fn: Callable[[int], str | None] | None = None,
    current_gen_fn: Callable[[], int] | None = None,
) -> dict:
    """读本区域的 dashboard 缓存（缺失/超期/跨交易日/代际过期/损坏 → `{}`）。

    返回值带上 `_fetched_at`（缓存时间戳，供界面显示「数据时间」）；其余键与 worker
    payload 同构，可直接交给 `_apply_payload`。
    """
    resolve_path = cache_path_fn or _cache_path
    resolve_gen = current_gen_fn or _current_sync_cache_generation
    cached = _read_json(str(resolve_path(region_id)))
    if int(cached.get("schema_version") or 0) != _CACHE_SCHEMA_VERSION:
        return {}
    current_gen = resolve_gen()
    stored_gen = cached.get("cache_generation")
    if stored_gen is None:
        if current_gen > 0:
            return {}
    elif int(stored_gen or 0) != current_gen:
        return {}
    fetched = cached.get("fetched_at")
    if not isinstance(fetched, (int, float)):
        return {}
    if time.time() - float(fetched) > _CACHE_MAX_AGE_S:
        return {}
    payload = cached.get("payload")
    if not isinstance(payload, dict):
        return {}
    if latest_data_day_fn is not None:
        current_day = latest_data_day_fn(region_id)
        if current_day is not None and payload.get("_anchor") != current_day:
            return {}
    return {**payload, "_fetched_at": float(fetched)}


def save_cached_payload(
    payload: dict,
    region_id: int,
    *,
    cache_path_fn: Callable[[int], Any] | None = None,
    current_gen_fn: Callable[[], int] | None = None,
) -> None:
    """存一份本区域的 dashboard 缓存（失败只记日志：缓存坏了不该影响页面）。"""
    resolve_path = cache_path_fn or _cache_path
    resolve_gen = current_gen_fn or _current_sync_cache_generation
    try:
        _atomic_write_json(
            str(resolve_path(region_id)),
            {
                "schema_version": _CACHE_SCHEMA_VERSION,
                "cache_generation": resolve_gen(),
                "fetched_at": time.time(),
                "payload": payload,
            },
        )
    except Exception:
        log.exception("写大盘页缓存失败（下次打开仍要等重算）")


class CatalogSearchLRUCache:
    """按缓存代际号自动失效的目录检索 LRU 缓存。"""

    def __init__(self, maxsize: int = 64) -> None:
        self._maxsize = max(1, int(maxsize))
        self._generation = 0
        self._entries: OrderedDict[tuple[Any, ...], list[dict[str, Any]]] = OrderedDict()

    def invalidate_if_gen_changed(self, generation: int) -> bool:
        gen = int(generation or 0)
        if gen != self._generation:
            self._entries.clear()
            self._generation = gen
            return True
        return False

    def get(self, key: tuple[Any, ...], generation: int | None = None) -> list[dict[str, Any]] | None:
        if generation is not None:
            self.invalidate_if_gen_changed(generation)
        val = self._entries.get(key)
        if val is None:
            return None
        self._entries.move_to_end(key)
        return val

    def put(self, key: tuple[Any, ...], value: list[dict[str, Any]], generation: int | None = None) -> None:
        if generation is not None:
            self.invalidate_if_gen_changed(generation)
        self._entries[key] = value
        self._entries.move_to_end(key)
        while len(self._entries) > self._maxsize:
            self._entries.popitem(last=False)

    def clear(self) -> None:
        self._entries.clear()
