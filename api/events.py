"""全局 SSE 事件流：聚合领域事件总线、后台任务进度与价格时效广播。"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse

from api.jobs import get_job_manager
from core.logger import log
from services.infra.event_bus import (
    EVENT_CHAR_CONFIG_CHANGED,
    EVENT_HANGAR_CONFIG_CHANGED,
    EVENT_INVENTORY_CHANGED,
    EVENT_PLANS_CHANGED,
    EVENT_PRICES_UPDATED,
    EVENT_WATCHLIST_CHANGED,
    get_event_bus,
)

router = APIRouter()

_FORWARDED_EVENTS = (
    EVENT_PRICES_UPDATED,
    EVENT_INVENTORY_CHANGED,
    EVENT_PLANS_CHANGED,
    EVENT_HANGAR_CONFIG_CHANGED,
    EVENT_CHAR_CONFIG_CHANGED,
    EVENT_WATCHLIST_CHANGED,
)


class EventBroadcaster:
    """向所有活跃 SSE 客户端推送 JSON 事件。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._subscribers: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]] = []
        self._wired = False
        self._shutdown = threading.Event()

    def shutdown(self) -> None:
        """通知所有活跃 SSE 流尽快退出，避免应用关闭时等待超时。"""
        self._shutdown.set()
        self.publish("__shutdown__", {})

    def reset_shutdown(self) -> None:
        """重置停止标志（测试或重启场景使用）。"""
        self._shutdown.clear()

    def is_shutting_down(self) -> bool:
        """返回广播器是否已收到停止信号。"""
        return self._shutdown.is_set()

    def ensure_wired(self) -> None:
        """幂等挂载全局领域事件总线与任务管理器监听器。"""
        with self._lock:
            if self._wired:
                return
            self._wired = True
        bus = get_event_bus()
        for evt in _FORWARDED_EVENTS:

            def _make_handler(name: str):
                return lambda payload: self.publish(name, payload)

            bus.subscribe(evt, _make_handler(evt))
        get_job_manager().subscribe(self.publish)
        from services.industry.plan_view_cache import ensure_plan_view_cache_wired

        ensure_plan_view_cache_wired()

    def subscribe(self) -> tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]:
        """为当前事件循环注册一个 SSE 消费队列。"""
        self.ensure_wired()
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=256)
        with self._lock:
            self._subscribers.append((loop, queue))
        return loop, queue

    def unsubscribe(self, entry: tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]) -> None:
        """移除已断开的 SSE 消费队列。"""
        with self._lock:
            if entry in self._subscribers:
                self._subscribers.remove(entry)

    def publish(self, event_name: str, payload: dict[str, Any] | None = None) -> None:
        """线程安全广播事件给全部已连接前端客户端。"""
        message = {
            "event": event_name,
            "data": dict(payload or {}),
            "ts": time.time(),
        }
        with self._lock:
            subs = list(self._subscribers)
        for loop, queue in subs:
            try:

                def _put(q: asyncio.Queue[dict[str, Any]] = queue, msg: dict[str, Any] = message) -> None:
                    if q.full():
                        try:
                            q.get_nowait()
                        except asyncio.QueueEmpty:
                            pass
                    q.put_nowait(msg)

                loop.call_soon_threadsafe(_put)
            except RuntimeError:
                log.debug("SSE 事件循环已关闭，忽略广播: %s", event_name)


_broadcaster = EventBroadcaster()


def get_broadcaster() -> EventBroadcaster:
    """获取进程级全局 SSE 广播器单例。"""
    return _broadcaster


def publish_event(event_name: str, payload: dict[str, Any] | None = None) -> None:
    """便捷向所有活跃 Web 客户端广播事件。"""
    _broadcaster.publish(event_name, payload)


@router.get("/stream")
async def event_stream(request: Request) -> StreamingResponse:
    """SSE 事件流端点：实时下发业务变更、任务进度、Toast 与价格预警。"""
    entry = _broadcaster.subscribe()
    _loop, queue = entry

    async def _gen() -> AsyncGenerator[str]:
        try:
            yield f"data: {json.dumps({'event': 'connected', 'data': {}, 'ts': time.time()}, ensure_ascii=False)}\n\n"
            while not _broadcaster.is_shutting_down():
                if await request.is_disconnected():
                    break
                try:
                    msg = await asyncio.wait_for(queue.get(), timeout=5.0)
                    if msg.get("event") == "__shutdown__":
                        break
                    yield f"data: {json.dumps(msg, ensure_ascii=False, default=str)}\n\n"
                except TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            _broadcaster.unsubscribe(entry)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
