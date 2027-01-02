"""市场挂单分页抓取、PLEX 全局盘口与价格快照落库（由 getprices.py 拆分）。"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable, Coroutine
from datetime import UTC, datetime
from typing import Any

import aiosqlite

from core.logger import log
from domain.market_depth import BUY, SELL, depth_price
from services.esi.client import APIClient
from services.importers import getprices_constants as _gp_const

_PAGE_CACHE: dict[str, int] = {}
_PAGE_CACHE_TIME: dict[str, float] = {}

#: 单页订单簿请求超时（秒）：避免国内弱网/丢包下单页重试挂死数分钟
_ORDER_CLIENT_TIMEOUT_SECONDS = 45
#: 单区域单方向订单流总超时上限（秒）：兜底防止弱网/持续 429 无限卡死
_ORDER_STREAM_TIMEOUT_SECONDS = 300.0
#: 取消令牌轮询步长（秒）
_STOP_POLL_INTERVAL_SECONDS = 0.2


async def _await_cancellable[T](
    coro: Coroutine[Any, Any, T],
    *,
    should_stop: Callable[[], bool] | None = None,
    deadline: float | None = None,
) -> tuple[str | None, T | None]:
    """在支持 `should_stop` 实时取消与 `deadline` 超时中断的前提下等待协程。

    Returns:
        `(abort_reason, result)`；`abort_reason` 为 `None` 表示正常完成，
        为 `"cancelled"` 或 `"timeout"` 表示已主动中止并取消内部任务。
    """
    if should_stop and should_stop():
        coro.close()
        return "cancelled", None
    if deadline is not None and time.monotonic() >= deadline:
        coro.close()
        return "timeout", None

    task = asyncio.create_task(coro)
    try:
        while not task.done():
            wait_step = _STOP_POLL_INTERVAL_SECONDS
            if deadline is not None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                    return "timeout", None
                wait_step = min(wait_step, remaining)
            done, _ = await asyncio.wait({task}, timeout=wait_step)
            if done:
                break
            if should_stop and should_stop():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                return "cancelled", None
        return None, task.result()
    except asyncio.CancelledError:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        raise


async def fetch_baseline_prices() -> dict[int, dict]:
    """/markets/prices/ — 1次请求，极快。

    ⚠️ `adjusted_price` 是 CCP 用于工业作业成本（EIV）的**调整价**，是可为零的估值，
    **不是**可成交卖价（2026-10 实测 16,055 条里 7,589 条为 0，PLEX 正是 0.0）。
    所以它只单独进 `adjusted_price` 列；`sell_price` 的兜底口径是
    「adjusted>0 时暂用 adjusted，否则退回 average_price」——绝不写 0，否则下游
    （`domain.market_depth.sell_price_reliable` / 估值 / 价差）会把「有价」误判成「无价」。
    真实卖价仍由区域订单簿覆盖；PLEX 由 `fetch_plex_global_book` 用全域盘口覆盖。
    """

    async with APIClient(timeout=60) as client:
        data = await client.fetch_raw(f"{_gp_const.ESI_BASE_URL}/markets/prices/")
    if data is None:
        log.warning("基准价格拉取失败（网络/限流），本次价格更新将缺少兜底数据")
        return {}
    result = {}
    for item in data:
        adjusted = float(item.get("adjusted_price") or 0.0)
        result[item["type_id"]] = {
            "buy_price": item.get("average_price"),
            "sell_price": adjusted if adjusted > 0 else item.get("average_price"),
            "adjusted_price": adjusted,
            "buy_volume": 0,
            "sell_volume": 0,
        }
    return result


async def fetch_plex_global_book() -> dict[int, dict]:
    """用 Global PLEX Market（region `_gp_const.PLEX_REGION_ID`）的真实盘口覆盖 PLEX 兜底价。

    区域市场对 PLEX 的 orders/history 都是 `[]`（2025-07-07 起全服统一交易），真盘口在
    19000001。这里取 `order_type=all` 的全部页（实测 X-Pages=2），用统一深度价函数
    `depth_price` 算买卖价——口径与区域订单完全一致，避免 PLEX 的 sell_price=0 被读端
    当成「无价」（02-04）。

    Returns:
        `{44992: {buy_price, sell_price, buy_volume, sell_volume}}`；
        任一页失败/空盘口 → 返回 `{}`（宁可不覆盖，也不写残缺值）。
    """

    base = f"{_gp_const.ESI_BASE_URL}/markets/{_gp_const.PLEX_REGION_ID}/orders/?order_type=all"
    async with APIClient(timeout=120) as client:
        headers = await client.get_headers(f"{base}&page=1")
        if headers is None:
            log.warning("PLEX 全域盘口页数探测失败，保留 baseline 兜底价")
            return {}
        try:
            pages = max(1, int(headers.get("X-Pages", 1)))
        except (TypeError, ValueError):
            pages = 1
        if pages > 20:  # 防御：极端情况不无限翻页
            log.warning("PLEX 全域盘口页数异常（X-Pages=%s），按 20 页上限处理", pages)
            pages = 20

        orders: list[dict] = []
        for page in range(1, pages + 1):
            chunk = await client.fetch_raw(f"{base}&page={page}")
            if chunk is None:
                log.warning("PLEX 全域盘口第 %s/%s 页拉取失败，保留 baseline 兜底价", page, pages)
                return {}
            orders.extend(chunk)

    sell_levels = [(o["price"], o.get("volume_remain", 0)) for o in orders if not o.get("is_buy_order")]
    buy_levels = [(o["price"], o.get("volume_remain", 0)) for o in orders if o.get("is_buy_order")]
    if not sell_levels and not buy_levels:
        return {}
    return {
        _gp_const.PLEX_TYPE_ID: {
            "buy_price": depth_price(buy_levels, BUY) or 0.0,
            "sell_price": depth_price(sell_levels, SELL) or 0.0,
            "buy_volume": sum(v for _, v in buy_levels),
            "sell_volume": sum(v for _, v in sell_levels),
        }
    }


async def _fetch_order_pages_detailed(
    client: APIClient,
    region_id: int,
    order_type: str,
    total_pages: int,
    *,
    should_stop: Callable[[], bool] | None = None,
    on_progress: Callable[[int, int], None] | None = None,
    stream_timeout: float | None = _ORDER_STREAM_TIMEOUT_SECONDS,
) -> tuple[list, bool]:
    """滑动窗口并发拉取一个区域指定方向的所有订单页（全局限流 ≤6.67 req/s）。

    支持三项防卡死保护：
    1. 滑动窗口 worker 池（8 并发），避免 8 页锁步批处理被单慢页拖死；
    2. 失败即早退（fail-fast）：任一页失败该区域即不可替换旧价，立即取消剩余页避免空转；
    3. 实时取消与流级超时：响应 `should_stop` 并在超时时主动中断在途请求。

    Returns:
        (all_data, complete)：complete=False 表示存在页面失败、超时或被取消，调用方不应替换旧数据。
    """

    def _stopped() -> bool:
        return bool(should_stop and should_stop())

    if _stopped():
        return [], False

    deadline = (time.monotonic() + float(stream_timeout)) if stream_timeout and stream_timeout > 0 else None
    all_data: list = []

    # 先拉取第 1 页并以实际返回的 X-Pages 为准，避免 discover_pages 缓存过期漏页或空页报错
    first_url = f"{_gp_const.ESI_BASE_URL}/markets/{region_id}/orders/?order_type={order_type}&page=1"
    try:
        abort_reason, first_res = await _await_cancellable(
            client.fetch_state(first_url),
            should_stop=should_stop,
            deadline=deadline,
        )
    except Exception:
        log.exception("订单首页拉取异常: %s", first_url)
        return [], False
    if abort_reason is not None or first_res is None:
        log.info("订单首页拉取中止（%s）: region=%s side=%s", abort_reason or "empty", region_id, order_type)
        return [], False
    status, first_data, headers = first_res
    if status != 200 or first_data is None:
        log.warning("订单首页拉取失败（status=%s）: %s", status, first_url)
        return [], False
    all_data.extend(first_data)

    actual_pages = max(1, int(total_pages))
    if isinstance(headers, dict):
        raw_x_pages = headers.get("X-Pages") or headers.get("x-pages")
        if raw_x_pages is not None:
            try:
                actual_pages = max(1, int(raw_x_pages))
            except (TypeError, ValueError):
                actual_pages = max(1, int(total_pages))
    _PAGE_CACHE[f"{region_id}_{order_type}"] = actual_pages
    _PAGE_CACHE_TIME[f"{region_id}_{order_type}"] = time.time()

    if on_progress:
        on_progress(1, actual_pages)

    if actual_pages <= 1:
        return all_data, True

    failed = False
    abort_reason_box = ""
    done_pages = 1
    page_iter = iter(range(2, actual_pages + 1))
    workers: list[asyncio.Task] = []

    def _cancel_workers(reason: str) -> None:
        nonlocal failed, abort_reason_box
        failed = True
        if not abort_reason_box:
            abort_reason_box = reason
        for w in workers:
            if not w.done():
                w.cancel()

    async def _worker() -> None:
        nonlocal done_pages
        while True:
            if failed or _stopped():
                return
            if deadline is not None and time.monotonic() >= deadline:
                _cancel_workers("timeout")
                return
            try:
                p = next(page_iter)
            except StopIteration:
                return
            url = f"{_gp_const.ESI_BASE_URL}/markets/{region_id}/orders/?order_type={order_type}&page={p}"
            try:
                data = await client.fetch_raw(url)
            except asyncio.CancelledError:
                return
            except Exception:
                log.exception("订单页拉取异常（早退中止该区域剩余页）: %s", url)
                _cancel_workers("error")
                return
            if data is None:
                log.warning("订单页拉取失败（非 200/限流/超时，早退中止该区域剩余页）: %s", url)
                _cancel_workers("error")
                return
            all_data.extend(data)
            done_pages += 1
            if on_progress and (done_pages == actual_pages or done_pages % 5 == 0):
                on_progress(done_pages, actual_pages)

    async def _watcher() -> None:
        while True:
            await asyncio.sleep(_STOP_POLL_INTERVAL_SECONDS)
            if _stopped():
                _cancel_workers("cancelled")
                return
            if deadline is not None and time.monotonic() >= deadline:
                log.warning(
                    "订单簿拉取超过流级超时 %.0fs，主动中止: region=%s side=%s (%s/%s)",
                    float(stream_timeout or 0.0),
                    region_id,
                    order_type,
                    done_pages,
                    actual_pages,
                )
                _cancel_workers("timeout")
                return

    worker_count = min(8, actual_pages - 1)
    workers = [asyncio.create_task(_worker()) for _ in range(worker_count)]
    watcher = asyncio.create_task(_watcher()) if (should_stop is not None or deadline is not None) else None
    try:
        await asyncio.gather(*workers, return_exceptions=True)
    finally:
        if watcher is not None and not watcher.done():
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)
        for w in workers:
            if not w.done():
                w.cancel()
        await asyncio.gather(*workers, return_exceptions=True)

    return all_data, not failed


async def fetch_order_pages(client: APIClient, region_id: int, order_type: str, total_pages: int) -> list:
    """并发拉取一个区域指定方向的所有订单页（兼容旧签名，只返回数据）。"""
    data, _complete = await _fetch_order_pages_detailed(client, region_id, order_type, total_pages)
    return data


async def discover_pages(
    client: APIClient,
    targets: list[tuple[str, int]] | None = None,
    *,
    should_stop: Callable[[], bool] | None = None,
) -> dict:
    """并发获取所有流的总页数（8次请求），支持取消中断。"""

    targets = targets or _gp_const.TRADE_REGIONS
    keys: dict[str, int] = {}
    tasks: list[asyncio.Task] = []

    if should_stop and should_stop():
        return keys

    async def discover(rid: int, ot: str):
        if should_stop and should_stop():
            return
        cache_key = f"{rid}_{ot}"
        cached_ts = _PAGE_CACHE_TIME.get(cache_key)
        if cache_key in _PAGE_CACHE and (
            cached_ts is None or time.time() - cached_ts < _gp_const._PAGE_CACHE_TTL_SECONDS
        ):
            keys[cache_key] = _PAGE_CACHE[cache_key]
            return
        url = f"{_gp_const.ESI_BASE_URL}/markets/{rid}/orders/?order_type={ot}&page=1"
        abort_reason, headers = await _await_cancellable(
            client.get_headers(url),
            should_stop=should_stop,
            deadline=time.monotonic() + _ORDER_CLIENT_TIMEOUT_SECONDS,
        )
        if abort_reason is not None or headers is None:
            if abort_reason is None:
                log.warning("页数发现失败（非 200/限流）: %s", url)
            return
        try:
            pages = max(1, int(headers.get("X-Pages", 1)))
        except (TypeError, ValueError):
            pages = 1
        _PAGE_CACHE[cache_key] = pages
        _PAGE_CACHE_TIME[cache_key] = time.time()
        keys[cache_key] = pages

    for _, rid in targets:
        for ot in ("sell", "buy"):
            tasks.append(asyncio.create_task(discover(rid, ot)))

    await asyncio.gather(*tasks, return_exceptions=True)
    return keys


async def fetch_orders_detailed(
    regions: list[tuple[str, int]] | None = None,
    *,
    progress_cb: Callable[[int, str], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> tuple[dict[int, dict[int, dict]], set[int]]:
    """4 区域实时订单，按 region_id → type_id 组织，并返回完整拉取成功的区域。

    Returns:
        ({region_id: {type_id: {...}}}, complete_regions)
        complete_regions 仅包含买卖两个方向所有页面都成功的区域。
    """

    def _stopped() -> bool:
        return bool(should_stop and should_stop())

    targets = regions or _gp_const.TRADE_REGIONS
    log.info("发现订单页数...")
    async with APIClient(timeout=_ORDER_CLIENT_TIMEOUT_SECONDS) as client:
        if _stopped():
            return {}, set()
        # 必须把 targets 传下去：不传会退回 _gp_const.TRADE_REGIONS，自定义区域（如 02-04 的 PLEX 全域
        # 19000001）拿不到 X-Pages → page_map 全空 → 该区域被当成「完整但零数据」。
        if should_stop is not None:
            page_map = await discover_pages(client, targets, should_stop=should_stop)
        else:
            page_map = await discover_pages(client, targets)

        if _stopped():
            return {}, set()

        total_reqs = sum(p for p in page_map.values() if p > 0)
        log.info("  共 %s 页，开始拉取...", total_reqs)

        result: dict[int, dict[int, dict]] = {}
        complete_regions: set[int] = set()
        total_streams = max(1, len(targets) * 2)
        stream_idx = 0
        for region_name, rid in targets:
            if _stopped():
                break
            levels: dict[int, dict[str, list[tuple[float, int]]]] = {}
            region_complete = True
            for ot in ("sell", "buy"):
                if _stopped():
                    region_complete = False
                    break
                stream_idx += 1
                key = f"{rid}_{ot}"
                pages = page_map.get(key, -1)
                if pages < 0:
                    region_complete = False
                    continue
                if not pages:
                    continue

                side_label = "卖单" if ot == "sell" else "买单"

                def _emit_page(
                    done: int,
                    total: int,
                    *,
                    _rname: str = region_name,
                    _side: str = side_label,
                    _sidx: int = stream_idx,
                ) -> None:
                    if progress_cb is None:
                        return
                    frac = ((_sidx - 1) + (done / max(1, total))) / total_streams
                    pct = 30 + int(min(1.0, max(0.0, frac)) * 38)
                    progress_cb(pct, f"拉取实时订单簿 ({_rname} {_side} {done}/{total})...")

                if progress_cb is not None or should_stop is not None:
                    data, ok = await _fetch_order_pages_detailed(
                        client,
                        rid,
                        ot,
                        pages,
                        should_stop=should_stop,
                        on_progress=_emit_page if progress_cb is not None else None,
                    )
                else:
                    data, ok = await _fetch_order_pages_detailed(client, rid, ot, pages)

                if not ok:
                    region_complete = False
                    # 卖单已失败则该区域注定不会覆盖旧价，跳过买单避免无效等待
                    break

                for o in data:
                    is_buy = bool(o.get("is_buy_order", False))
                    if is_buy and int(o.get("min_volume") or 1) > 1:
                        continue
                    tid = o["type_id"]
                    side = BUY if is_buy else SELL
                    sides = levels.setdefault(tid, {SELL: [], BUY: []})
                    sides[side].append((o["price"], o.get("volume_remain", 0)))

            region_data = {}
            for tid, sides in levels.items():
                buy_levels, sell_levels = sides[BUY], sides[SELL]
                region_data[tid] = {
                    "buy_price": depth_price(buy_levels, BUY) or 0.0,
                    "sell_price": depth_price(sell_levels, SELL) or 0.0,
                    "buy_volume": sum(v for _, v in buy_levels),
                    "sell_volume": sum(v for _, v in sell_levels),
                }

            result[rid] = region_data
            if region_complete and not _stopped():
                complete_regions.add(rid)

    total_items = sum(len(d) for d in result.values())
    log.info("  获取 %s 条聚合记录（%s 个区域）", total_items, len(result))
    return result, complete_regions


async def fetch_orders(regions: list[tuple[str, int]] | None = None) -> dict[int, dict[int, dict]]:
    """兼容旧签名：只返回 {region_id: {type_id: {...}}}。"""
    result, _complete = await fetch_orders_detailed(regions)
    return result


def _complete_regions_only(
    order_prices: dict[int, dict[int, dict]],
    complete_regions: set[int] | None,
) -> dict[int, dict[int, dict]]:
    """只保留「买卖两方向全部页都成功」的区域，供成交量快照写入（02-06）。

    `save_prices` 用 `complete_regions` 保护价格；快照路径必须同口径，否则部分失败的区域会
    用残缺页覆盖当日成交量/挂单量。`complete_regions=None`（旧调用口径）视为全部完整。
    """
    if complete_regions is None:
        return dict(order_prices)
    return {rid: items for rid, items in order_prices.items() if rid in complete_regions}


async def save_snapshot(all_regions: dict[int, dict[int, dict]]):
    """保存各区域当日成交量快照"""

    today = datetime.now(UTC).strftime("%Y-%m-%d")
    async with aiosqlite.connect(_gp_const.get_market_db_path(), timeout=30) as db:
        await db.execute("PRAGMA busy_timeout=30000")
        records = []
        for region_id, items in all_regions.items():
            for tid, p in items.items():
                records.append(
                    (
                        tid,
                        region_id,
                        today,
                        p["buy_price"],
                        p["sell_price"],
                        int(p["buy_volume"]),
                        int(p["sell_volume"]),
                    )
                )
        await db.executemany(
            """
            INSERT OR REPLACE INTO market_volume_snapshots
            (type_id, region_id, date, buy_price, sell_price, buy_volume, sell_volume)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
            records,
        )
        # 保留最近 30 天，避免快照无限增长
        await db.execute("DELETE FROM market_volume_snapshots WHERE date < date('now', '-30 days')")
        await db.commit()
    log.info(f"  快照已保存: {len(records)} 条（{len(all_regions)} 个区域）")


