"""
公开合同拉取 — 4 大贸易中心公开合同 + 合同内物品

ESI 端点：
  GET /contracts/public/{region_id}/  — 分页，每页 500 条
  GET /contracts/public/items/{contract_id}/  — 合同内物品详情

两阶段：
  1. 并发拉取各区域的合同列表（分页）
  2. 对每个合同并发拉取其物品列表
  3. 批量写入数据库
"""

import asyncio
import inspect
import sqlite3
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime

import aiohttp
import aiosqlite

from core.constants import TRADE_HUB_IDS
from core.logger import log
from core.paths import market_db_path
from services.esi.client import GLOBAL_ESI_LIMITER, APIClient

DATABASE_PATH = market_db_path()
_INITIAL_DATABASE_PATH = DATABASE_PATH


def _db_path() -> str:
    """动态解析市场库路径，同时兼容测试对 DATABASE_PATH 的 monkeypatch。"""
    return DATABASE_PATH if DATABASE_PATH != _INITIAL_DATABASE_PATH else market_db_path()


ESI_BASE_URL = "https://esi.evetech.net/latest"

TRADE_REGIONS = list(TRADE_HUB_IDS.items())

# 合同类型映射
CONTRACT_TYPE_MAP = {
    "item_exchange": "物品交换",
    "auction": "拍卖",
    "courier": "运输",
}


async def init_db():
    """初始化合同相关数据库表。

    合同表是 market.db 里的**可重建缓存**（全部字段都能按星域从 ESI 重新拉回来，无任何
    用户产生数据），所以按克制条款第 3 条不进 `schema_migrations.py`，表结构变了直接重建。

    旧结构（含 `status`/`availability` 两个死列、`days_completed`、`run`）与现结构不兼容，
    而 `CREATE TABLE IF NOT EXISTS` 改不了已存在的表 —— 判到旧结构就整表重建。
    **守卫是条件式而非无条件 DROP**：`init_db()` 每次拉取都会调，无条件 DROP 会把刚拉到的
    列表和物品一并抹掉。
    """
    async with aiosqlite.connect(_db_path(), timeout=30) as db:
        await db.execute("PRAGMA busy_timeout=30000")
        if await _contract_tables_are_stale(db):
            log.info("  合同表为旧结构，重建")
            await db.execute("DROP TABLE IF EXISTS contract_items")
            await db.execute("DROP TABLE IF EXISTS public_contracts")

        await db.execute("""
            CREATE TABLE IF NOT EXISTS public_contracts (
                contract_id INTEGER PRIMARY KEY,
                region_id INTEGER NOT NULL,
                type TEXT NOT NULL,
                title TEXT,
                price REAL DEFAULT 0,
                buyout REAL DEFAULT 0,
                reward REAL DEFAULT 0,
                collateral REAL DEFAULT 0,
                volume REAL DEFAULT 0,
                days_to_complete INTEGER DEFAULT 0,
                issuer_id INTEGER,
                issuer_corporation_id INTEGER,
                date_issued TEXT,
                date_expired TEXT,
                start_location_id INTEGER,
                end_location_id INTEGER,
                for_corporation INTEGER DEFAULT 0,
                fetch_time TEXT NOT NULL,
                items_fetched_at TEXT
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS contract_items (
                contract_id INTEGER NOT NULL,
                record_id INTEGER NOT NULL,
                item_id INTEGER,
                type_id INTEGER NOT NULL,
                quantity INTEGER NOT NULL,
                is_blueprint_copy INTEGER DEFAULT 0,
                is_included INTEGER DEFAULT 1,
                material_efficiency INTEGER DEFAULT 0,
                time_efficiency INTEGER DEFAULT 0,
                runs INTEGER DEFAULT 1,
                PRIMARY KEY (contract_id, record_id)
            )
        """)
        # 发布者名字 —— ESI 的合同端点只给 `issuer_id`，名字得另问 `/universe/names/`。
        # 独立小表而不是给 `public_contracts` 加列：不碰 3.5 万行表的 upsert，且同一发布者
        # 跨星域、跨合同复用（一份合同一行会重复存几万次同一个名字）。
        await db.execute("""
            CREATE TABLE IF NOT EXISTS contract_issuers (
                issuer_id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                fetched_at TEXT NOT NULL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS contract_bids (
                contract_id INTEGER NOT NULL,
                bid_id INTEGER NOT NULL,
                amount REAL NOT NULL DEFAULT 0,
                date_bid TEXT NOT NULL DEFAULT '',
                PRIMARY KEY (contract_id, bid_id)
            )
        """)
        # 索引
        await db.execute("CREATE INDEX IF NOT EXISTS idx_contracts_region ON public_contracts(region_id)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_contracts_type ON public_contracts(type)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_contracts_expired ON public_contracts(date_expired)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_contracts_fetched ON public_contracts(items_fetched_at)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_items_type ON contract_items(type_id)")
        await db.execute("CREATE INDEX IF NOT EXISTS idx_contract_bids_cid ON contract_bids(contract_id)")
        await db.commit()
    log.info("  合同数据库表已就绪")


