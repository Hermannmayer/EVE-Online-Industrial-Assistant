"""全局缓存代次计数器与失效回调注册中心（供 core/services/api 单向依赖，避免逆向导入）。"""

from __future__ import annotations

import threading
from collections.abc import Callable

from core.logger import log

_LOCK = threading.Lock()
_GENERATION: int = 0
_INVALIDATORS: list[Callable[[], None]] = []


def get_cache_generation() -> int:
    """读取当前全局市场/同步缓存代次号。"""
    with _LOCK:
        return _GENERATION


def bump_cache_generation() -> int:
    """原子递增全局缓存代次号并返回新值。"""
    global _GENERATION
    with _LOCK:
        _GENERATION += 1
        return _GENERATION


def register_cache_invalidator(fn: Callable[[], None]) -> None:
    """注册同步完成后需触发的缓存失效回调（幂等去重）。"""
    with _LOCK:
        if fn not in _INVALIDATORS:
            _INVALIDATORS.append(fn)


def run_cache_invalidators() -> None:
    """依次执行所有已注册的缓存失效回调；单个回调异常仅记录日志不阻断其余回调。"""
    with _LOCK:
        callbacks = list(_INVALIDATORS)
    for fn in callbacks:
        try:
            fn()
        except Exception:
            log.debug("执行缓存失效回调失败: %r", fn, exc_info=True)
