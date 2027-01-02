"""NPC 军团 LP 商店兑换比例同步与只读查询。

公开 ESI 端点（无需 OAuth 令牌）：
  GET https://esi.evetech.net/latest/loyalty/stores/{corp_id}/offers/

表 `lp_store_offers` 位于 `market.db`，属于可重建缓存，不进 `schema_migrations.py`。
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import aiohttp

from core.logger import log
from services.esi.client import GLOBAL_ESI_LIMITER
from services.importers.getlpstore_rates import (
    _LP_CACHE,
    _LP_CACHE_LOCK,
    _LP_CACHE_MAX_SIZE,
    _LP_CACHE_TTL_SEC,
    _attach_lp_names,
    _attach_lp_names_inplace,
    _load_daily_isk_30d,
    _load_daily_stats_30d,
    _load_latest_prices,
    _lp_cache_generation,
    _lp_cache_get,
    _lp_cache_set,
    get_lp_exchange_rates,
)
from services.infra.database_manager import get_db

ESI_LP_OFFERS_URL = "https://esi.evetech.net/latest/loyalty/stores/{corp_id}/offers/"

#: 默认同步的高成交额 NPC 军团（corp_id -> 中文名）
DEFAULT_LP_CORPS: dict[int, str] = {
    # 加达里合众国
    1000035: "加达里海军 (Caldari Navy)",
    1000180: "合众国护卫军 (State Protectorate)",
    1000037: "加达里建设 (Caldari Constructions)",
    1000036: "加达里商务 (Caldari Provisions)",
    # 艾玛帝国
    1000084: "帝国海军 (Imperial Navy)",
    1000179: "第24帝国远征军 (24th Imperial Crusade)",
    1000086: "艾玛建设 (Amarr Constructions)",
    1000072: "卡多尔家族 (Carthum Conglomerate)",
    # 盖伦特联邦
    1000120: "联邦海军 (Federation Navy)",
    1000181: "联邦防御联盟 (Federal Defense Union)",
    1000107: "联邦情报局 (Federal Intelligence Office)",
    1000112: "杜沃尔实验室 (Duvolle Laboratories)",
    # 米玛塔尔共和国
    1000051: "共和国舰队 (Republic Fleet)",
    1000182: "部族解放力量 (Tribal Liberation Force)",
    1000049: "布鲁托部族 (Brutor Tribe)",
    1000050: "赛比斯托部族 (Sebiestor Tribe)",
    # 姐妹会与中立
    1000130: "姐妹会 (Sisters of EVE)",
    1000125: "统合部 (CONCORD)",
    1000137: "莫德团 (Mordu's Legion)",
    1000177: "联合矿业 (ORE)",
    # 海盗势力
    1000127: "古斯塔斯 (Guristas)",
    1000135: "天蛇 (Serpentis)",
    1000161: "天使企业联合体 (Angel Cartel)",
    1000162: "血袭者同盟 (Blood Raiders)",
    1000132: "萨沙共和国 (Sansha's Nation)",
}

#: 军团 -> 中文阵营分类映射
CORP_FACTION_MAP: dict[int, str] = {
    1000035: "加达里合众国",
    1000180: "加达里合众国",
    1000037: "加达里合众国",
    1000036: "加达里合众国",
    1000084: "艾玛帝国",
    1000179: "艾玛帝国",
    1000086: "艾玛帝国",
    1000072: "艾玛帝国",
    1000120: "盖伦特联邦",
    1000181: "盖伦特联邦",
    1000107: "盖伦特联邦",
    1000112: "盖伦特联邦",
    1000051: "米玛塔尔共和国",
    1000182: "米玛塔尔共和国",
    1000049: "米玛塔尔共和国",
    1000050: "米玛塔尔共和国",
    1000130: "姐妹会与中立",
    1000125: "姐妹会与中立",
    1000137: "姐妹会与中立",
    1000177: "姐妹会与中立",
    1000127: "海盗势力",
    1000135: "海盗势力",
    1000161: "海盗势力",
    1000162: "海盗势力",
    1000132: "海盗势力",
}

_FACTION_LABELS_EN: dict[str, str] = {
    "加达里合众国": "Caldari State",
    "艾玛帝国": "Amarr Empire",
    "盖伦特联邦": "Gallente Federation",
    "米玛塔尔共和国": "Minmatar Republic",
    "姐妹会与中立": "Sisters of EVE and neutral",
    "海盗势力": "Pirate factions",
    "其他势力": "Other factions",
}


def _faction_label(corp_id: int) -> str:
    """军团所属阵营的显示名；en-US 返回英文阵营名。"""
    from services.infra.ui_text import is_english

    faction = CORP_FACTION_MAP.get(corp_id, "其他势力")
    if is_english():
        return _FACTION_LABELS_EN.get(faction, faction)
    return faction


#: 默认销售税率（卖单成交扣减）
DEFAULT_SALES_TAX_RATE = 0.036

#: 默认经纪人费率（挂卖单扣减）
DEFAULT_BROKER_FEE_RATE = 0.03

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

_ETAG_LOCK = threading.Lock()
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
    with _ETAG_LOCK:
        cached_etag = _ETAG_CACHE.get(int(corp_id))
    if cached_etag:
        headers["If-None-Match"] = cached_etag

    max_attempts = 3
    for attempt in range(max_attempts):
        wait_s = 0.0
        try:
            await GLOBAL_ESI_LIMITER.acquire()
            async with session.get(url, headers=headers, timeout=aiohttp.ClientTimeout(total=timeout_s)) as resp:
                if resp.status == 304:
                    return int(corp_id), None, cached_etag, True
                if resp.status in (420, 429):
                    retry_after = resp.headers.get("Retry-After") or resp.headers.get("X-ESI-Error-Limit-Reset") or ""
                    wait_s = float(min(int(retry_after) if str(retry_after).isdigit() else 5 * (2**attempt), 60))
                    if attempt + 1 >= max_attempts:
                        log.warning("LP store fetch rate-limited corp_id=%s status=%s", corp_id, resp.status)
                        return int(corp_id), None, None, False
                elif resp.status >= 500:
                    wait_s = float(min(2**attempt, 8))
                    if attempt + 1 >= max_attempts:
                        log.warning("LP store fetch failed corp_id=%s status=%s", corp_id, resp.status)
                        return int(corp_id), None, None, False
                elif resp.status != 200:
                    log.warning("LP store fetch failed corp_id=%s status=%s", corp_id, resp.status)
                    return int(corp_id), None, None, False
                else:
                    data = await resp.json()
                    etag = resp.headers.get("ETag")
                    if isinstance(data, list):
                        return int(corp_id), data, etag, False
                    return int(corp_id), None, etag, False
        except (TimeoutError, aiohttp.ClientError) as exc:
            if attempt + 1 >= max_attempts:
                log.warning("LP store fetch error corp_id=%s: %s", corp_id, exc)
                return int(corp_id), None, None, False
            wait_s = float(min(2**attempt, 8))
        except Exception as exc:
            log.warning("LP store fetch error corp_id=%s: %s", corp_id, exc)
            return int(corp_id), None, None, False
        if wait_s > 0:
            await asyncio.sleep(wait_s)
    return int(corp_id), None, None, False


async def sync_lp_store_offers_async(
    corps: dict[int, str] | list[int] | None = None,
    _db=None,
    *,
    progress_cb: Callable[[int, int, str], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """异步拉取公开 ESI LP 商店报价并写入 `market.db.lp_store_offers`（支持实时取消与进度回报）。"""
    if corps is None:
        corp_ids = list(DEFAULT_LP_CORPS.keys())
    elif isinstance(corps, dict):
        corp_ids = [int(cid) for cid in corps]
    else:
        corp_ids = [int(cid) for cid in corps]

    def _stopped() -> bool:
        return bool(should_stop and should_stop())

    now_iso = datetime.now(UTC).isoformat()
    if _stopped():
        return {
            "ok": False,
            "cancelled": True,
            "synced_corps": 0,
            "not_modified_corps": 0,
            "failed_corps": 0,
            "total_offers": 0,
            "updated_at": now_iso,
        }

    synced_corps = 0
    not_modified_corps = 0
    failed_corps = 0
    total_offers = 0
    done_corps = 0
    total_corps = len(corp_ids)

    sem = asyncio.Semaphore(6)
    results: list[tuple[int, list[dict[str, Any]] | None, str | None, bool]] = []

    async def _bounded_fetch(session: aiohttp.ClientSession, cid: int) -> None:
        nonlocal done_corps
        if _stopped():
            return
        async with sem:
            if _stopped():
                return
            res = await _fetch_corp_offers(session, cid)
            results.append(res)
            done_corps += 1
            if progress_cb is not None:
                cname = DEFAULT_LP_CORPS.get(cid, str(cid))
                progress_cb(done_corps, total_corps, f"同步 LP 商店 ({done_corps}/{total_corps}): {cname}")

    async with aiohttp.ClientSession(trust_env=True) as session:
        tasks = [asyncio.create_task(_bounded_fetch(session, cid)) for cid in corp_ids]

        async def _watcher() -> None:
            while True:
                await asyncio.sleep(0.2)
                if _stopped():
                    for t in tasks:
                        if not t.done():
                            t.cancel()
                    return

        watcher = asyncio.create_task(_watcher()) if should_stop is not None else None
        try:
            await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            if watcher is not None and not watcher.done():
                watcher.cancel()
                await asyncio.gather(watcher, return_exceptions=True)

    if _stopped():
        return {
            "ok": False,
            "cancelled": True,
            "synced_corps": synced_corps,
            "not_modified_corps": not_modified_corps,
            "failed_corps": failed_corps,
            "total_offers": total_offers,
            "updated_at": now_iso,
        }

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
                with _ETAG_LOCK:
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
        "cancelled": False,
        "synced_corps": synced_corps,
        "not_modified_corps": not_modified_corps,
        "failed_corps": failed_corps,
        "total_offers": total_offers,
        "updated_at": now_iso,
    }


def sync_lp_store_offers(
    corps: dict[int, str] | list[int] | None = None,
    _db=None,
    *,
    progress_cb: Callable[[int, int, str], None] | None = None,
    should_stop: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    """同步包装器：在无运行事件循环时直接 `asyncio.run`；否则新开事件循环执行。"""
    coro = sync_lp_store_offers_async(corps=corps, _db=_db, progress_cb=progress_cb, should_stop=should_stop)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()


__all__ = [
    "CORP_FACTION_MAP",
    "DEFAULT_BROKER_FEE_RATE",
    "DEFAULT_LP_CORPS",
    "DEFAULT_SALES_TAX_RATE",
    "ESI_LP_OFFERS_URL",
    "JITA_RID",
    "LP_STORE_OFFERS_DDL",
    "_ETAG_CACHE",
    "_ETAG_LOCK",
    "_FACTION_LABELS_EN",
    "_LP_CACHE",
    "_LP_CACHE_LOCK",
    "_LP_CACHE_MAX_SIZE",
    "_LP_CACHE_TTL_SEC",
    "_attach_lp_names",
    "_attach_lp_names_inplace",
    "_faction_label",
    "_fetch_corp_offers",
    "_load_daily_isk_30d",
    "_load_daily_stats_30d",
    "_load_latest_prices",
    "_lp_cache_generation",
    "_lp_cache_get",
    "_lp_cache_set",
    "_table_exists",
    "get_lp_exchange_rates",
    "sync_lp_store_offers",
    "sync_lp_store_offers_async",
]