#: 现结构独有的列 —— 旧表缺它，用作「该重建」的判据。
_SCHEMA_MARKER_COLUMN = "buyout"


async def _contract_tables_are_stale(db: aiosqlite.Connection) -> bool:
    """已有 public_contracts 表但缺现结构标记列 → 是旧结构，需要重建。"""
    cur = await db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='public_contracts'")
    if await cur.fetchone() is None:
        return False  # 表不存在，直接建新的
    cur = await db.execute("PRAGMA table_info(public_contracts)")
    cols = {row[1] for row in await cur.fetchall()}
    return _SCHEMA_MARKER_COLUMN not in cols


def _parse_x_pages(headers: object) -> int:
    """安全解析 HTTP 响应头中的 X-Pages，兼容大小写与异常值。"""
    if not headers or not hasattr(headers, "get"):
        return 1
    raw = headers.get("X-Pages")
    if raw is None:
        raw = headers.get("x-pages")
    try:
        return max(1, int(str(raw).strip()))
    except (TypeError, ValueError):
        return 1


async def _fetch_contract_pages_detailed(session, region_id: int) -> tuple[list[dict], bool]:
    """拉取一个区域的全部公开合同（分页）。

    兼容 aiohttp.ClientSession 与 services.esi.client.APIClient。
    Returns:
        (contracts, complete)：complete=False 表示列表拉取不完整。
    """
    all_contracts: list[dict] = []
    complete = True
    url = f"{ESI_BASE_URL}/contracts/public/{region_id}/"
    has_fetch_state = isinstance(session, APIClient) or inspect.iscoroutinefunction(
        getattr(session, "fetch_state", None)
    )
    has_fetch_raw = inspect.iscoroutinefunction(getattr(session, "fetch_raw", None))
    is_api_client = has_fetch_state or has_fetch_raw

    if has_fetch_state:
        status, data, headers = await session.fetch_state(f"{url}?page=1")
        if status != 200 or data is None:
            log.warning(f"  区域 {region_id} 合同请求失败: HTTP {status}")
            return [], False
        total_pages = _parse_x_pages(headers)
    elif has_fetch_raw:
        headers = await session.get_headers(f"{url}?page=1")
        if headers is None:
            log.warning(f"  区域 {region_id} 合同请求失败: 页数探测失败")
            return [], False
        total_pages = _parse_x_pages(headers)
        data = await session.fetch_raw(f"{url}?page=1")
    else:
        await GLOBAL_ESI_LIMITER.acquire()
        async with session.get(url, params={"page": 1}) as resp:
            if resp.status != 200:
                log.warning(f"  区域 {region_id} 合同请求失败: HTTP {resp.status}")
                return [], False
            total_pages = _parse_x_pages(resp.headers)
            data = await resp.json()
    if not isinstance(data, list):
        return [], False
    all_contracts.extend(c for c in data if isinstance(c, dict) and "contract_id" in c)

    if total_pages <= 1:
        return all_contracts, complete

    # 并发拉取剩余页面
    sem = asyncio.Semaphore(20)

    async def get_page(p: int):
        nonlocal complete
        async with sem:
            try:
                if is_api_client:
                    data = await session.fetch_raw(f"{url}?page={p}")
                else:
                    await GLOBAL_ESI_LIMITER.acquire()
                    async with session.get(url, params={"page": p}) as resp:
                        data = await resp.json() if resp.status == 200 else None
                if isinstance(data, list):
                    return [c for c in data if isinstance(c, dict) and "contract_id" in c]
                complete = False
            except Exception:
                log.exception("拉取合同页 %d 失败", p)
                complete = False
        return []

    # 分批拉取，每批 10 页
    for batch_start in range(2, total_pages + 1, 10):
        batch_end = min(batch_start + 10, total_pages + 1)
        pages = list(range(batch_start, batch_end))
        results = await asyncio.gather(*[get_page(p) for p in pages])
        for r in results:
            if r:
                all_contracts.extend(r)

    return all_contracts, complete


