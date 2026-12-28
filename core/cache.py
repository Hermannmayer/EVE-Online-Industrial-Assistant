"""
通用 LRU + TTL 缓存 — 线程安全，支持过期被动清理和 LRU 淘汰
"""

import threading
import time
from collections import OrderedDict
from typing import Any


class TtlLRUCache:
    """线程安全的有界缓存，单调时钟 TTL + 惰性/均摊过期清理 + LRU 淘汰"""

    def __init__(self, max_size: int = 500, ttl_seconds: int = 1800):
        self._cache: OrderedDict[str, tuple[float, Any]] = OrderedDict()
        self._max_size = max(1, int(max_size))
        self._ttl = float(ttl_seconds)
        self._lock = threading.Lock()
        self._writes_since_sweep = 0

    def get(self, key: str) -> Any | None:
        now = time.monotonic()
        with self._lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            timestamp, result = entry
            if now - timestamp >= self._ttl:
                del self._cache[key]
                return None
            self._cache.move_to_end(key)
            return result

    def set(self, key: str, value: Any):
        now = time.monotonic()
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
            self._cache[key] = (now, value)
            self._writes_since_sweep += 1
            if len(self._cache) > self._max_size or self._writes_since_sweep >= self._max_size:
                self._evict_expired_locked(now)
                self._writes_since_sweep = 0
            while len(self._cache) > self._max_size:
                self._cache.popitem(last=False)

    def invalidate(self):
        with self._lock:
            self._cache.clear()
            self._writes_since_sweep = 0

    def _evict_expired_locked(self, now: float | None = None):
        cutoff = (time.monotonic() if now is None else now) - self._ttl
        expired = [k for k, (ts, _) in self._cache.items() if ts <= cutoff]
        for k in expired:
            del self._cache[k]

    def __len__(self) -> int:
        with self._lock:
            return len(self._cache)
