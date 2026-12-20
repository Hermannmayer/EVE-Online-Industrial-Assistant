"""NPC 军团 LP 商店兑换比例同步与只读查询。

公开 ESI 端点（无需 OAuth 令牌）：
  GET https://esi.evetech.net/latest/loyalty/stores/{corp_id}/offers/

表 `lp_store_offers` 位于 `market.db`，属于可重建缓存，不进 `schema_migrations.py`。
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from datetime import UTC, datetime
from typing import Any

import aiohttp

from core.logger import log
from domain.market_depth import sell_price_reliable
from services.database_manager import get_db
from services.name_resolver import resolve_item_names_batch

ESI_LP_OFFERS_URL = "https://esi.evetech.net/latest/loyalty/stores/{corp_id}/offers/"

#: 默认同步的高成交额 NPC 军团（corp_id -> 中文名）
DEFAULT_LP_CORPS: dict[int, str] = {
    1000130: "姐妹会 (Sisters of EVE)",
    1000035: "加达里海军 (Caldari Navy)",
    1000120: "联邦海军 (Federation Navy)",
    1000084: "帝国海军 (Imperial Navy)",
    1000051: "共和国舰队 (Republic Fleet)",
    1000125: "统合部 (CONCORD)",
    1000127: "古斯塔斯 (Guristas)",
    1000135: "天蛇 (Serpentis)",
}

#: 默认销售税率（卖单成交扣减）
DEFAULT_SALES_TAX_RATE = 0.036

#: 吉他（The Forge）
JITA_RID = 10000002

#: market.db 可重建缓存表 DDL（不进 schema_migrations）
LP_STORE_OFFERS_DDL = """
CREATE TABLE IF NOT EXISTS lp_store_offers (
    corp_id INTEGER NOT NULL,
    offer_id INTEGER NOT NULL,
    type_id INTEGER NOT NULL,
    quantity INTEGER NOT NULL DEFAULT 1,
    lp_cost INTEGER NOT NULL DEFAULT 0,
    isk_cost REAL NOT NULL DEFAULT 0,
    ak_cost INTEGER NOT NULL DEFAULT 0,
    req_items_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (corp_id, offer_id)
)
"""

#: 进程内 ETag 缓存（corp_id -> ETag）
_ETAG_CACHE: dict[int, str] = {}


def _table_exists(conn: sqlite3.Connection, table_name: str, schema: str = "main") -> bool:
    """检查指定库中是否存在表。"""
    row = conn.execute(
        f"SELECT 1 FROM {schema}.sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


async def _fetch_corp_offers(
    session: aiohttp.ClientSession,
    corp_id: int,
    *,
    timeout_s: float = 20.0,
) -> tuple[int, list[dict[str, Any]] | None, str | None, bool]:
    """拉取单个军团 LP 商店列表；返回 (corp_id, offers_or_none, etag, not_modified)。"""
    url = ESI_LP_OFFERS_URL.format(corp_id=int(corp_id))
    headers: dict[str, str] = {}
    cached_etag = _ETAG_CACHE.get(int(corp_id))
    if cached_etag:
        headers["If-None-Match"] = cached_etag

    try:
        async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=timeout_s)) as resp:
            if resp.status == 304:
                return int(corp_id), None, cached_etag, True
            if resp.status != 200:
                log.warning("LP store fetch failed corp_id=%s status=%s", corp_id, resp.status)
                return int(corp_id), None, None, False
            data = await resp.json()
            etag = resp.headers.get("ETag")
            if isinstance(data, list):
                return int(corp_id), data, etag, False
            return int(corp_id), None, etag, False
    except Exception as exc:
        log.warning("LP store fetch error corp_id=%s: %s", corp_id, exc)
        return int(corp_id), None, None, False


async def sync_lp_store_offers_async(
    corps: dict[int, str] | list[int] | None = None,
    _db=None,
) -> dict[str, Any]:
    """异步拉取公开 ESI LP 商店报价并写入 `market.db.lp_store_offers`。"""
    if corps is None:
        corp_ids = list(DEFAULT_LP_CORPS.keys())
    elif isinstance(corps, dict):
        corp_ids = [int(cid) for cid in corps]
    else:
        corp_ids = [int(cid) for cid in corps]

    now_iso = datetime.now(UTC).isoformat()
    synced_corps = 0
    not_modified_corps = 0
    failed_corps = 0
    total_offers = 0

    async with aiohttp.ClientSession() as session:
        results = await asyncio.gather(*(_fetch_corp_offers(session, cid) for cid in corp_ids))

    conn_mgr = _db or get_db()
    with conn_mgr.connect("mkt") as conn:
        conn.execute(LP_STORE_OFFERS_DDL)
        for corp_id, offers, etag, not_modified in results:
            if not_modified:
                not_modified_corps += 1
                continue
            if offers is None:
                failed_corps += 1
                continue
            if etag:
                _ETAG_CACHE[corp_id] = etag
            conn.execute("DELETE FROM lp_store_offers WHERE corp_id = ?", (corp_id,))
            batch = [
                (
                    corp_id,
                    int(offer.get("offer_id") or 0),
                    int(offer.get("type_id") or 0),
                    int(offer.get("quantity") or 1),
                    int(offer.get("lp_cost") or 0),
                    float(offer.get("isk_cost") or 0.0),
                    int(offer.get("ak_cost") or 0),
                    json.dumps(offer.get("required_items") or [], ensure_ascii=False),
                    now_iso,
                )
                for offer in offers
                if offer.get("offer_id") is not None and offer.get("type_id") is not None
            ]
            if batch:
                conn.executemany(
                    """INSERT OR REPLACE INTO lp_store_offers
                       (corp_id, offer_id, type_id, quantity, lp_cost, isk_cost, ak_cost, req_items_json, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    batch,
                )
            synced_corps += 1
            total_offers += len(batch)
        conn.commit()

    return {
        "ok": failed_corps < len(corp_ids) if corp_ids else True,
        "synced_corps": synced_corps,
        "not_modified_corps": not_modified_corps,
        "failed_corps": failed_corps,
        "total_offers": total_offers,
        "updated_at": now_iso,
    }


