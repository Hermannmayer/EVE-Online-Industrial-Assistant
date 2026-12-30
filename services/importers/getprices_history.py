"""市场历史成交增量拉取、EVE Ref 归档导入与落库（由 getprices.py 拆分）。"""

from __future__ import annotations

import asyncio
import bz2
import csv
import io
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import aiohttp
import aiosqlite

from core.container import get_container
from core.logger import log
from services.esi.client import APIClient
from services.importers import getprices_constants as _gp_const
from services.market.price_history import fetch_history
from services.market.price_history_ddl import PRICE_HISTORY_DDL, PRICE_HISTORY_INDEX_DDL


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
    async with aiosqlite.connect(_gp_const.get_market_db_path(), timeout=30) as db:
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
    所以这里显式 `limiter.acquire()`，并复用 `_mod.APIClient(concurrency=…)` 的并发闸。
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

    裁剪放在插入前（`date < ?` 严格小于），把每个产物的历史限制在 `_gp_const.HISTORY_KEEP_DAYS` 窗口内。
    entries 的值是 `(rows, etag)`；etag 写进每行，供下一轮 304 条件请求（02-07）。
    """

    if not entries:
        return 0
    written = 0
    async with aiosqlite.connect(_gp_const.get_market_db_path(), timeout=30) as db:
        await db.execute("PRAGMA busy_timeout=30000")
        for (type_id, region_id), (rows, etag) in entries.items():
            await db.execute(
                "DELETE FROM price_history WHERE type_id = ? AND region_id = ? AND date < ?",
                (type_id, region_id, date_cutoff),
            )
            kept_rows = [(*row, etag) for row in rows if str(row[2]) >= date_cutoff]
            if not kept_rows and rows:
                kept_rows = [(*max(rows, key=lambda r: str(r[2])), etag)]
            if kept_rows:
                await db.executemany(
                    """
                    INSERT OR REPLACE INTO price_history
                    (type_id, region_id, date, average, highest, lowest, volume, order_count, fetched_at, etag)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    kept_rows,
                )
            written += len(kept_rows)
        await db.commit()
    return written


async def _touch_histories(pairs: list[tuple[int, int]], fetched_at: str) -> int:
    """304 命中时只把 `fetched_at` 续到本轮 —— 不重写 410 行行情（省 43KB/条，02-07）。"""

    if not pairs:
        return 0
    async with aiosqlite.connect(_gp_const.get_market_db_path(), timeout=30) as db:
        await db.execute("PRAGMA busy_timeout=30000")
        for type_id, region_id in pairs:
            await db.execute(
                "UPDATE price_history SET fetched_at = ? WHERE type_id = ? AND region_id = ?",
                (fetched_at, type_id, region_id),
            )
        await db.commit()
    return len(pairs)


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
    normal_rids = [rid for rid in region_ids if rid != _gp_const.PLEX_REGION_ID]
    missing: list[str] = []
    async with aiosqlite.connect(_gp_const.get_market_db_path(), timeout=30) as db:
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
            if not sparse and _gp_const.PLEX_REGION_ID in region_ids:
                cur = await db.execute(
                    "SELECT COUNT(*) FROM price_history WHERE region_id = ? AND date = ?",
                    (_gp_const.PLEX_REGION_ID, day),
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
    headers = {"User-Agent": _gp_const.EVEREF_USER_AGENT}

    async def _download_one(session: aiohttp.ClientSession, day: str) -> tuple[str, bytes | None]:
        year = day[:4]
        url = _gp_const.EVEREF_HISTORY_URL.format(year=year, date=day)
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
                        async with aiosqlite.connect(_gp_const.get_market_db_path(), timeout=30) as db:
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
        _gp_const.SKILL_EXTRACTOR_TYPE_ID,
        _gp_const.SKILL_INJECTOR_TYPE_ID,
        _gp_const.SMALL_INJECTOR_TYPE_ID,
        _gp_const.ALPHA_INJECTOR_TYPE_ID,
    ]
    seen: set[int] = set(priority)

    def _add(tid: int | None) -> None:
        if not tid or len(priority) >= _gp_const._CORE_POOL_LIMIT:
            return
        t = int(tid)
        if t == _gp_const.PLEX_TYPE_ID or t in seen:
            return
        if (
            not all_type_ids
            or t in all_type_ids
            or t
            in (
                _gp_const.SKILL_EXTRACTOR_TYPE_ID,
                _gp_const.SKILL_INJECTOR_TYPE_ID,
                _gp_const.SMALL_INJECTOR_TYPE_ID,
                _gp_const.ALPHA_INJECTOR_TYPE_ID,
            )
        ):
            seen.add(t)
            priority.append(t)

    db_mgr = get_container().db
    try:
        with db_mgr.connect("user", "bp") as conn:
            watch_tbl = (
                "watchlist_items"
                if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='watchlist_items'").fetchone()
                is not None
                else (
                    "watchlist"
                    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='watchlist'").fetchone()
                    is not None
                    else ""
                )
            )
            if watch_tbl:
                for (tid,) in conn.execute(f"SELECT type_id FROM {watch_tbl}").fetchall():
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

    if len(priority) < _gp_const._CORE_POOL_LIMIT and region_ids:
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
                    (*region_ids, _gp_const._CORE_POOL_LIMIT * 2),
                ).fetchall()
                for tid, _val in rows:
                    if len(priority) >= _gp_const._CORE_POOL_LIMIT:
                        break
                    _add(tid)
        except Exception as exc:
            log.debug("读取 market_prices 高成交额物品失败: %s", exc)

    return set(priority[: _gp_const._CORE_POOL_LIMIT])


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
