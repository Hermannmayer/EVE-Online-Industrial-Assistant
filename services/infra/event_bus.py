"""全局领域事件总线（线程安全轻量 pub/sub）。"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from core.logger import log

EVENT_PRICES_UPDATED = "prices_updated"
EVENT_INVENTORY_CHANGED = "inventory_changed"
EVENT_PLANS_CHANGED = "plans_changed"
EVENT_HANGAR_CONFIG_CHANGED = "hangar_config_changed"
EVENT_CHAR_CONFIG_CHANGED = "char_config_changed"
EVENT_WATCHLIST_CHANGED = "watchlist_changed"

EventCallback = Callable[[dict[str, Any]], Any]

__all__ = [
    "EVENT_CHAR_CONFIG_CHANGED",
    "EVENT_HANGAR_CONFIG_CHANGED",
    "EVENT_INVENTORY_CHANGED",
    "EVENT_PLANS_CHANGED",
    "EVENT_PRICES_UPDATED",
    "AppEventBus",
    "EventCallback",
    "get_event_bus",
]


class AppEventBus:
    """线程安全的轻量级领域事件发布/订阅总线。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._listeners: dict[str, list[EventCallback]] = {}

    def subscribe(self, event_name: str, callback: EventCallback) -> Callable[[], None]:
        """订阅指定事件，返回用于取消订阅的无参回调。"""
        with self._lock:
            listeners = self._listeners.setdefault(event_name, [])
            if callback not in listeners:
                listeners.append(callback)
        return lambda: self.unsubscribe(event_name, callback)

    def unsubscribe(self, event_name: str, callback: EventCallback) -> None:
        """取消指定事件的监听回调；未订阅时静默忽略。"""
        with self._lock:
            listeners = self._listeners.get(event_name)
            if not listeners:
                return
            self._listeners[event_name] = [cb for cb in listeners if cb != callback]
            if not self._listeners[event_name]:
                del self._listeners[event_name]

    def publish(self, event_name: str, payload: dict[str, Any] | None = None) -> None:
        """发布领域事件；单个监听者抛异常时记日志并隔离，不影响其余监听者。"""
        with self._lock:
            listeners = list(self._listeners.get(event_name, ()))
        data = dict(payload) if payload else {}
        for callback in listeners:
            try:
                callback(data)
            except Exception:
                log.exception("领域事件监听执行失败: event=%s", event_name)

    def clear(self) -> None:
        """清空所有事件订阅（供测试清理使用）。"""
        with self._lock:
            self._listeners.clear()


_bus_lock = threading.Lock()
_bus_instance: AppEventBus | None = None


def get_event_bus() -> AppEventBus:
    """获取进程级全局 `AppEventBus` 单例。"""
    global _bus_instance
    if _bus_instance is None:
        with _bus_lock:
            if _bus_instance is None:
                _bus_instance = AppEventBus()
    return _bus_instance
