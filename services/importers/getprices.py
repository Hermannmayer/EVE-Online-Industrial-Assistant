"""
市场价格拉取 — 4 大贸易中心订单簿 + 成交量历史

两阶段：
  1. 先拉 /markets/prices/（1次请求，极快）做兜底
  2. 并发拉取 4 区域订单，用真实买卖价覆盖
"""

import asyncio
import bz2
import csv
import io
import json
import os
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import aiohttp
import aiosqlite

from core.constants import TRADE_HUB_IDS
from core.container import get_container
from core.logger import log
from core.paths import market_db_path, progress_file
from domain.market_depth import BUY, SELL, depth_price
from services.esi.client import APIClient
from services.market.price_history import (
    HISTORY_TTL_SECONDS,
    NOT_MODIFIED,
    PRICE_HISTORY_DDL,
    PRICE_HISTORY_INDEX_DDL,
    fetch_history,
)

DATABASE_PATH = market_db_path()
_INITIAL_DATABASE_PATH = DATABASE_PATH


def _db_path() -> str:
    """动态解析市场库路径，同时兼容测试对 DATABASE_PATH 的 monkeypatch。"""
    return DATABASE_PATH if DATABASE_PATH != _INITIAL_DATABASE_PATH else market_db_path()


ESI_BASE_URL = "https://esi.evetech.net/latest"

TRADE_REGIONS = list(TRADE_HUB_IDS.items())

#: 市场历史增量 TTL 的**单一来源**是 `services.market.price_history`（按 ESI 每日 11:05 UTC
#: 的日更点对齐；见 02-07）。这里不再自己定义 12h —— 两套 TTL 是缺陷，不是特性。

#: 市场历史候选里**不属于蓝图产物/材料**的额外 type：PLEX（44992）。
#: 大盘指数要盯它，但它既不是任何蓝图的产物、也不当材料，进不了另外两个集合。
PLEX_TYPE_ID = 44992

#: 官方 **Global PLEX Market** 的 region id（官方名 `GPMR-01`，星座 `GPMC-01`）。
#: 依据 CCP dev blog 2025-07-04
#: （https://developers.eveonline.com/blog/global-plex-market-and-sde-updates）：
#: 「This update adds the new Global PLEX Market region (ID: `19000001`). Third-party
#: developers can use the existing ESI market routes to query the current PLEX orders
#: and history with this new region ID.」
#: 2026-10-11 实测：`/markets/19000001/history/?type_id=44992` → 200，404 条日线
#: （2025-09-01 ~ 2026-10-09，**每行带 volume / order_count**）；同一时刻 4 个贸易中心的
#: 同一端点是空列表 `[]` —— PLEX 自 2025-07-07 起全服统一交易，区域市场里它最后一个
#: 交易日已滚出 ESI 的滚动窗口（约 404 天）。`/latest/markets/19000001/types/` → `[44992]`。
PLEX_REGION_ID = 19000001

#: 「全服统一价」每日快照的建表语句 —— **单一来源**。
#: 为什么还留着它：PLEX 日线的主数据源已经换成 Global PLEX Market region
#: （`PLEX_REGION_ID`）的成交历史，但那个 region 的历史**按天出、且用户可能还没跑过一轮
#: 「更新价格」**；`/markets/prices/`（`fetch_baseline_prices`，1 次请求拿全部 type 的
#: `average_price` / `adjusted_price`，**全服口径**）按天存下来，给 PLEX 序列当**兜底**
#: （读端优先级见 `services.market.market_index_service._load_observations`）。
#: market.db 是可重建缓存，直接建表、不走 `schema_migrations`（与 `price_history` 同先例）。
GLOBAL_PRICE_DDL = """
    CREATE TABLE IF NOT EXISTS global_price_daily (
        type_id INTEGER NOT NULL,
        date TEXT NOT NULL,
        average_price REAL DEFAULT 0,
        adjusted_price REAL DEFAULT 0,
        fetched_at TEXT NOT NULL,
        PRIMARY KEY (type_id, date)
    )
"""

#: 只给**没有区域成交历史**的品种存全服快照。当前只有 PLEX 一个：
#: 它的价格全服统一，区域市场里没有它的历史（见 `PLEX_REGION_ID`）。**不要**把矿物之类加进来 ——
#: 它们有权威的区域成交均价历史（一次能拉 398 天），全服价只有当日一个点，
#: 加进来既浪费行数、又会被当成退路数据源污染指数（见 `_load_global_observations`）。
GLOBAL_PRICE_TYPE_IDS: tuple[int, ...] = (PLEX_TYPE_ID,)

#: `price_history` 里每个 `(type_id, region_id)` 在 SQLite 热库中最多保留的天数。
#: 全量 365 天历史保留在 `database/price_history_parquet/`，SQLite 仅保留 35 天热窗口。
HISTORY_KEEP_DAYS = 35

#: 市场历史的分批大小（照 `services/importers/getitems.py` 的 ESI 补拉骨架）
_HISTORY_BATCH = 100

#: 「可制造物品」窗口读历史时用的**缺省区域**（Jita）。历史本身按「本次更新勾了哪些中心」
#: 全拉（见 `fetch_and_save_histories`）：贸易页要显示两端各自的日成交量，读端会显式传
#: 它当前选的起点/终点区域；这里只给「没有区域语境的读端」一个默认值
#: （`manufacturable_items_bridge` 显式传 JITA_RID，其实也不依赖这个默认）。
HISTORY_REGION_ID = TRADE_HUB_IDS["Jita"]

