"""
市场价格拉取 — 4 大贸易中心订单簿 + 成交量历史

两阶段：
  1. 先拉 /markets/prices/（1次请求，极快）做兜底
  2. 并发拉取 4 区域订单，用真实买卖价覆盖
"""
# ruff: noqa: E402

import asyncio
import json
import os
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import aiosqlite

from core.constants import TRADE_HUB_IDS
from core.container import get_container as get_container
from core.logger import log
from core.paths import market_db_path, progress_file
from services.esi.client import APIClient as APIClient
from services.market.price_history import (
    HISTORY_TTL_SECONDS,
    NOT_MODIFIED,
    PRICE_HISTORY_DDL,
)
from services.market.price_history import (
    fetch_history as fetch_history,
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


MARKET_PRICES_DDL = """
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
"""

MARKET_VOLUME_SNAPSHOTS_DDL = """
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
"""


async def init_db():
    """确保 market_prices 和 market_volume_snapshots 表存在（幂等）

    不再 DROP TABLE — 改用 CREATE TABLE IF NOT EXISTS 保留已有价格数据。
    建表语句已含全部列；老库缺列由 schema_migrations 的 mkt 迁移补（v1→v2 即
    adjusted_price）。此处不做 ALTER 兜底 —— 业务代码里的 DDL 会让 schema
    版本记录与真实表结构分叉，且失败时会被宽泛异常吞掉。
    """
    async with aiosqlite.connect(_db_path(), timeout=30) as db:
        await db.execute("PRAGMA busy_timeout=30000")
        await db.execute(MARKET_PRICES_DDL)
        await db.execute(MARKET_VOLUME_SNAPSHOTS_DDL)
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


#: EVE Ref 每日全服市场历史归档 URL 模板
EVEREF_HISTORY_URL = "https://data.everef.net/market-history/{year}/market-history-{date}.csv.bz2"
EVEREF_USER_AGENT = "EVE-Online-Industrial-Assistant/1.0"
SKILL_EXTRACTOR_TYPE_ID = 40519
SKILL_INJECTOR_TYPE_ID = 40520
SMALL_INJECTOR_TYPE_ID = 45635
ALPHA_INJECTOR_TYPE_ID = 46375
_CORE_POOL_LIMIT = 300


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
    order_prices, complete_regions = await fetch_orders_detailed(
        regions,
        progress_cb=progress_cb,
        should_stop=should_stop,
    )
    failed_regions = [name for name, rid in regions if rid not in complete_regions]

    if _stopped():
        log.info("价格更新已取消（订单簿拉取期间）")
        return {
            "ok": False,
            "cancelled": True,
            "regions": region_names,
            "complete_regions": sorted(complete_regions),
            "failed_regions": failed_regions,
            "written": 0,
        }

    if regions and not complete_regions:
        write_progress(5, 5, "失败")
        raise RuntimeError(f"所有目标区域订单簿均拉取失败：{', '.join(failed_regions)}")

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
            await fetch_and_save_histories(regions, progress_cb, should_stop=should_stop)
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


async def fetch_and_save_histories(
    regions: list[tuple[str, int]],
    progress_cb: Callable[[int, str], None] | None = None,
    *,
    use_everef: bool = True,
    full_scan: bool = False,
    should_stop: Callable[[], bool] | None = None,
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
            if should_stop is not None and should_stop():
                log.info("市场历史补拉已取消（已完成 %s/%s）", done, total)
                break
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


# 显式 re-export 原有公开与半公开符号，保持 Facade 与 monkeypatch 兼容
from .getprices_history import (  # noqa: E402
    _core_priority_type_ids as _core_priority_type_ids,
)
from .getprices_history import (
    _fetch_history_with_limit as _fetch_history_with_limit,
)
from .getprices_history import (
    _history_is_fresh as _history_is_fresh,
)
from .getprices_history import (
    _material_type_ids as _material_type_ids,
)
from .getprices_history import (
    _missing_everef_dates as _missing_everef_dates,
)
from .getprices_history import (
    _pending_history_tasks as _pending_history_tasks,
)
from .getprices_history import (
    _save_histories as _save_histories,
)
from .getprices_history import (
    _touch_histories as _touch_histories,
)
from .getprices_history import (
    fetch_history_from_everef as fetch_history_from_everef,
)
from .getprices_history import (
    parse_everef_history_csv as parse_everef_history_csv,
)
from .getprices_orders import (  # noqa: E402
    _complete_regions_only as _complete_regions_only,
)
from .getprices_orders import (
    _fetch_order_pages_detailed as _fetch_order_pages_detailed,
)
from .getprices_orders import (
    discover_pages as discover_pages,
)
from .getprices_orders import (
    fetch_baseline_prices as fetch_baseline_prices,
)
from .getprices_orders import (
    fetch_order_pages as fetch_order_pages,
)
from .getprices_orders import (
    fetch_orders as fetch_orders,
)
from .getprices_orders import (
    fetch_orders_detailed as fetch_orders_detailed,
)
from .getprices_orders import (
    fetch_plex_global_book as fetch_plex_global_book,
)
from .getprices_orders import (
    save_prices as save_prices,
)
from .getprices_orders import (
    save_snapshot as save_snapshot,
)