def sync_lp_store_offers(
    corps: dict[int, str] | list[int] | None = None,
    _db=None,
) -> dict[str, Any]:
    """同步包装器：在无运行事件循环时直接 `asyncio.run`；否则新开事件循环执行。"""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(sync_lp_store_offers_async(corps=corps, _db=_db))

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(sync_lp_store_offers_async(corps=corps, _db=_db))
    finally:
        loop.close()


def _load_latest_prices(conn: sqlite3.Connection, region_id: int) -> dict[int, dict[str, Any]]:
    """读取指定星域最新 `market_prices` 行（只读）。"""
    if not _table_exists(conn, "market_prices"):
        return {}
    prices: dict[int, dict[str, Any]] = {}
    for type_id, buy_p, sell_p, buy_v, sell_v in conn.execute(
        """SELECT type_id, buy_price, sell_price, buy_volume, sell_volume
           FROM market_prices
           WHERE region_id = ?""",
        (region_id,),
    ).fetchall():
        prices[int(type_id)] = {
            "buy_price": float(buy_p or 0.0),
            "sell_price": float(sell_p or 0.0),
            "buy_volume": float(buy_v or 0.0),
            "sell_volume": float(sell_v or 0.0),
        }
    return prices


def _load_daily_isk_30d(conn: sqlite3.Connection, region_id: int) -> dict[int, float]:
    """计算最近 30 天（按最新日期向前 30 天）各物品的日均 ISK 成交额（只读）。"""
    if not _table_exists(conn, "price_history"):
        return {}
    row = conn.execute("SELECT MAX(date) FROM price_history WHERE region_id = ?", (region_id,)).fetchone()
    if not row or not row[0]:
        return {}
    # 使用 SQLite date 函数计算 30 天窗口，避免受系统时区/旧演示数据日期漂移影响
    out: dict[int, float] = {}
    for type_id, total_isk in conn.execute(
        """SELECT type_id, SUM(average * volume)
           FROM price_history
           WHERE region_id = ? AND date >= date(?, '-29 days')
           GROUP BY type_id""",
        (region_id, str(row[0])),
    ).fetchall():
        out[int(type_id)] = float(total_isk or 0.0) / 30.0
    return out


