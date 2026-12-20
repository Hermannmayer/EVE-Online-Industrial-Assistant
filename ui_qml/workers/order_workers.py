"""订单取数的共享部分：名称缓存 + ESI 线程。

原先是 Widgets 版订单弹窗的配套部分，QML 迁移时拆到这里。
订单弹窗已删除，本模块仍服务物品查询页的「订单列表」详情面板
（`QueryDetailBridge`）。`order_cache` 的**唯一写入方**是
`QueryDetailBridge._on_orders_fetched`。
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import threading
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Signal

from core.logger import log
from ui_qml.workers.managed_worker import ManagedWorker

if TYPE_CHECKING:
    from services.client import APIClient

ESI_BASE_URL = "https://esi.evetech.net/latest"

#: location_id → 显示名。**只放解析成功的条目**：查不到就不写，下次开窗还能重试。
#: 见 `OrderFetchWorker._resolve_names` 里对「失败也写缓存」为什么是错的说明。
_station_name_cache: dict[int, str] = {}

#: 详情面板「订单列表」买卖两侧**各展示多少条最优挂单**（用户要求：从 5 提到 10）。
#: 纯展示上限，与接口/库里的条数没有耦合 —— 取数仍是该 type 的全部在售订单
#: （实测三钛合金一次返回 75/76 条），只是排序后只把前 N 条交给表格。
_ORDER_BOOK_ROWS = 10

#: 等待常驻循环返回结果的轮询间隔（秒）。**不能**用无超时的 `future.result()`：
#: 页面销毁时 `QueryDetailBridge.shutdown()` 会 `requestInterruption()` + `wait()`，
#: 这条线程必须能自己收尾。
_POLL_S = 0.1

# 全局订单缓存 (key: type_id -> (buy_orders, sell_orders, fetch_time))
order_cache: dict[tuple[int, int], tuple[Any, ...]] = {}


# ════════════════════════════════════════════════════════════
#  常驻事件循环 + 共享 APIClient（把 TCP+TLS 握手从每次摊到一次）
# ════════════════════════════════════════════════════════════
#
# 为什么需要它：aiohttp 的 `ClientSession` **绑事件循环**，而原先 `run()` 每次
# `new_event_loop()` → 新建 session → **每次取数都重付一次 TCP+TLS**（实测冷单 GET
# 中位 767.8ms，占一次「买+卖」取数的大部分）。把 session 活在一个**不随取数结束
# 而关闭**的循环里，握手就只付一次：稳态从 ~790ms 降到 ~180ms。
#
# 线程是 **daemon**：进程退出时随进程一起消失，**不加**应用退出钩子（实测退出码 0、
# 无 aiohttp「Unclosed client session」噪音、无卡顿）。

_LOOP_LOCK = threading.Lock()
_LOOP: asyncio.AbstractEventLoop | None = None
_SHARED_CLIENT: APIClient | None = None


def _shared_loop() -> asyncio.AbstractEventLoop:
    """常驻事件循环（懒建，daemon 线程里 `run_forever()`）。"""
    global _LOOP
    with _LOOP_LOCK:
        if _LOOP is None or _LOOP.is_closed():
            loop = asyncio.new_event_loop()
            running = threading.Event()
            threading.Thread(
                target=_run_loop_forever, args=(loop, running), daemon=True, name="orders-esi-loop"
            ).start()
            # 等循环真的跑起来再交出去：`call_soon_threadsafe` 在未运行的循环上虽然会
            # 排队，但等一下就绪能让「提交 → 立刻有结果」的路径没有边角情况。
            running.wait(timeout=5.0)
            _LOOP = loop
        return _LOOP


def _run_loop_forever(loop: asyncio.AbstractEventLoop, running: threading.Event) -> None:
    asyncio.set_event_loop(loop)
    loop.call_soon(running.set)
    loop.run_forever()


async def _shared_client() -> APIClient:
    """**只在常驻循环里调用**：懒建并进入共享 `APIClient`（session 保持打开）。"""
    global _SHARED_CLIENT
    from services.client import APIClient

    client = _SHARED_CLIENT
    if client is None or client.session is None or client.session.closed:
        client = APIClient(timeout=30)
        await client.__aenter__()
        _SHARED_CLIENT = client
    return client


async def _fetch_side_for_type(
    client: APIClient,
    url: str,
    type_id: int,
    order_type: str,
    cancel_event: threading.Event | None = None,
) -> tuple[int | None, list]:
    """取一个方向的全部页；返回 (status, rows)。"""
    if cancel_event is not None and cancel_event.is_set():
        return None, []
    base = f"{url}?type_id={type_id}&order_type={order_type}"
    status, first, headers = await client.fetch_state(f"{base}&page=1")
    if status is None:
        return None, []
    if status == 404:
        return 404, []
    try:
        pages = min(int(headers.get("X-Pages", 1)), 20)
    except (TypeError, ValueError):
        pages = 1
    rows = list(first or [])
    for page in range(2, pages + 1):
        if cancel_event is not None and cancel_event.is_set():
            return None, []
        st, chunk, _ = await client.fetch_state(f"{base}&page={page}")
        if st is None:
            return None, []
        rows.extend(chunk or [])
    return status, rows


async def _resolve_names_one_by_one(
    client,
    ids: list[int],
    url: str,
    cancel_event: threading.Event | None = None,
) -> None:
    for lid in ids:
        if lid in _station_name_cache:
            continue
        if cancel_event is not None and cancel_event.is_set():
            return
        try:
            data = await client.post(url, json=[lid])
        except Exception:
            log.exception("ESI /universe/names/ 单个取名失败 location_id=%s", lid)
            data = None
        if isinstance(data, list) and data:
            OrderFetchWorker._absorb(data)
        if lid not in _station_name_cache:
            log.warning("空间站名解析失败，下次开窗会重试 location_id=%s", lid)


async def _resolve_names_remote(
    client: APIClient,
    ids: list[int],
    cancel_event: threading.Event | None = None,
) -> None:
    url = f"{ESI_BASE_URL}/universe/names/"
    for start in range(0, len(ids), 1000):
        if cancel_event is not None and cancel_event.is_set():
            return
        chunk = ids[start : start + 1000]
        try:
            data = await client.post(url, json=chunk)
        except Exception:
            log.exception("ESI /universe/names/ 批量取名失败，转逐个重试")
            data = None
        if isinstance(data, list):
            OrderFetchWorker._absorb(data)
        if any(lid not in _station_name_cache for lid in chunk):
            await _resolve_names_one_by_one(client, chunk, url, cancel_event)


async def _resolve_station_names(
    location_ids: list[int],
    client: APIClient | None = None,
    cancel_event: threading.Event | None = None,
    remote_resolver: Any = None,
) -> None:
    from services.name_resolver import resolve_stations_by_ids

    need = [lid for lid in location_ids if lid and lid not in _station_name_cache]
    if not need:
        return

    local = resolve_stations_by_ids(set(need))
    for lid in need:
        name = (local.get(lid) or ("", ""))[0]
        if name:
            _station_name_cache[lid] = name

    missing = [lid for lid in need if lid not in _station_name_cache]
    if not missing or (cancel_event is not None and cancel_event.is_set()):
        return
    resolver = remote_resolver or OrderFetchWorker._resolve_names_remote
    if client is not None:
        await resolver(client, missing)
        return
    from services.client import APIClient as _Client

    async with _Client(timeout=30) as owned:
        await resolver(owned, missing)


async def _fetch_orders_for_type(
    client: APIClient,
    type_id: int,
    region_id: int,
    cancel_event: threading.Event | None = None,
    name_resolver: Any = None,
) -> tuple[list, list]:
    if cancel_event is not None and cancel_event.is_set():
        return [], []

    url = f"{ESI_BASE_URL}/markets/{region_id}/orders/"
    (buy_status, buy_data), (sell_status, sell_data) = await asyncio.gather(
        _fetch_side_for_type(client, url, type_id, "buy", cancel_event),
        _fetch_side_for_type(client, url, type_id, "sell", cancel_event),
    )

    if cancel_event is not None and cancel_event.is_set():
        return [], []
    if buy_status is None or sell_status is None:
        raise RuntimeError("订单拉取失败（网络/限流），请稍后重试")

    buy_orders = sorted(buy_data, key=lambda o: o["price"], reverse=True)[:_ORDER_BOOK_ROWS]
    sell_orders = sorted(sell_data, key=lambda o: o["price"])[:_ORDER_BOOK_ROWS]

    all_loc_ids = {o["location_id"] for o in buy_orders + sell_orders}
    if name_resolver is not None:
        await name_resolver(list(all_loc_ids), client)
    else:
        await _resolve_station_names(list(all_loc_ids), client, cancel_event)
    return buy_orders, sell_orders


async def _fetch_shared_orders(type_id: int, region_id: int, cancel_event: threading.Event) -> tuple[list, list]:
    return await _fetch_orders_for_type(await _shared_client(), type_id, region_id, cancel_event)


class OrderFetchWorker(ManagedWorker):
    """后台获取 ESI 订单数据"""

    finished_signal = Signal(int, list, list)  # type_id, buy_orders, sell_orders
    error_signal = Signal(int, str)  # type_id, error

    def __init__(self, type_id: int, region_id: int = 10000002, parent=None):
        super().__init__(parent)
        self._type_id = type_id
        self._region_id = region_id
        self._cancel_event = threading.Event()

    def run(self):
        """把取数交给常驻循环（共享 session），边等边轮询中断。"""
        try:
            loop = _shared_loop()
            future = asyncio.run_coroutine_threadsafe(
                _fetch_shared_orders(self._type_id, self._region_id, self._cancel_event),
                loop,
            )
            outcome = self._await_interruptible(future)
            if outcome is None or self.isInterruptionRequested():
                return
            buy, sell = outcome
            self.finished_signal.emit(self._type_id, buy, sell)
        except Exception as e:
            if self.isInterruptionRequested():
                return
            self.error_signal.emit(self._type_id, str(e))

    def _await_interruptible(
        self, future: concurrent.futures.Future[tuple[list[Any], list[Any]]]
    ) -> tuple[list[Any], list[Any]] | None:
        """轮询等结果；期间 requestInterruption() 就置位取消令牌并返回 None。"""
        while True:
            try:
                return future.result(timeout=_POLL_S)
            except concurrent.futures.TimeoutError:
                if self.isInterruptionRequested():
                    self._cancel_event.set()
                    future.cancel()
                    return None

    async def _fetch(self, client: APIClient | None = None) -> tuple[list, list]:
        if client is not None:
            return await self._fetch_orders(client)
        from services.client import APIClient as _Client

        async with _Client(timeout=30) as owned:
            return await self._fetch_orders(owned)

    async def _fetch_side(self, client: APIClient, url: str, order_type: str) -> tuple[int | None, list]:
        if self.isInterruptionRequested():
            self._cancel_event.set()
        return await _fetch_side_for_type(client, url, self._type_id, order_type, self._cancel_event)

    async def _fetch_orders(self, client: APIClient) -> tuple[list, list]:
        if self.isInterruptionRequested():
            self._cancel_event.set()
            return [], []
        return await _fetch_orders_for_type(
            client,
            self._type_id,
            self._region_id,
            self._cancel_event,
            name_resolver=self._resolve_names,
        )

    async def _resolve_names(self, location_ids: list[int], client: APIClient | None = None) -> None:
        if self.isInterruptionRequested():
            self._cancel_event.set()
        await _resolve_station_names(
            location_ids,
            client,
            self._cancel_event,
            remote_resolver=self._resolve_names_remote,
        )

    @staticmethod
    async def _resolve_names_remote(client: APIClient, ids: list[int]) -> None:
        await _resolve_names_remote(client, ids)

    @staticmethod
    async def _resolve_names_one_by_one(client, ids: list[int], url: str) -> None:
        await _resolve_names_one_by_one(client, ids, url)

    @staticmethod
    def _absorb(payload: list) -> None:
        for item in payload:
            name = str(item.get("name") or "")
            if name:
                _station_name_cache[int(item["id"])] = name