# 缓存已知页数，下次跳过 page-1 发现环节；带时间戳以便 TTL 失效
_PAGE_CACHE: dict[str, int] = {}
_PAGE_CACHE_TIME: dict[str, float] = {}
_PAGE_CACHE_TTL_SECONDS = 1800


def write_progress(cur: int, total: int, phase: str = ""):
    try:
        fp = progress_file()
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        tmp = f"{fp}.{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"current": cur, "total": total, "phase": phase}, f)
        os.replace(tmp, fp)
    except Exception:
        log.exception("写进度文件失败")


async def init_db():
    """确保 market_prices 和 market_volume_snapshots 表存在（幂等）

    不再 DROP TABLE — 改用 CREATE TABLE IF NOT EXISTS 保留已有价格数据。
    建表语句已含全部列；老库缺列由 schema_migrations 的 mkt 迁移补（v1→v2 即
    adjusted_price）。此处不做 ALTER 兜底 —— 业务代码里的 DDL 会让 schema
    版本记录与真实表结构分叉，且失败时会被宽泛异常吞掉。
    """
    async with aiosqlite.connect(_db_path(), timeout=30) as db:
        await db.execute("PRAGMA busy_timeout=30000")
        await db.execute("""
            CREATE TABLE IF NOT EXISTS market_prices (
                type_id INTEGER NOT NULL,
                region_id INTEGER NOT NULL,
                buy_price REAL,
                sell_price REAL,
                adjusted_price REAL DEFAULT 0.0,
                buy_volume BIGINT DEFAULT 0,
                sell_volume BIGINT DEFAULT 0,
                fetch_time TIMESTAMP NOT NULL DEFAULT (datetime('now')),
                PRIMARY KEY (type_id, region_id)
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS market_volume_snapshots (
                type_id INTEGER NOT NULL,
                region_id INTEGER NOT NULL,
                date TEXT NOT NULL,
                buy_price REAL DEFAULT 0,
                sell_price REAL DEFAULT 0,
                buy_volume BIGINT DEFAULT 0,
                sell_volume BIGINT DEFAULT 0,
                PRIMARY KEY (type_id, region_id, date)
            )
        """)
        # price_history 也在这里确保存在（DDL 单一来源在 services.market.price_history）；
        # etag 列给条件请求用（02-07）。market.db 是可重建缓存，按克制条款第 3 条
        # 允许就地 ALTER；失败只可能是「列已存在」，忽略即可。
        await db.execute(PRICE_HISTORY_DDL)
        try:
            await db.execute("ALTER TABLE price_history ADD COLUMN etag TEXT")
        except Exception:
            # 吞的是「列已存在」这一条（SQLite 无 IF NOT EXISTS 的 ADD COLUMN）；
            # 其它错误（磁盘/锁）会在后续 INSERT 时暴露，不在这里掩盖
            log.debug("services/importers/getprices.py:168 suppressed exception", exc_info=True)
        await db.commit()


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
        data = await client.fetch_raw(f"{ESI_BASE_URL}/markets/prices/")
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
    """用 Global PLEX Market（region `PLEX_REGION_ID`）的真实盘口覆盖 PLEX 兜底价。

    区域市场对 PLEX 的 orders/history 都是 `[]`（2025-07-07 起全服统一交易），真盘口在
    19000001。这里取 `order_type=all` 的全部页（实测 X-Pages=2），用统一深度价函数
    `depth_price` 算买卖价——口径与区域订单完全一致，避免 PLEX 的 sell_price=0 被读端
    当成「无价」（02-04）。

    Returns:
        `{44992: {buy_price, sell_price, buy_volume, sell_volume}}`；
        任一页失败/空盘口 → 返回 `{}`（宁可不覆盖，也不写残缺值）。
    """
    base = f"{ESI_BASE_URL}/markets/{PLEX_REGION_ID}/orders/?order_type=all"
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
        PLEX_TYPE_ID: {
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
        url = f"{ESI_BASE_URL}/markets/{region_id}/orders/?order_type={order_type}&page={p}"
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

    # 拉取全部页面
    pages = list(range(1, total_pages + 1))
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
    targets = targets or TRADE_REGIONS
    keys = {}
    tasks = []

    async def discover(rid: int, ot: str):
        cache_key = f"{rid}_{ot}"
        cached_ts = _PAGE_CACHE_TIME.get(cache_key)
        if cache_key in _PAGE_CACHE and (cached_ts is None or time.time() - cached_ts < _PAGE_CACHE_TTL_SECONDS):
            keys[cache_key] = _PAGE_CACHE[cache_key]
            return
        url = f"{ESI_BASE_URL}/markets/{rid}/orders/?order_type={ot}&page=1"
        headers = await client.get_headers(url)
        if headers is None:
            log.warning("页数发现失败（非 200/限流）: %s", url)
            return
        pages = int(headers.get("X-Pages", 1))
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
    targets = regions or TRADE_REGIONS
    log.info("发现订单页数...")
    async with APIClient(timeout=120) as client:
        # 必须把 targets 传下去：不传会退回 TRADE_REGIONS，自定义区域（如 02-04 的 PLEX 全域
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
                    tid = o["type_id"]
                    side = BUY if o.get("is_buy_order", False) else SELL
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
    async with aiosqlite.connect(_db_path(), timeout=30) as db:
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
    async with aiosqlite.connect(_db_path(), timeout=30) as db:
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


def _history_is_fresh(fetched_at: str | None, cutoff: datetime) -> bool:
    """`fetched_at` 是否落在 TTL 内（缺失/解析失败一律当作过期 → 重拉）。"""
    if not fetched_at:
        return False
    try:
        ts = datetime.fromisoformat(fetched_at)
    except ValueError:
        return False
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=UTC)
    return ts >= cutoff