def get_lp_exchange_rates(
    limit: int = 20,
    region_id: int = JITA_RID,
    min_daily_isk: float = 50_000_000.0,
    _db=None,
) -> dict[str, Any]:
    """只读计算 LP 兑换率榜（ISK/LP 降序）。

    表 `lp_store_offers` 不存在或为空时，返回 `{"synced": False, "updated_at": None, "rows": []}`。
    公式：`isk_per_lp = (sell_price * quantity * (1 - 0.036) - isk_cost - req_cost) / lp_cost`。
    """
    top = max(0, int(limit))
    conn_mgr = _db or get_db()
    with conn_mgr.connect("mkt", "ref") as conn:
        if not _table_exists(conn, "lp_store_offers"):
            return {"synced": False, "updated_at": None, "rows": []}

        meta = conn.execute("SELECT COUNT(*), MAX(updated_at) FROM lp_store_offers").fetchone()
        if not meta or int(meta[0] or 0) == 0:
            return {"synced": False, "updated_at": None, "rows": []}
        updated_at = str(meta[1]) if meta[1] else None

        prices = _load_latest_prices(conn, region_id)
        daily_isk_map = _load_daily_isk_30d(conn, region_id)

        raw_offers = conn.execute(
            """SELECT corp_id, offer_id, type_id, quantity, lp_cost, isk_cost, ak_cost, req_items_json
               FROM lp_store_offers
               WHERE lp_cost > 0"""
        ).fetchall()

        candidates: list[dict[str, Any]] = []
        type_ids_to_name: set[int] = set()
        for corp_id, offer_id, type_id, quantity, lp_cost, isk_cost, ak_cost, req_items_json in raw_offers:
            tid = int(type_id)
            qty = max(1, int(quantity or 1))
            lp = int(lp_cost or 0)
            if lp <= 0:
                continue
            price_row = prices.get(tid)
            if not price_row:
                continue
            sell_price = float(price_row["sell_price"])
            if sell_price <= 0:
                continue
            daily_isk = float(daily_isk_map.get(tid, 0.0))
            if daily_isk < min_daily_isk:
                continue

            req_cost = 0.0
            req_missing = False
            try:
                req_items = json.loads(req_items_json or "[]")
            except (TypeError, ValueError):
                req_items = []
            for req in req_items:
                req_tid = int(req.get("type_id") or 0)
                req_qty = float(req.get("quantity") or 0.0)
                if req_tid <= 0 or req_qty <= 0:
                    continue
                req_price_row = prices.get(req_tid)
                if not req_price_row or req_price_row["sell_price"] <= 0:
                    req_missing = True
                    break
                req_cost += float(req_price_row["sell_price"]) * req_qty
            if req_missing:
                continue

            gross_rev = sell_price * qty
            net_rev = gross_rev * (1.0 - DEFAULT_SALES_TAX_RATE)
            isk_per_lp = (net_rev - float(isk_cost or 0.0) - req_cost) / lp
            reliable = sell_price_reliable(price_row)
            type_ids_to_name.add(tid)
            candidates.append(
                {
                    "corp_id": int(corp_id),
                    "corp_name": DEFAULT_LP_CORPS.get(int(corp_id), str(corp_id)),
                    "offer_id": int(offer_id),
                    "type_id": tid,
                    "name": str(tid),
                    "quantity": qty,
                    "lp_cost": lp,
                    "isk_cost": float(isk_cost or 0.0),
                    "ak_cost": int(ak_cost or 0),
                    "req_cost": round(req_cost, 2),
                    "sell_price": sell_price,
                    "daily_isk": round(daily_isk, 2),
                    "isk_per_lp": round(isk_per_lp, 2),
                    "reliable": reliable,
                }
            )

        candidates.sort(key=lambda r: (-r["isk_per_lp"], -r["daily_isk"], r["type_id"]))
        top_rows = candidates[:top]

        return (
            {
                "synced": True,
                "updated_at": updated_at,
                "rows": top_rows,
            }
            if not top_rows
            else _attach_lp_names(conn_mgr, updated_at, top_rows)
        )


def _attach_lp_names(conn_mgr, updated_at: str | None, top_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """用 ref 为主库的连接调用 `resolve_item_names_batch`，避免 `no such table: item`。"""
    with conn_mgr.connect("ref") as rconn:
        names = resolve_item_names_batch(rconn, [r["type_id"] for r in top_rows])
    for row in top_rows:
        row["name"] = names.get(row["type_id"], str(row["type_id"]))
    return {
        "synced": True,
        "updated_at": updated_at,
        "rows": top_rows,
    }


__all__ = [
    "DEFAULT_LP_CORPS",
    "LP_STORE_OFFERS_DDL",
    "get_lp_exchange_rates",
    "sync_lp_store_offers",
    "sync_lp_store_offers_async",
]
