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
import sqlite3
from contextlib import closing
from datetime import UTC, datetime

import aiosqlite

from core.constants import TRADE_HUB_IDS
from core.logger import log
from core.paths import market_db_path
from services.esi.client import GLOBAL_ESI_LIMITER, APIClient
from services.importers import getcontracts_fetch as _gcf
from services.importers.getcontracts_fetch import (
    _ITEMS_WRITE_BATCH,
    _NAMES_CHUNK,
    _SQL_VAR_CHUNK,
    _fetch_auction_bids_async,
    _fetch_contract_items_detailed,
    _fetch_contract_pages_detailed,
    _parse_x_pages,
    fetch_auction_bids,
    fetch_contract_items,
    fetch_contract_pages,
)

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

    合同表是 market.db 里的可重建缓存，表结构变了直接条件式重建。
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
        return False
    cur = await db.execute("PRAGMA table_info(public_contracts)")
    cols = {row[1] for row in await cur.fetchall()}
    return _SCHEMA_MARKER_COLUMN not in cols


async def save_contract_list(region_id: int, contracts: list[dict], complete: bool, fetch_time: str) -> int:
    """写入一个星域的合同列表 —— 先插后删，仅在 complete=True 时清理本轮未再出现的合同。"""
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
    """写入一批合同的物品，并回填 `items_fetched_at`。"""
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


#: courier 合同的 items 端点实测返回 HTTP 400，永远不要为它拉物品。
_TYPES_WITH_ITEMS = ("item_exchange", "auction")


def list_contracts_needing_items(
    region_id: int,
    contract_type: str,
    limit: int = 500,
    contract_ids: list[int] | None = None,
) -> list[int]:
    """待取物品的合同，按合同价降序（贵的先补，先看到有价值的行）。"""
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
        return [cid for cid, _ in sorted(prices.items(), key=lambda kv: kv[1], reverse=True)[:limit]]


def list_contracts_needing_items_prioritized(
    region_id: int,
    contract_type: str,
    limit: int = 500,
) -> list[int]:
    """按套利价值优先级返回待补齐物品的合同 ID 列表。"""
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


async def main(regions: list[tuple[str, int]] | None = None):
    """CLI 主流程：拉列表 → 落库（不含物品；物品用 `run_items_fill` 单独补）。"""
    targets = regions or TRADE_REGIONS
    log.info("=== 合同拉取: %s ===", ", ".join(n for n, _ in targets))
    t0 = datetime.now()
    counts = await _fetch_and_save_list([rid for _, rid in targets])
    log.info(
        "合同列表拉取完成! 耗时 %.0f 秒，共落库 %d 条", (datetime.now() - t0).total_seconds(), sum(counts.values())
    )


__all__ = [
    "APIClient",
    "CONTRACT_TYPE_MAP",
    "DATABASE_PATH",
    "ESI_BASE_URL",
    "GLOBAL_ESI_LIMITER",
    "TRADE_REGIONS",
    "_INITIAL_DATABASE_PATH",
    "_ITEMS_WRITE_BATCH",
    "_NAMES_CHUNK",
    "_SCHEMA_MARKER_COLUMN",
    "_SQL_VAR_CHUNK",
    "_TYPES_WITH_ITEMS",
    "_contract_tables_are_stale",
    "_db_path",
    "_fetch_and_save_list",
    "_fetch_auction_bids_async",
    "_fetch_contract_items_detailed",
    "_fetch_contract_pages_detailed",
    "_fetch_issuer_names_async",
    "_fetch_single_contract_items_async",
    "_fill_items_async",
    "_parse_x_pages",
    "_save_issuer_names",
    "fetch_auction_bids",
    "fetch_contract_items",
    "fetch_contract_pages",
    "fetch_single_contract_items",
    "init_db",
    "list_contracts_needing_items",
    "list_contracts_needing_items_prioritized",
    "main",
    "run_contract_update",
    "run_issuer_name_fill",
    "run_items_fill",
    "save_contract_list",
    "save_items_batch",
]


if __name__ == "__main__":
    asyncio.run(main())


async def _fetch_issuer_names_async(ids: list[int], should_stop=None) -> int:
    """委托 getcontracts_fetch 并显式注入 init_db 与 _save_issuer_names。"""
    return await _gcf._fetch_issuer_names_async(
        ids,
        should_stop,
        init_db_fn=init_db,
        save_names_fn=_save_issuer_names,
    )


def run_issuer_name_fill(ids: list[int], should_stop=None) -> int:
    """同步入口：批量补齐合同发布者名称。"""
    return _gcf.run_issuer_name_fill(
        ids,
        should_stop,
        init_db_fn=init_db,
        save_names_fn=_save_issuer_names,
    )


async def _fetch_single_contract_items_async(contract_id: int) -> list[dict]:
    """实时拉取单份公开合同物品详情并落库。"""
    return await _gcf._fetch_single_contract_items_async(contract_id, save_items_batch_fn=save_items_batch)


def fetch_single_contract_items(contract_id: int) -> list[dict]:
    """同步入口：实时拉取单份公开合同物品详情并落库。"""
    return _gcf.fetch_single_contract_items(contract_id, save_items_batch_fn=save_items_batch)


async def _fill_items_async(contract_ids: list[int], progress_cb=None, should_stop=None) -> int:
    """分批拉取合同物品并落库。"""
    return await _gcf._fill_items_async(
        contract_ids,
        progress_cb,
        should_stop,
        init_db_fn=init_db,
        save_items_batch_fn=save_items_batch,
    )


def run_items_fill(contract_ids: list[int], progress_cb=None, should_stop=None) -> int:
    """同步入口：分批补齐合同物品明细。"""
    return _gcf.run_items_fill(
        contract_ids,
        progress_cb,
        should_stop,
        init_db_fn=init_db,
        save_items_batch_fn=save_items_batch,
    )


async def _fetch_and_save_list(region_ids: list[int], progress_cb=None) -> dict[int, int]:
    """阶段 A：只拉取合同列表并按星域落库。"""
    return await _gcf._fetch_and_save_list(
        region_ids,
        progress_cb,
        init_db_fn=init_db,
        save_contract_list_fn=save_contract_list,
    )


def run_contract_update(region_ids: list[int] | None = None, progress_cb=None, *, should_stop=None) -> dict[int, int]:
    """拉取公开合同列表（不含物品）。"""
    return _gcf.run_contract_update(
        region_ids,
        progress_cb,
        should_stop=should_stop,
        init_db_fn=init_db,
        save_contract_list_fn=save_contract_list,
    )