async def _pending_history_tasks(
    region_ids: list[int], type_ids: set[int], cutoff: datetime
) -> list[tuple[int, int, str | None]]:
    """算出本轮要拉的 `(region_id, type_id)`：没有记录、或记录早于 TTL 的才算；

    完整说明见 docs/dev/module-notes.md 的 services/importers/getprices.py :: _pending_history_tasks 一节。
    """
    pending: list[tuple[int, int, str | None]] = []
    filtered_out = 0
    async with aiosqlite.connect(_db_path(), timeout=30) as db:
        await db.execute("PRAGMA busy_timeout=30000")
        await db.execute(PRICE_HISTORY_DDL)
        await db.execute(PRICE_HISTORY_INDEX_DDL)
        await db.commit()
        for rid in region_ids:
            cursor = await db.execute(
                # SQLite 的 MAX() + 裸列会取「fetched_at 最大那行」的 etag，
                # 正是该 (type,region) 最近一次响应的 ETag（条件请求用，02-07）
                "SELECT type_id, MAX(fetched_at), etag FROM price_history WHERE region_id = ? GROUP BY type_id",
                (rid,),
            )
            rows = await cursor.fetchall()
            await cursor.close()
            fresh: set[int] = set()
            etags: dict[int, str | None] = {}
            have_history: set[int] = set()
            for row in rows:
                try:
                    tid = int(row[0])
                    ts = row[1]
                    tag = row[2] if len(row) > 2 else None
                except (TypeError, ValueError, IndexError):
                    continue
                have_history.add(tid)
                if _history_is_fresh(ts, cutoff):
                    fresh.add(tid)
                elif tag:
                    etags[tid] = str(tag)
            active_cursor = await db.execute(
                "SELECT type_id FROM market_prices WHERE region_id = ? "
                "AND COALESCE(buy_volume, 0) + COALESCE(sell_volume, 0) > 0",
                (rid,),
            )
            active = {int(r[0]) for r in await active_cursor.fetchall()}
            await active_cursor.close()
            keep = (have_history | active) if active else None
            for tid in sorted(type_ids - fresh):
                if keep is not None and tid not in keep:
                    filtered_out += 1
                    continue
                pending.append((rid, tid, etags.get(tid)))
    if filtered_out:
        log.info("市场历史候选过滤：跳过 %s 条「该区域无挂单且无历史」的组合（不发请求）", filtered_out)
    return pending


async def _fetch_history_with_limit(
    client: APIClient, region_id: int, type_id: int, etag: str | None = None
) -> tuple[list[dict] | None | object, str | None]:
    """经 `GLOBAL_ESI_LIMITER` 拉单条市场历史（带 ETag 条件请求，02-07）。

    `price_history.fetch_history(session=…)` 走的是 APIClient 的底层 session，**本身不过限流器**，
    所以这里显式 `limiter.acquire()`，并复用 `APIClient(concurrency=…)` 的并发闸。
    返回 `(data | NOT_MODIFIED | None, 本轮响应头里的新 ETag)`。
    """
    await client.limiter.acquire()
    async with client.semaphore:  # type: ignore[union-attr]
        holder: list = []
        result = await fetch_history(
            type_id,
            region_id,
            session=client.session,
            etag=etag,
            etag_holder=holder,
        )
        new_etag = holder[0] if holder else None
        return result, (str(new_etag) if new_etag else None)


