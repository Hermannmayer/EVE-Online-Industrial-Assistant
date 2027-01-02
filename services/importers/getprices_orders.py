"""市场挂单分页抓取、PLEX 全局盘口与价格快照落库（由 getprices.py 拆分）。"""

from __future__ import annotations

import asyncio
import time
from datetime import UTC, datetime

import aiosqlite

from core.logger import log
from domain.market_depth import BUY, SELL, depth_price
from services.esi.client import APIClient
from services.importers import getprices_constants as _gp_const

_PAGE_CACHE: dict[str, int] = {}
_PAGE_CACHE_TIME: dict[str, float] = {}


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
    client: APIClient, region_id: int, order_type: str, total_pages: int
) -> tuple[list, bool]:
    """并发拉取一个区域指定方向的所有订单页（全局限流 ≤20 req/s）。

    Returns:
        (all_data, complete)：complete=False 表示存在页面失败，调用方不应替换旧数据。
    """

    all_data = []
    failed = False
    sem = asyncio.Semaphore(8)

    async def get_page(p: int):
        nonlocal failed
        url = f"{_gp_const.ESI_BASE_URL}/markets/{region_id}/orders/?order_type={order_type}&page={p}"
        async with sem:
            try:
                data = await client.fetch_raw(url)
            except Exception:
                log.exception("订单页拉取异常: %s", url)
                failed = True
                return []
            if data is None:
                log.warning("订单页拉取失败（非 200/限流/超时）: %s", url)
                failed = True
                return []
            return data

    # 先拉取第 1 页并以实际返回的 X-Pages 为准，避免 discover_pages 缓存过期漏页或空页报错
    first_url = f"{_gp_const.ESI_BASE_URL}/markets/{region_id}/orders/?order_type={order_type}&page=1"
    try:
        status, first_data, headers = await client.fetch_state(first_url)
    except Exception:
        log.exception("订单首页拉取异常: %s", first_url)
        return [], False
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

    # 拉取第 2..actual_pages 页
    pages = list(range(2, actual_pages + 1))
    for i in range(0, len(pages), 8):
        batch = pages[i : i + 8]
        results = await asyncio.gather(*[get_page(p) for p in batch])
        for r in results:
            all_data.extend(r)
    return all_data, not failed


async def fetch_order_pages(client: APIClient, region_id: int, order_type: str, total_pages: int) -> list:
    """并发拉取一个区域指定方向的所有订单页（兼容旧签名，只返回数据）。"""
    data, _complete = await _fetch_order_pages_detailed(client, region_id, order_type, total_pages)
    return data


async def discover_pages(client: APIClient, targets: list[tuple[str, int]] | None = None) -> dict:
    """并发获取所有流的总页数（8次请求）"""

    targets = targets or _gp_const.TRADE_REGIONS
    keys = {}
    tasks = []

    async def discover(rid: int, ot: str):
        cache_key = f"{rid}_{ot}"
        cached_ts = _PAGE_CACHE_TIME.get(cache_key)
        if cache_key in _PAGE_CACHE and (
            cached_ts is None or time.time() - cached_ts < _gp_const._PAGE_CACHE_TTL_SECONDS
        ):
            keys[cache_key] = _PAGE_CACHE[cache_key]
            return
        url = f"{_gp_const.ESI_BASE_URL}/markets/{rid}/orders/?order_type={ot}&page=1"
        headers = await client.get_headers(url)
        if headers is None:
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
            tasks.append(discover(rid, ot))

    await asyncio.gather(*tasks, return_exceptions=True)
    return keys


async def fetch_orders_detailed(
    regions: list[tuple[str, int]] | None = None,
) -> tuple[dict[int, dict[int, dict]], set[int]]:
    """4 区域实时订单，按 region_id → type_id 组织，并返回完整拉取成功的区域。

    Returns:
        ({region_id: {type_id: {...}}}, complete_regions)
        complete_regions 仅包含买卖两个方向所有页面都成功的区域。
    """

    targets = regions or _gp_const.TRADE_REGIONS
    log.info("发现订单页数...")
    async with APIClient(timeout=120) as client:
        # 必须把 targets 传下去：不传会退回 _gp_const.TRADE_REGIONS，自定义区域（如 02-04 的 PLEX 全域
        # 19000001）拿不到 X-Pages → page_map 全空 → 该区域被当成「完整但零数据」。
        page_map = await discover_pages(client, targets)

        total_reqs = sum(p for p in page_map.values() if p > 0)
        log.info("  共 %s 页，开始拉取...", total_reqs)

        result = {}
        complete_regions: set[int] = set()
        for _name, rid in targets:
            levels: dict[int, dict[str, list[tuple[float, int]]]] = {}
            region_complete = True
            for ot in ("sell", "buy"):
                key = f"{rid}_{ot}"
                pages = page_map.get(key, -1)
                if pages < 0:
                    region_complete = False
                    continue
                if not pages:
                    continue
                data, ok = await _fetch_order_pages_detailed(client, rid, ot, pages)
                if not ok:
                    region_complete = False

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
            if region_complete:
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