async def save_prices(
    baseline: dict[int, dict],
    order_prices: dict[int, dict[int, dict]],
    region_ids: list[int] | None = None,
    complete_regions: set[int] | None = None,
) -> int:
    """写入各区域价格（仅覆盖指定区域）。

    失败保护：只有完整拉取成功（complete_regions）的区域才允许替换旧数据；
    拉取失败/部分失败的区域跳过删除与插入，保留旧价格。
    """

    async with aiosqlite.connect(_gp_const.get_market_db_path(), timeout=30) as db:
        await db.execute("PRAGMA busy_timeout=30000")
        # 确定本次实际成功的区域（order_prices 中存在且有数据）
        target_regions = region_ids or list(order_prices.keys())
        if complete_regions is None:
            succeeded = [rid for rid in target_regions if order_prices.get(rid)]
        else:
            succeeded = [rid for rid in target_regions if order_prices.get(rid) and rid in complete_regions]
        failed = [rid for rid in target_regions if rid not in succeeded]
        if failed:
            log.warning("  以下区域拉取失败/不完整，保留旧价格: %s", failed)

        records = []
        for region_id in succeeded:
            # 清理该区域所有旧 fetch_time 快照，确保每个 (region_id, type_id) 只留最新 1 份
            await db.execute("DELETE FROM market_prices WHERE region_id = ?", (region_id,))
            items = order_prices[region_id]
            merged = dict(baseline)
            for tid, prices in items.items():
                base = merged.get(tid)
                merged[tid] = {**base, **prices} if base is not None else prices
            for tid, p in merged.items():
                if p["buy_price"] or p["sell_price"]:
                    records.append(
                        (
                            tid,
                            region_id,
                            p["buy_price"],
                            p["sell_price"],
                            p.get("adjusted_price", 0.0),
                            int(p["buy_volume"]),
                            int(p["sell_volume"]),
                        )
                    )
        for i in range(0, len(records), 500):
            await db.executemany(
                """
                INSERT INTO market_prices (type_id, region_id, buy_price, sell_price, adjusted_price, buy_volume, sell_volume)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
                records[i : i + 500],
            )
        await db.commit()
    return len(records)