async def _save_histories(entries: dict[tuple[int, int], tuple[list[tuple], str | None]], date_cutoff: str) -> int:
    """批量写入历史：先按 `(type_id, region_id)` 裁掉 `date_cutoff` 之前的行，再 `INSERT OR REPLACE`。

    裁剪放在插入前（`date < ?` 严格小于），把每个产物的历史限制在 `HISTORY_KEEP_DAYS` 窗口内。
    entries 的值是 `(rows, etag)`；etag 写进每行，供下一轮 304 条件请求（02-07）。
    """
    if not entries:
        return 0
    written = 0
    async with aiosqlite.connect(_db_path(), timeout=30) as db:
        await db.execute("PRAGMA busy_timeout=30000")
        for (type_id, region_id), (rows, etag) in entries.items():
            await db.execute(
                "DELETE FROM price_history WHERE type_id = ? AND region_id = ? AND date < ?",
                (type_id, region_id, date_cutoff),
            )
            await db.executemany(
                """
                INSERT OR REPLACE INTO price_history
                (type_id, region_id, date, average, highest, lowest, volume, order_count, fetched_at, etag)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [(*row, etag) for row in rows],
            )
            written += len(rows)
        await db.commit()
    return written


async def _touch_histories(pairs: list[tuple[int, int]], fetched_at: str) -> int:
    """304 命中时只把 `fetched_at` 续到本轮 —— 不重写 410 行行情（省 43KB/条，02-07）。"""
    if not pairs:
        return 0
    async with aiosqlite.connect(_db_path(), timeout=30) as db:
        await db.execute("PRAGMA busy_timeout=30000")
        for type_id, region_id in pairs:
            await db.execute(
                "UPDATE price_history SET fetched_at = ? WHERE type_id = ? AND region_id = ?",
                (fetched_at, type_id, region_id),
            )
        await db.commit()
    return len(pairs)


#: EVE Ref 每日全服市场历史归档 URL 模板
EVEREF_HISTORY_URL = "https://data.everef.net/market-history/{year}/market-history-{date}.csv.bz2"
EVEREF_USER_AGENT = "EVE-Online-Industrial-Assistant/1.0"
SKILL_EXTRACTOR_TYPE_ID = 40519
SKILL_INJECTOR_TYPE_ID = 40520
SMALL_INJECTOR_TYPE_ID = 45635
ALPHA_INJECTOR_TYPE_ID = 46375
_CORE_POOL_LIMIT = 300


def parse_everef_history_csv(bz2_bytes: bytes, target_regions: set[int]) -> list[tuple]:
    """解析 EVE Ref 每日 `.csv.bz2` 市场历史文件并过滤到 `target_regions`。

    CSV 列：`date,region_id,type_id,average,highest,lowest,order_count,volume`。
    返回 `[(type_id, region_id, date, average, highest, lowest, volume, order_count), ...]`。
    """
    if not bz2_bytes or not target_regions:
        return []
    rows: list[tuple] = []
    with bz2.BZ2File(io.BytesIO(bz2_bytes), "rb") as raw:
        with io.TextIOWrapper(raw, encoding="utf-8", newline="") as text:
            reader = csv.DictReader(text)
            for rec in reader:
                try:
                    rid = int(rec["region_id"])
                    if rid not in target_regions:
                        continue
                    tid = int(rec["type_id"])
                    day = str(rec["date"]).strip()[:10]
                    avg = float(rec["average"])
                    high = float(rec.get("highest") or avg)
                    low = float(rec.get("lowest") or avg)
                    vol = int(float(rec.get("volume") or 0))
                    order_count = int(float(rec.get("order_count") or 0))
                except (KeyError, TypeError, ValueError):
                    continue
                if day and avg > 0:
                    rows.append((tid, rid, day, avg, high, low, vol, order_count))
    return rows


async def _missing_everef_dates(region_ids: list[int], days_back: int) -> list[str]:
    """找出最近 `days_back` 天里 `price_history` 覆盖稀疏或缺失的 UTC 日期（升序）。"""
    now = datetime.now(UTC)
    max_offset = 1 if now.hour < 12 else 0
    candidates = [
        (now - timedelta(days=offset)).strftime("%Y-%m-%d")
        for offset in range(max_offset, max(1, int(days_back)) + max_offset)
    ]
    normal_rids = [rid for rid in region_ids if rid != PLEX_REGION_ID]
    missing: list[str] = []
    async with aiosqlite.connect(_db_path(), timeout=30) as db:
        await db.execute("PRAGMA busy_timeout=30000")
        await db.execute(PRICE_HISTORY_DDL)
        await db.execute(PRICE_HISTORY_INDEX_DDL)
        await db.commit()
        for day in candidates:
            sparse = False
            for rid in normal_rids:
                cur = await db.execute(
                    "SELECT COUNT(*) FROM price_history WHERE region_id = ? AND date = ?",
                    (rid, day),
                )
                row = await cur.fetchone()
                await cur.close()
                if int(row[0] if row else 0) < 100:
                    sparse = True
                    break
            if not sparse and PLEX_REGION_ID in region_ids:
                cur = await db.execute(
                    "SELECT COUNT(*) FROM price_history WHERE region_id = ? AND date = ?",
                    (PLEX_REGION_ID, day),
                )
                row = await cur.fetchone()
                await cur.close()
                if int(row[0] if row else 0) < 1:
                    sparse = True
            if sparse:
                missing.append(day)
    missing.sort()
    return missing


async def fetch_history_from_everef(
    region_ids: list[int],
    days_back: int = 14,
    progress_cb: Callable[[int, str], None] | None = None,
) -> int:
    """从 EVE Ref 并发拉取缺失日期的 `.csv.bz2` 全量历史并批量写入 `price_history`。

    任何网络错误只记 warning 并返回 0，绝不抛出，确保 ESI 兜底路径接管。
    """
    if not region_ids:
        return 0
    target_regions = set(region_ids)
    try:
        missing_dates = await _missing_everef_dates(region_ids, days_back)
    except Exception as exc:
        log.warning("EVE Ref 缺失日期检查失败，回退 ESI: %s", exc)
        return 0
    if not missing_dates:
        return 0

    total = len(missing_dates)
    done = 0
    total_written = 0
    fetched_at = datetime.now(UTC).isoformat()
    sem = asyncio.Semaphore(4)
    timeout = aiohttp.ClientTimeout(total=20)
    headers = {"User-Agent": EVEREF_USER_AGENT}

    async def _download_one(session: aiohttp.ClientSession, day: str) -> tuple[str, bytes | None]:
        year = day[:4]
        url = EVEREF_HISTORY_URL.format(year=year, date=day)
        async with sem:
            try:
                async with session.get(url, headers=headers, timeout=timeout) as resp:
                    if resp.status == 404:
                        log.debug("EVE Ref 当日归档暂未发布 (404): %s", url)
                        return day, None
                    if resp.status != 200:
                        log.warning("EVE Ref 下载失败 status=%s url=%s", resp.status, url)
                        return day, None
                    return day, await resp.read()
            except Exception as exc:
                log.warning("EVE Ref 下载异常 day=%s: %s", day, exc)
                return day, None

    try:
        async with aiohttp.ClientSession(trust_env=True) as session:
            tasks = [asyncio.create_task(_download_one(session, d)) for d in missing_dates]
            for fut in asyncio.as_completed(tasks):
                day, blob = await fut
                if blob:
                    try:
                        parsed = parse_everef_history_csv(blob, target_regions)
                    except Exception as exc:
                        log.warning("EVE Ref 解析失败 day=%s: %s", day, exc)
                        parsed = []
                    if parsed:
                        async with aiosqlite.connect(_db_path(), timeout=30) as db:
                            await db.execute("PRAGMA busy_timeout=30000")
                            await db.executemany(
                                """
                                INSERT OR REPLACE INTO price_history
                                (type_id, region_id, date, average, highest, lowest, volume, order_count, fetched_at, etag)
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                                """,
                                [(*row, fetched_at) for row in parsed],
                            )
                            await db.commit()
                        total_written += len(parsed)
                done += 1
                if progress_cb:
                    pct = min(99, int(done / total * 100))
                    progress_cb(pct, f"EVE Ref 极速同步历史 {done}/{total} 天")
    except Exception as exc:
        log.warning("EVE Ref 批量同步异常，回退 ESI: %s", exc)
        return total_written

    log.info("EVE Ref 极速同步完成：%s 天，写入 %s 行", total, total_written)
    return total_written


def _core_priority_type_ids(region_ids: list[int], all_type_ids: set[int]) -> set[int]:
    """构建 Core Priority Pool（<= 300 个 type）：自选/活跃计划/高成交额/PLEX 锚点。"""
    priority: list[int] = [
        SKILL_EXTRACTOR_TYPE_ID,
        SKILL_INJECTOR_TYPE_ID,
        SMALL_INJECTOR_TYPE_ID,
        ALPHA_INJECTOR_TYPE_ID,
    ]
    seen: set[int] = set(priority)

    def _add(tid: int | None) -> None:
        if not tid or len(priority) >= _CORE_POOL_LIMIT:
            return
        t = int(tid)
        if t == PLEX_TYPE_ID or t in seen:
            return
        if (
            not all_type_ids
            or t in all_type_ids
            or t
            in (
                SKILL_EXTRACTOR_TYPE_ID,
                SKILL_INJECTOR_TYPE_ID,
                SMALL_INJECTOR_TYPE_ID,
                ALPHA_INJECTOR_TYPE_ID,
            )
        ):
            seen.add(t)
            priority.append(t)

    db_mgr = get_container().db
    try:
        with db_mgr.connect("user", "bp") as conn:
            has_watch = (
                conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='watchlist'").fetchone()
                is not None
            )
            if has_watch:
                for (tid,) in conn.execute("SELECT type_id FROM watchlist").fetchall():
                    _add(tid)
            has_plans = (
                conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='production_plans'").fetchone()
                is not None
            )
            if has_plans:
                from core.constants import PLAN_ACTIVE_STATUSES
                from services.storage.blueprint_reader import get_blueprint_products

                ph = ",".join("?" * len(PLAN_ACTIVE_STATUSES))
                plans = conn.execute(
                    f"SELECT product_type_id, activity FROM production_plans WHERE status IN ({ph})",
                    tuple(PLAN_ACTIVE_STATUSES),
                ).fetchall()
                has_bp = (
                    conn.execute(
                        "SELECT 1 FROM bp.sqlite_master WHERE type='table' AND name='blueprint_materials'"
                    ).fetchone()
                    is not None
                )
                for prod_id, activity in plans:
                    _add(prod_id)
                    if has_bp and prod_id:
                        act = str(activity or "manufacturing")
                        bp_row = get_blueprint_products(conn, int(prod_id), act)
                        if bp_row:
                            for (mat_id,) in conn.execute(
                                "SELECT material_type_id FROM bp.blueprint_materials "
                                "WHERE blueprint_type_id = ? AND activity = ?",
                                (int(bp_row[0]), act),
                            ).fetchall():
                                _add(mat_id)
    except Exception as exc:
        log.debug("读取核心优先级池 user/bp 失败，降级使用 market_prices: %s", exc)

    if len(priority) < _CORE_POOL_LIMIT and region_ids:
        try:
            with db_mgr.connect("mkt") as mconn:
                ph = ",".join("?" * len(region_ids))
                rows = mconn.execute(
                    f"""SELECT type_id, MAX(COALESCE(sell_price, 0) * COALESCE(sell_volume, 0)) AS est_val
                        FROM market_prices
                        WHERE region_id IN ({ph})
                        GROUP BY type_id
                        ORDER BY est_val DESC
                        LIMIT ?""",
                    (*region_ids, _CORE_POOL_LIMIT * 2),
                ).fetchall()
                for tid, _val in rows:
                    if len(priority) >= _CORE_POOL_LIMIT:
                        break
                    _add(tid)
        except Exception as exc:
            log.debug("读取 market_prices 高成交额物品失败: %s", exc)

    return set(priority[:_CORE_POOL_LIMIT])


def _material_type_ids() -> set[int]:
    """被制造/反应蓝图当材料用的 type（实测 1646 个 distinct）。

    这些 type 自己没有 `blueprint_products` 行 —— 单看产物集合会漏掉它们，
    而「大盘指数 / 材料走势」要的正是它们的历史。一条 `DISTINCT` 查询即可
    （结果只有千余行，不需要用 `IN (...)` 分批）。
    """
    with get_container().db.connect("bp") as conn:
        rows = conn.execute(
            "SELECT DISTINCT material_type_id FROM blueprint_materials WHERE activity IN ('manufacturing', 'reaction')"
        ).fetchall()
    return {int(r[0]) for r in rows if r[0] is not None}


async def fetch_and_save_histories(
    regions: list[tuple[str, int]],
    progress_cb: Callable[[int, str], None] | None = None,
    *,
    use_everef: bool = True,
    full_scan: bool = False,
) -> int:
    """按 TTL 增量拉取「产物 ∪ 材料」+「PLEX 全域」的市场历史，写入 market.db.price_history。

    完整说明见 docs/dev/module-notes.md 的 services/importers/getprices.py :: fetch_and_save_histories 一节。
    """
    region_ids = [rid for _, rid in regions]
    if not region_ids:
        log.info("本次没有要更新的区域，跳过市场历史拉取")
        return 0

    everef_written = 0
    if use_everef:
        everef_regions = list(dict.fromkeys([*region_ids, PLEX_REGION_ID]))
        everef_written = await fetch_history_from_everef(everef_regions, days_back=14, progress_cb=progress_cb)

    repo = get_container().blueprint_repo
    type_ids = set(repo.get_all_product_ids("manufacturing"))
    type_ids |= set(repo.get_all_product_ids("reaction"))
    type_ids |= _material_type_ids()
    if not type_ids:
        log.warning("蓝图库里没有可制造/反应产物及其材料，跳过市场历史拉取")
        return everef_written
    # PLEX 不属于「贸易中心的候选集」，它走上面的全域 region 单独一条任务
    type_ids.discard(PLEX_TYPE_ID)

    if not full_scan:
        pool = _core_priority_type_ids(region_ids, type_ids)
        if pool:
            log.info("市场历史 ESI 补拉限定核心优先级池：%s 个物品（原 %s 个）", len(pool), len(type_ids))
            type_ids = pool

    now = datetime.now(UTC)
    cutoff = now - timedelta(seconds=HISTORY_TTL_SECONDS)
    pending = await _pending_history_tasks(region_ids, type_ids, cutoff)
    # PLEX 全域历史：与贸易中心同一条 TTL/写入通道，只是 region 换成 19000001
    pending.extend(await _pending_history_tasks([PLEX_REGION_ID], {PLEX_TYPE_ID}, cutoff))
    if not pending:
        log.info(
            "市场历史均在 TTL（%s 小时）内，本轮 0 请求（%s 个 type × %s 个区域 + PLEX 全域）",
            HISTORY_TTL_SECONDS // 3600,
            len(type_ids),
            len(region_ids),
        )
        if progress_cb:
            progress_cb(100, "市场历史已是最新")
        return everef_written

    total = len(pending)
    considered = len(type_ids) * len(region_ids) + 1  # +1 = PLEX 全域任务
    log.info(
        "市场历史待拉取 %s 条（%s 个 type × %s 个区域 + PLEX 全域 1 条；TTL 命中或过滤后跳过 %s 条）",
        total,
        len(type_ids),
        len(region_ids),
        considered - total,
    )
    fetched_at = now.isoformat()
    date_cutoff = (now - timedelta(days=HISTORY_KEEP_DAYS)).strftime("%Y-%m-%d")
    written = 0
    not_modified = 0
    empty_skipped = 0
    done = 0
    # APIClient 自带全局限流（GLOBAL_ESI_LIMITER，20 req/s）+ 并发闸 + 429 重试
    async with APIClient(concurrency=10, timeout=30) as client:
        for start in range(0, total, _HISTORY_BATCH):
            batch = pending[start : start + _HISTORY_BATCH]

            async def _run_item(rid: int, tid: int, etag: str | None):
                try:
                    return rid, tid, await _fetch_history_with_limit(client, rid, tid, etag), None
                except BaseException as err:
                    return rid, tid, None, err

            tasks = [asyncio.create_task(_run_item(rid, tid, etag)) for rid, tid, etag in batch]
            entries: dict[tuple[int, int], tuple[list[tuple], str | None]] = {}
            touched: list[tuple[int, int]] = []
            for fut in asyncio.as_completed(tasks):
                rid, tid, outcome, exc = await fut
                done += 1
                if progress_cb and (done % 10 == 0 or done == total):
                    progress_cb(min(100, int(done / total * 100)), f"拉取市场历史 {done}/{total}")
                if exc is not None:
                    log.warning("市场历史拉取异常，跳过 type=%s region=%s: %s", tid, rid, exc)
                    continue
                if outcome is None:
                    continue
                result, new_etag = outcome
                if result is NOT_MODIFIED:
                    # 304：行情一行没变，只续 fetched_at（下一轮 TTL 从这里算）
                    touched.append((tid, rid))
                    continue
                if not result:
                    empty_skipped += 1
                    log.debug("市场历史为空/404，跳过 type=%s region=%s", tid, rid)
                    continue
                if not isinstance(result, list):
                    log.warning("市场历史返回类型异常，跳过 type=%s region=%s: %r", tid, rid, type(result))
                    continue
                try:
                    rows = [
                        (
                            tid,
                            rid,
                            e["date"],
                            e["average"],
                            e.get("highest", e["average"]),
                            e.get("lowest", e["average"]),
                            int(e.get("volume", 0)),
                            int(e.get("order_count", 0)),
                            fetched_at,
                        )
                        for e in result
                    ]
                except (KeyError, TypeError, ValueError):
                    log.warning("市场历史数据格式异常，跳过 type=%s region=%s", tid, rid)
                    continue
                entries[(tid, rid)] = (rows, new_etag)
            written += await _save_histories(entries, date_cutoff)
            not_modified += await _touch_histories(touched, fetched_at)
    log.info(
        "市场历史写入 %s 行（EVE Ref %s 行；304 命中 %s 条；空/404 跳过 %s 条；本轮 ESI 请求 %s 条）",
        written,
        everef_written,
        not_modified,
        empty_skipped,
        total,
    )
    return everef_written + written


async def save_global_price_snapshot(baseline: dict[int, dict], day: str | None = None) -> int:
    """把 `/markets/prices/` 的**全服统一价**按天存一条（只存锚定集合）。

    PLEX 的权威日线在 Global PLEX Market region（`PLEX_REGION_ID`）的成交历史里，
    这张表只是**兜底**：那个 region 的历史还没拉过时，PLEX 的序列仍有当日一个点
    （读端优先级见 `services.market.market_index_service._load_observations`）。

    Returns:
        实际写入的行数（`baseline` 里没有锚定 type 时返回 0）。
    """
    if not baseline:
        return 0
    today = day or datetime.now(UTC).strftime("%Y-%m-%d")
    now = datetime.now(UTC).isoformat()
    rows = [
        (
            tid,
            today,
            float(baseline[tid].get("buy_price") or 0.0),
            float(baseline[tid].get("adjusted_price") or 0.0),
            now,
        )
        for tid in GLOBAL_PRICE_TYPE_IDS
        if baseline.get(tid)
    ]
    if not rows:
        return 0
    async with aiosqlite.connect(_db_path(), timeout=30) as db:
        await db.execute("PRAGMA busy_timeout=30000")
        await db.execute(GLOBAL_PRICE_DDL)
        await db.executemany(
            "INSERT OR REPLACE INTO global_price_daily "
            "  (type_id, date, average_price, adjusted_price, fetched_at) VALUES (?, ?, ?, ?, ?)",
            rows,
        )
        await db.commit()
    return len(rows)


async def main(
    regions: list[tuple[str, int]] | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> dict:
    def _stopped() -> bool:
        return bool(should_stop and should_stop())

    t0 = datetime.now()
    regions = regions or TRADE_REGIONS
    region_names = [n for n, _ in regions]
    log.info(f"=== 价格拉取: {', '.join(region_names)} ===")
    log.debug("初始化数据库...")
    await init_db()

    if _stopped():
        log.info("价格更新已取消（初始化后）")
        return {
            "ok": False,
            "cancelled": True,
            "regions": region_names,
            "complete_regions": [],
            "failed_regions": list(region_names),
            "written": 0,
        }

    write_progress(1, 5, pm := "获取基准价格(/markets/prices/)...")
    if progress_cb:
        progress_cb(10, pm)
    baseline = await fetch_baseline_prices()
    log.info(f"  基准价格: {len(baseline)} 个物品")
    # PLEX 真实盘口（全域 region 19000001）覆盖 baseline 里的 PLEX 兜底价：
    # 区域订单对 PLEX 恒空，不覆盖的话 sell_price 只能是 adjusted/average 兜底（02-04）。
    # 失败不连累价格更新：保留 baseline，后续读端仍能用 history@19000001。
    try:
        plex_book = await fetch_plex_global_book()
        if plex_book and baseline.get(PLEX_TYPE_ID):
            baseline[PLEX_TYPE_ID].update(plex_book[PLEX_TYPE_ID])
            log.info(
                "  PLEX 全域盘口: 卖 %s / 买 %s（成交量 %s/%s）",
                plex_book[PLEX_TYPE_ID]["sell_price"],
                plex_book[PLEX_TYPE_ID]["buy_price"],
                plex_book[PLEX_TYPE_ID]["sell_volume"],
                plex_book[PLEX_TYPE_ID]["buy_volume"],
            )
    except Exception:
        # 吞的是「PLEX 盘口这一步的任何异常」——它只是给 PLEX 行补真实买卖价的附加数据源，
        # baseline/history 都已拿到，不能连累整次价格更新
        log.exception("PLEX 全域盘口拉取失败（保留 baseline 兜底价）")
    # 全服统一价每日快照（PLEX 序列的**兜底**数据源，主源是 19000001 的成交历史）：
    # 1 次请求已经拉过，这里只写锚定集合那几行；失败同样不连累价格更新
    try:
        await save_global_price_snapshot(baseline)
    except Exception:
        # 吞的是「写全服快照的任何异常」（磁盘/SQLite）—— 它只是大盘 PLEX 锚的附加数据源
        log.exception("全服统一价快照写入失败（不影响本次价格更新）")

    if _stopped():
        log.info("价格更新已取消（订单簿拉取前）")
        return {
            "ok": False,
            "cancelled": True,
            "regions": region_names,
            "complete_regions": [],
            "failed_regions": list(region_names),
            "written": 0,
        }

    write_progress(2, 5, pm := "拉取实时订单簿...")
    if progress_cb:
        progress_cb(30, pm)
    order_prices, complete_regions = await fetch_orders_detailed(regions)
    failed_regions = [name for name, rid in regions if rid not in complete_regions]

    if regions and not complete_regions:
        write_progress(5, 5, "失败")
        raise RuntimeError(f"所有目标区域订单簿均拉取失败：{', '.join(failed_regions)}")

    if _stopped():
        log.info("价格更新已取消（写库前）")
        return {
            "ok": False,
            "cancelled": True,
            "regions": region_names,
            "complete_regions": sorted(complete_regions),
            "failed_regions": failed_regions,
            "written": 0,
        }

    write_progress(3, 5, pm := "写入数据库...")
    if progress_cb:
        progress_cb(70, pm)
    cnt = await save_prices(baseline, order_prices, [rid for _, rid in regions], complete_regions)
    log.info(f"  写入 {cnt} 条")

    # 成交量快照只接「完整拉取成功」的区域（02-06）：部分失败的区域若写快照，当日
    # 成交量/挂单量会被残缺页覆盖，且与 save_prices 保留旧价的处置口径不一致。
    snapshot_regions = _complete_regions_only(order_prices, complete_regions)
    if snapshot_regions:
        await save_snapshot(snapshot_regions)
    elif order_prices:
        log.warning("  所有区域订单均不完整，跳过当日成交量快照写入（保留旧快照）")

    # 市场历史（日订单量/日成交量）—— 独立一步，**失败绝不能让整次价格更新失败**：
    # 它只是个可有可无的附加数据源，而订单簿价格已经写完了。
    if not _stopped():
        write_progress(4, 5, "拉取市场历史...")
        try:
            await fetch_and_save_histories(regions, progress_cb)
        except Exception:
            # 吞的是「历史这一步的任何异常」——蓝图库缺失、TTL 查询失败、磁盘错误都算：
            # 订单簿价格已经写完了，历史只是附加数据源（日订单量/日成交量），不能连累整次更新
            log.exception("市场历史拉取失败（不影响本次价格更新）")

    elapsed = (datetime.now() - t0).total_seconds()
    write_progress(5, 5, "完成")
    log.info(f"Done! {elapsed:.0f} seconds")
    for rid, items in sorted(order_prices.items()):
        name = {v: k for k, v in TRADE_REGIONS}.get(rid, str(rid))
        log.info(f"  {name} (id={rid}): {len(items)} items")
    return {
        "ok": True,
        "cancelled": _stopped(),
        "regions": region_names,
        "complete_regions": sorted(complete_regions),
        "failed_regions": failed_regions,
        "written": cnt,
        "elapsed_s": round(elapsed, 2),
    }


async def fetch_baseline_only(progress_cb: Callable[[int, str], None] | None = None):
    """快速基础价格兜底 — 仅拉 /markets/prices/（1 次请求）。

    完整订单簿由主窗口后台更新（PriceUpdateWorker）负责；初始化只在全新安装
    （market_prices 为空）时调用本函数，让用户先有兜底价格数据。
    baseline 为空（网络失败）时仅告警返回——价格仍由后台更新补全。
    """
    t0 = datetime.now()
    if progress_cb:
        progress_cb(0, "获取基准价格...")
    await init_db()
    baseline = await fetch_baseline_prices()
    if not baseline:
        log.warning("基准价格拉取失败，跳过（后台价格更新会补全）")
        return
    order_prices = {rid: baseline for _, rid in TRADE_REGIONS}
    cnt = await save_prices(baseline, order_prices, [rid for _, rid in TRADE_REGIONS])
    if progress_cb:
        progress_cb(100, f"基准价格已写入 {cnt} 条")
    log.info(f"基础价格兜底完成: {cnt} 条（{(datetime.now() - t0).total_seconds():.0f}s）")


def run_price_update(
    regions: list[str] | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
):
    """
    运行价格更新。

    Args:
        regions: 要更新的区域名称列表，如 ['Jita', 'Amarr']
                 None 或空列表则更新全部四大贸易中心
        progress_cb: 可选进度回调 `(pct, 文案)`，pct 为 0-100 的整数。
                     默认 None —— 既有调用方（初始化向导、CLI）不受影响
        should_stop: 可选取消谓词，返回 True 时在下一阶段前中止。
    """
    try:
        target_regions = [(name, rid) for name, rid in TRADE_REGIONS if not regions or name in regions]
        return asyncio.run(main(target_regions, progress_cb, should_stop=should_stop))
    except KeyboardInterrupt:
        log.warning("用户中断")
        return {
            "ok": False,
            "cancelled": True,
            "regions": [],
            "complete_regions": [],
            "failed_regions": [],
            "written": 0,
        }


if __name__ == "__main__":
    run_price_update()