async def fetch_contract_pages(session: aiohttp.ClientSession, region_id: int) -> list[dict]:
    """拉取一个区域的全部公开合同（兼容旧签名，只返回列表）。"""
    contracts, _complete = await _fetch_contract_pages_detailed(session, region_id)
    return contracts


async def _fetch_contract_items_detailed(session, contract_ids: list[int]) -> tuple[dict[int, list[dict]], set[int]]:
    """并发拉取多个合同的物品列表。

    兼容 aiohttp.ClientSession 与 services.esi.client.APIClient。
    Returns:
        (items, failed_ids)：failed_ids 为拉取失败的 contract_id。
    """
    is_api_client = hasattr(session, "fetch_raw")
    sem = asyncio.Semaphore(20)
    result: dict[int, list[dict]] = {}
    failed_ids: set[int] = set()

    async def get_items(cid: int):
        url = f"{ESI_BASE_URL}/contracts/public/items/{cid}/"
        async with sem:
            try:
                if is_api_client:
                    data = await session.fetch_raw(url)
                    if data is None:
                        result[cid] = []
                        failed_ids.add(cid)
                    else:
                        result[cid] = data
                    return
                await GLOBAL_ESI_LIMITER.acquire()
                async with session.get(url) as resp:
                    if resp.status == 200:
                        data = await resp.json()
                        result[cid] = data if isinstance(data, list) else []
                    else:
                        result[cid] = []
                        failed_ids.add(cid)
            except Exception:
                log.exception("拉取合同物品失败, contract_id=%d", cid)
                result[cid] = []
                failed_ids.add(cid)

    # 分批拉取，避免同时发起太多请求
    for i in range(0, len(contract_ids), 50):
        batch = contract_ids[i : i + 50]
        await asyncio.gather(*[get_items(cid) for cid in batch])

    return result, failed_ids


async def fetch_contract_items(session: aiohttp.ClientSession, contract_ids: list[int]) -> dict[int, list[dict]]:
    """并发拉取多个合同的物品列表（兼容旧签名，只返回 dict）。"""
    items, _failed = await _fetch_contract_items_detailed(session, contract_ids)
    return items


async def save_contract_list(region_id: int, contracts: list[dict], complete: bool, fetch_time: str) -> int:
    """写入一个星域的合同列表 —— 拉完立刻落库，不等物品。

    `fetch_time` 兼作**本轮标记**（带微秒，同一秒内两次拉取也不会撞），据此删掉「本轮没再见到」
    的合同（已过期 / 被撤单）。这比「先整区删表再插」安全：后者会连 `contract_items` 与
    `items_fetched_at` 一起抹掉，于是每次重拉都要重跑几万次物品请求。

    先插后删：插入的行盖上本轮标记，旧标记的行即「本轮未出现」，顺序反了会把整区删空。
    """
    if not complete:
        log.warning("  区域 %s 合同拉取不完整，保留旧数据", region_id)
        return 0

    records = [
        (
            c["contract_id"],
            region_id,
            c.get("type", ""),
            c.get("title", ""),
            c.get("price", 0),
            c.get("buyout", 0),
            c.get("reward", 0),
            c.get("collateral", 0),
            c.get("volume", 0),
            c.get("days_to_complete", 0),
            c.get("issuer_id"),
            c.get("issuer_corporation_id"),
            c.get("date_issued", ""),
            c.get("date_expired", ""),
            c.get("start_location_id"),
            c.get("end_location_id"),
            1 if c.get("for_corporation", False) else 0,
            fetch_time,
        )
        for c in contracts
        if isinstance(c, dict) and c.get("contract_id") is not None
    ]

    async with aiosqlite.connect(_db_path(), timeout=30) as db:
        await db.execute("PRAGMA busy_timeout=30000")
        for i in range(0, len(records), 500):
            await db.executemany(
                """
                INSERT INTO public_contracts
                (contract_id, region_id, type, title, price, buyout, reward, collateral,
                 volume, days_to_complete, issuer_id, issuer_corporation_id,
                 date_issued, date_expired, start_location_id, end_location_id,
                 for_corporation, fetch_time)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(contract_id) DO UPDATE SET
                    region_id = excluded.region_id,
                    type = excluded.type,
                    title = excluded.title,
                    price = excluded.price,
                    buyout = excluded.buyout,
                    reward = excluded.reward,
                    collateral = excluded.collateral,
                    volume = excluded.volume,
                    days_to_complete = excluded.days_to_complete,
                    issuer_id = excluded.issuer_id,
                    issuer_corporation_id = excluded.issuer_corporation_id,
                    date_issued = excluded.date_issued,
                    date_expired = excluded.date_expired,
                    start_location_id = excluded.start_location_id,
                    end_location_id = excluded.end_location_id,
                    for_corporation = excluded.for_corporation,
                    fetch_time = excluded.fetch_time
                """,
                records[i : i + 500],
            )

        # 本轮未再出现的合同（已过期/被撤单）连同其物品与出价一起清掉。先子表后主表：
        # 先删主表的话子查询恒为空，contract_items / contract_bids 会残留成孤儿。
        await db.execute(
            """
            DELETE FROM contract_items WHERE contract_id IN (
                SELECT contract_id FROM public_contracts WHERE region_id = ? AND fetch_time <> ?
            )
            """,
            (region_id, fetch_time),
        )
        await db.execute(
            """
            DELETE FROM contract_bids WHERE contract_id IN (
                SELECT contract_id FROM public_contracts WHERE region_id = ? AND fetch_time <> ?
            )
            """,
            (region_id, fetch_time),
        )
        await db.execute(
            "DELETE FROM public_contracts WHERE region_id = ? AND fetch_time <> ?",
            (region_id, fetch_time),
        )
        await db.commit()

    return len(records)


async def save_items_batch(items: dict[int, list[dict]], fetched_at: str) -> int:
    """写入一批合同的物品，并回填 `items_fetched_at`。

    `runs` 是 ESI 的键（**不是 `run`**）—— 写错会让蓝图复制品的可运行数恒为 1。
    拉取失败/无物品的合同不写 `items_fetched_at`，留给下一轮重试。
    """
    item_records = [
        (
            cid,
            it.get("record_id", 0),
            it.get("item_id"),
            it.get("type_id", 0),
            it.get("quantity", 0),
            1 if it.get("is_blueprint_copy", False) else 0,
            1 if it.get("is_included", True) else 0,
            it.get("material_efficiency", 0),
            it.get("time_efficiency", 0),
            it.get("runs", 1),
        )
        for cid, items_of in items.items()
        for it in items_of
    ]
    done_ids = list(items.keys())

    async with aiosqlite.connect(_db_path(), timeout=30) as db:
        await db.execute("PRAGMA busy_timeout=30000")
        for i in range(0, len(item_records), 500):
            await db.executemany(
                """
                INSERT OR REPLACE INTO contract_items
                (contract_id, record_id, item_id, type_id, quantity, is_blueprint_copy,
                 is_included, material_efficiency, time_efficiency, runs)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                item_records[i : i + 500],
            )
        for i in range(0, len(done_ids), 500):
            await db.executemany(
                "UPDATE public_contracts SET items_fetched_at = ? WHERE contract_id = ?",
                [(fetched_at, cid) for cid in done_ids[i : i + 500]],
            )
        await db.commit()

    return len(item_records)


# ═══════════════════════════════════════════════════════════
#  发布者名字（合同端点不返回，得问 `/universe/names/`）
# ═══════════════════════════════════════════════════════════

#: `/universe/names/` 单次请求的 id 上限 —— ESI 文档给的就是 1000。
_NAMES_CHUNK = 1000

#: SQLite 变量上限防护（与 `contract_service._SQL_VAR_CHUNK` 同因）。
_SQL_VAR_CHUNK = 500


async def _save_issuer_names(items: list[dict]) -> int:
    """`[{id, name, category}]` → `contract_issuers`，返回写入条数。"""
    stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S")
    rows = [(int(it["id"]), str(it["name"]), stamp) for it in items if it.get("id") and it.get("name")]
    if not rows:
        return 0
    async with aiosqlite.connect(_db_path(), timeout=30) as db:
        await db.execute("PRAGMA busy_timeout=30000")
        await db.executemany(
            """
            INSERT INTO contract_issuers (issuer_id, name, fetched_at) VALUES (?, ?, ?)
            ON CONFLICT(issuer_id) DO UPDATE SET name = excluded.name, fetched_at = excluded.fetched_at
            """,
            rows,
        )
        await db.commit()
    return len(rows)


async def _fetch_issuer_names_async(
    ids: list[int],
    should_stop: Callable[[], bool] | None = None,
) -> int:
    """批量取名并落库。

    **整批会因一个坏 id 全塌**：ESI 的 `/universe/names/` 只要有一个 id 解析不出就整个
    POST 返 404（`APIClient.post` 于是返回 None），同批里本来查得到的名字也一起没了。
    所以整批没解出来时退化成逐个重试 —— 与 `order_workers._resolve_names_remote` 同因同解。

    解析失败的名字**不写缓存**：写了等于把「查不到」记成结果，界面从此永远显示空名字。
    """
    if not ids:
        return 0

    await init_db()
    written = 0

    async def _resolve_chunk(session: APIClient, sub_chunk: list[int]) -> int:
        if not sub_chunk or (should_stop is not None and should_stop()):
            return 0
        try:
            data = await session.post(f"{ESI_BASE_URL}/universe/names/", json=sub_chunk)
        except Exception:  # 外部 HTTP：取名失败不该让整次补齐任务失败
            log.exception("发布者批量取名失败，跳过本批 %d 个", len(sub_chunk))
            return 0
        if isinstance(data, list):
            return await _save_issuer_names(data)
        if len(sub_chunk) == 1:
            return 0
        mid = len(sub_chunk) // 2
        left_written = await _resolve_chunk(session, sub_chunk[:mid])
        right_written = await _resolve_chunk(session, sub_chunk[mid:])
        return left_written + right_written

    async with APIClient(timeout=60) as session:
        for start in range(0, len(ids), _NAMES_CHUNK):
            if should_stop is not None and should_stop():
                break
            chunk = ids[start : start + _NAMES_CHUNK]
            written += await _resolve_chunk(session, chunk)
    return written


def run_issuer_name_fill(
    ids: list[int],
    should_stop: Callable[[], bool] | None = None,
) -> int:
    """同步入口（供 QThread worker 调用）。返回写入的名字条数。"""
    try:
        return asyncio.run(_fetch_issuer_names_async(ids, should_stop))
    except KeyboardInterrupt:
        log.warning("发布者取名被中断")
        return 0


#: courier 合同的 items 端点实测返回 HTTP 400，永远不要为它拉物品。
_TYPES_WITH_ITEMS = ("item_exchange", "auction")


def list_contracts_needing_items(
    region_id: int,
    contract_type: str,
    limit: int = 500,
    contract_ids: list[int] | None = None,
) -> list[int]:
    """待取物品的合同，按合同价降序（贵的先补，先看到有价值的行）。

    `contract_ids` 给定时只在这些合同里挑 —— **自动补齐走这条**，范围就是界面当前列表；
    不给则在整个星域里挑 —— 手动「补齐全部」走这条。两种都按合同价降序。

    只认 `item_exchange` / `auction` —— courier 的 items 端点实测返回 HTTP 400。
    """
    if contract_type not in _TYPES_WITH_ITEMS:
        return []

    with closing(sqlite3.connect(_db_path(), timeout=30)) as conn:
        conn.execute("PRAGMA busy_timeout=30000")
        if contract_ids is None:
            rows = conn.execute(
                """
                SELECT contract_id FROM public_contracts
                WHERE region_id = ? AND type = ? AND items_fetched_at IS NULL
                ORDER BY COALESCE(NULLIF(buyout, 0), price) DESC
                LIMIT ?
                """,
                (region_id, contract_type, limit),
            ).fetchall()
            return [int(r[0]) for r in rows]

        wanted = list(dict.fromkeys(int(c) for c in contract_ids))
        prices: dict[int, float] = {}
        for start in range(0, len(wanted), _SQL_VAR_CHUNK):
            chunk = wanted[start : start + _SQL_VAR_CHUNK]
            ph = ",".join("?" * len(chunk))
            rows = conn.execute(
                f"SELECT contract_id, COALESCE(NULLIF(buyout, 0), price) FROM public_contracts "
                f"WHERE contract_id IN ({ph}) AND items_fetched_at IS NULL",
                tuple(chunk),
            ).fetchall()
            prices.update({int(cid): float(price or 0) for cid, price in rows})
        # 排序在**收齐之后**统一做：分块查时 LIMIT 会按块生效，落在后面的贵合同会被块内截掉
        return [cid for cid, _ in sorted(prices.items(), key=lambda kv: kv[1], reverse=True)[:limit]]


def list_contracts_needing_items_prioritized(
    region_id: int,
    contract_type: str,
    limit: int = 500,
) -> list[int]:
    """按套利价值优先级返回待补齐物品的合同 ID 列表。

    - `auction`：临期未过期优先（`date_expired ASC`），其次按当前价/一口价降序；
    - `item_exchange`：未过期且价格在 `1M ~ 50B` 的近期合同优先，其次补齐其余合同。
    """
    if contract_type not in _TYPES_WITH_ITEMS:
        return []
    now_iso = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    with closing(sqlite3.connect(_db_path(), timeout=30)) as conn:
        conn.execute("PRAGMA busy_timeout=30000")
        if contract_type == "auction":
            rows = conn.execute(
                """
                SELECT contract_id FROM public_contracts
                WHERE region_id = ? AND type = 'auction'
                  AND items_fetched_at IS NULL AND date_expired > ?
                ORDER BY date_expired ASC, COALESCE(NULLIF(buyout, 0), price) DESC
                LIMIT ?
                """,
                (region_id, now_iso, limit),
            ).fetchall()
            return [int(r[0]) for r in rows]

        rows = conn.execute(
            """
            SELECT contract_id FROM public_contracts
            WHERE region_id = ? AND type = 'item_exchange'
              AND items_fetched_at IS NULL AND date_expired > ?
            ORDER BY
              CASE WHEN COALESCE(NULLIF(buyout, 0), price) BETWEEN 1000000 AND 50000000000 THEN 0 ELSE 1 END ASC,
              date_issued DESC,
              COALESCE(NULLIF(buyout, 0), price) DESC
            LIMIT ?
            """,
            (region_id, now_iso, limit),
        ).fetchall()
        return [int(r[0]) for r in rows]


async def _fetch_auction_bids_async(contract_id: int) -> dict[str, object]:
    """调用 ESI `/contracts/public/bids/{contract_id}/` 读取拍卖最新出价列表。"""
    cid = int(contract_id)
    url = f"{ESI_BASE_URL}/contracts/public/bids/{cid}/"
    try:
        async with APIClient(timeout=20) as session:
            data = await session.fetch_raw(url)
        if data is None:
            raise RuntimeError("ESI auction bids request failed or returned empty response")
    except Exception as exc:
        log.warning("拉取拍卖合同 #%d 出价失败: %s", cid, exc)
        return {
            "ok": False,
            "contract_id": cid,
            "bid_count": 0,
            "highest_bid": None,
            "latest_date_bid": "",
            "bids": [],
            "error": str(exc),
        }

    bids_raw = data if isinstance(data, list) else []
    bids: list[dict[str, object]] = []
    highest: float | None = None
    latest_date = ""
    for row in bids_raw:
        if not isinstance(row, dict):
            continue
        amt = float(row.get("amount") or 0.0)
        date_bid = str(row.get("date_bid") or "")
        bids.append(
            {
                "bid_id": int(row.get("bid_id") or 0),
                "amount": amt,
                "date_bid": date_bid,
            }
        )
        if highest is None or amt > highest:
            highest = amt
        if date_bid > latest_date:
            latest_date = date_bid
    bids.sort(key=lambda x: float(x["amount"]) if isinstance(x["amount"], (int, float)) else 0.0, reverse=True)
    return {
        "ok": True,
        "contract_id": cid,
        "bid_count": len(bids),
        "highest_bid": highest,
        "latest_date_bid": latest_date,
        "bids": bids[:20],
    }


def fetch_auction_bids(contract_id: int) -> dict[str, object]:
    """同步入口：读取单份拍卖合同的 ESI 最新实盘出价。"""
    return asyncio.run(_fetch_auction_bids_async(contract_id))


async def _fetch_single_contract_items_async(contract_id: int) -> list[dict]:
    """实时拉取单份公开合同的物品列表，成功时立即落库并返回列表，失败返回空列表且不写 fetched 标记。"""
    cid = int(contract_id)
    url = f"{ESI_BASE_URL}/contracts/public/items/{cid}/"
    try:
        async with APIClient(timeout=15) as session:
            data = await session.fetch_raw(url)
    except Exception as exc:  # 外部 HTTP：单条实时补齐失败返回空列表
        log.warning("实时拉取合同 #%d 物品失败: %s", cid, exc)
        return []
    if not isinstance(data, list):
        return []
    await save_items_batch({cid: data}, datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"))
    return data


def fetch_single_contract_items(contract_id: int) -> list[dict]:
    """同步入口：实时拉取单份公开合同的物品详情并落库。"""
    return asyncio.run(_fetch_single_contract_items_async(contract_id))


#: 回写批大小 —— **它同时是停止延迟**：`should_stop` 只在每批之间检查一次，
#: 一批要跑完才会看下一眼。
_ITEMS_WRITE_BATCH = 30


async def _fill_items_async(
    contract_ids: list[int],
    progress_cb: Callable[[int, int], None] | None,
    should_stop: Callable[[], bool] | None,
) -> int:
    """分批拉物品 + **分批回写**（不是最后一次性写）。返回写入的物品行数。"""
    if not contract_ids:
        return 0

    await init_db()
    written = 0
    total = len(contract_ids)
    done = 0

    async with APIClient(timeout=60) as session:
        for i in range(0, total, _ITEMS_WRITE_BATCH):
            if should_stop is not None and should_stop():
                log.info("  物品补齐被用户中断，已完成 %d/%d", done, total)
                break
            batch = contract_ids[i : i + _ITEMS_WRITE_BATCH]
            items, failed = await _fetch_contract_items_detailed(session, batch)
            # 拉取失败的合同不写标记，留待下轮重试
            ok_items = {cid: its for cid, its in items.items() if cid not in failed}
            if ok_items:
                written += await save_items_batch(ok_items, datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"))
            done += len(batch)
            if progress_cb is not None:
                progress_cb(done, total)

    return written


def run_items_fill(
    contract_ids: list[int],
    progress_cb: Callable[[int, int], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> int:
    """同步入口（供 QThread worker 调用）。"""
    try:
        return asyncio.run(_fill_items_async(contract_ids, progress_cb, should_stop))
    except KeyboardInterrupt:
        log.warning("物品补齐被中断")
        return 0


async def _fetch_and_save_list(
    region_ids: list[int],
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[int, int]:
    """阶段 A：只拉合同列表，**每个星域拉完立刻落库**，不等物品。

    上一版把列表 + 全部物品拉完才一次性写库，一个星域几万次请求跑几十分钟，
    中途失败或关窗就一行都不落 —— 这是「点了刷新却什么都没有」的真因。
    """
    await init_db()
    # 带微秒：本值兼作「本轮标记」，同一秒内两次拉取也不能撞
    fetch_time = datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S.%f")
    counts: dict[int, int] = {}

    async with APIClient(timeout=120) as session:
        for idx, rid in enumerate(region_ids):
            if progress_cb is not None:
                progress_cb(idx, f"拉取星域 {rid} 的合同列表...")
            log.info("  拉取星域 %s 的公开合同...", rid)
            contracts, ok = await _fetch_contract_pages_detailed(session, rid)
            counts[rid] = await save_contract_list(rid, contracts, ok, fetch_time)
            log.info("    星域 %s: 落库 %d 条", rid, counts[rid])
            if progress_cb is not None:
                progress_cb(idx + 1, f"星域 {rid} 完成")

    return counts


def run_contract_update(
    region_ids: list[int] | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
) -> dict[int, int]:
    """拉取合同**列表**（不含物品）—— UI 的「拉取合同」按钮走这条。

    Args:
        region_ids: 要拉取的星域 id 列表；None 则拉全部贸易中心。
        progress_cb: `(已完成的星域数, 阶段文案)`
    """
    ids = region_ids or [rid for _, rid in TRADE_REGIONS]
    try:
        return asyncio.run(_fetch_and_save_list(ids, progress_cb))
    except KeyboardInterrupt:
        log.warning("用户中断")
        return {}


async def main(regions: list[tuple[str, int]] | None = None):
    """CLI 主流程：拉列表 → 落库（不含物品；物品用 `run_items_fill` 单独补）。"""
    targets = regions or TRADE_REGIONS
    log.info("=== 合同拉取: %s ===", ", ".join(n for n, _ in targets))
    t0 = datetime.now()
    counts = await _fetch_and_save_list([rid for _, rid in targets])
    log.info(
        "合同列表拉取完成! 耗时 %.0f 秒，共落库 %d 条", (datetime.now() - t0).total_seconds(), sum(counts.values())
    )


if __name__ == "__main__":
    asyncio.run(main())
