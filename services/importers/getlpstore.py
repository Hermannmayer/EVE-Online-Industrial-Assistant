"""NPC 军团 LP 商店兑换比例同步与只读查询。

公开 ESI 端点（无需 OAuth 令牌）：
  GET https://esi.evetech.net/latest/loyalty/stores/{corp_id}/offers/

表 `lp_store_offers` 位于 `market.db`，属于可重建缓存，不进 `schema_migrations.py`。
"""

from __future__ import annotations

import asyncio
import json
import math
import sqlite3
import threading
import time
from datetime import UTC, datetime
from typing import Any

import aiohttp

from core.logger import log
from domain.market_depth import sell_price_reliable
from services.esi.client import GLOBAL_ESI_LIMITER
from services.industry.bom_cost_engine import (
    _calc_effective_qty,
    _resolve_system_cost_index,
    batch_load_blueprint_materials,
)
from services.infra.database_manager import get_db
from services.infra.name_resolver import resolve_item_names_batch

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

    sem = asyncio.Semaphore(6)

    async def _bounded_fetch(session: aiohttp.ClientSession, cid: int):
        async with sem:
            return await _fetch_corp_offers(session, cid)

    async with aiohttp.ClientSession(trust_env=True) as session:
        results = await asyncio.gather(*(_bounded_fetch(session, cid) for cid in corp_ids))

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
    """读取指定星域最新 `market_prices` 行（只读，含 EIV 用 adjusted_price）。"""
    if not _table_exists(conn, "market_prices"):
        return {}
    cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(market_prices)").fetchall()}
    adj_col = "adjusted_price" if "adjusted_price" in cols else "0.0"
    sql = f"SELECT type_id, buy_price, sell_price, {adj_col}, buy_volume, sell_volume FROM market_prices WHERE region_id = ?"
    prices: dict[int, dict[str, Any]] = {}
    for type_id, buy_p, sell_p, adj_p, buy_v, sell_v in conn.execute(sql, (region_id,)).fetchall():
        prices[int(type_id)] = {
            "buy_price": float(buy_p or 0.0),
            "sell_price": float(sell_p or 0.0),
            "adjusted_price": float(adj_p or 0.0),
            "buy_volume": float(buy_v or 0.0),
            "sell_volume": float(sell_v or 0.0),
        }
    return prices


def _load_daily_stats_30d(conn: sqlite3.Connection, region_id: int) -> dict[int, tuple[float, float]]:
    """计算最近 30 天（按最新日期向前 30 天）各物品的 `(日均ISK成交额, 日均成交量)`。"""
    if not _table_exists(conn, "price_history"):
        return {}
    row = conn.execute("SELECT MAX(date) FROM price_history WHERE region_id = ?", (region_id,)).fetchone()
    if not row or not row[0]:
        return {}
    out: dict[int, tuple[float, float]] = {}
    for type_id, total_isk, total_vol in conn.execute(
        """SELECT type_id, SUM(average * volume), SUM(volume)
           FROM price_history
           WHERE region_id = ? AND date >= date(?, '-29 days')
           GROUP BY type_id""",
        (region_id, str(row[0])),
    ).fetchall():
        out[int(type_id)] = (float(total_isk or 0.0) / 30.0, float(total_vol or 0.0) / 30.0)
    return out


def _load_daily_isk_30d(conn: sqlite3.Connection, region_id: int) -> dict[int, float]:
    """计算最近 30 天（按最新日期向前 30 天）各物品的日均 ISK 成交额（只读）。"""
    return {tid: stats[0] for tid, stats in _load_daily_stats_30d(conn, region_id).items()}


_LP_CACHE_LOCK = threading.Lock()
_LP_CACHE_TTL_SEC = 300.0
_LP_CACHE_MAX_SIZE = 16
_LP_CACHE: dict[tuple, tuple[float, list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]] = {}


def _lp_cache_generation() -> int:
    try:
        from services.esi.data_sync_service import get_cache_generation

        return int(get_cache_generation())
    except Exception:
        log.debug("读取 LP 缓存代次失败，回退到 0", exc_info=True)
        return 0


def _lp_cache_get(key: tuple) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]] | None:
    now = time.monotonic()
    with _LP_CACHE_LOCK:
        entry = _LP_CACHE.get(key)
        if not entry:
            return None
        ts, all_rows, factions, corps = entry
        if (now - ts) >= _LP_CACHE_TTL_SEC:
            _LP_CACHE.pop(key, None)
            return None
        return all_rows, factions, corps


def _lp_cache_set(
    key: tuple,
    all_rows: list[dict[str, Any]],
    factions: list[dict[str, Any]],
    corps: list[dict[str, Any]],
) -> None:
    now = time.monotonic()
    with _LP_CACHE_LOCK:
        if len(_LP_CACHE) >= _LP_CACHE_MAX_SIZE:
            oldest_key = min(_LP_CACHE, key=lambda k: _LP_CACHE[k][0])
            _LP_CACHE.pop(oldest_key, None)
        _LP_CACHE[key] = (now, all_rows, factions, corps)


def get_lp_exchange_rates(
    region_id: int = JITA_RID,
    limit: int = 200,
    min_daily_isk: float = 0.0,
    faction: str = "",
    corp_id: int = 0,
    price_mode: str = "sell",
    query: str = "",
    offer_type: str = "all",
    sales_tax_pct: float | None = None,
    broker_fee_pct: float | None = None,
    solar_system_id: int | None = None,
    _db=None,
) -> dict[str, Any]:
    """只读计算 LP 兑换率榜（ISK/LP 降序），支持阵营/军团/成交额/关键词/买卖价模式/报价类型/税率筛选。

    表 `lp_store_offers` 不存在或为空时，返回 `{"synced": False, "updated_at": None, "rows": [], "factions": []}`。
    成品公式：`net_profit = ref_price * quantity * (1 - tax_rate) - isk_cost - req_cost`。
    BPC 公式：`net_profit = product_price * product_qty * offer_qty * (1 - tax_rate) - isk_cost - req_cost - build_cost`（ME 0，含安装费）。
    另提供双口径净利润指标：
    - `instant_isk_per_lp`：直接吃买单即时出货（仅扣销售税，无经纪人费）
    - `order_isk_per_lp`：挂卖单出货（扣销售税 + 经纪人费）
    - `liquidity_score`：`max(0.0, order_isk_per_lp) * log10(max(1.0, daily_isk_30d))`（若日成交额 ≤ 0 则为 0.0）
    """
    top = max(0, int(limit))
    mode = "buy" if str(price_mode or "").strip().lower() == "buy" else "sell"
    faction_filter = str(faction or "").strip()
    corp_filter = int(corp_id or 0)
    query_lower = str(query or "").strip().lower()
    type_filter = str(offer_type or "all").strip().lower()
    if type_filter not in ("all", "item", "bpc"):
        type_filter = "all"
    tax_rate = DEFAULT_SALES_TAX_RATE if sales_tax_pct is None else max(0.0, float(sales_tax_pct)) / 100.0
    broker_rate = DEFAULT_BROKER_FEE_RATE if broker_fee_pct is None else max(0.0, float(broker_fee_pct)) / 100.0

    conn_mgr = _db or get_db()
    from services.infra.ui_text import language

    with conn_mgr.connect("mkt", "ref") as conn:
        if not _table_exists(conn, "lp_store_offers"):
            return {"synced": False, "updated_at": None, "rows": [], "factions": []}

        meta = conn.execute("SELECT COUNT(*), MAX(updated_at) FROM lp_store_offers").fetchone()
        if not meta or int(meta[0] or 0) == 0:
            return {"synced": False, "updated_at": None, "rows": [], "factions": []}
        updated_at = str(meta[1]) if meta[1] else None

        cache_gen = _lp_cache_generation()
        base_cache_key = (
            int(region_id),
            mode,
            round(tax_rate, 6),
            round(broker_rate, 6),
            int(solar_system_id) if solar_system_id else 0,
            updated_at,
            cache_gen,
            language(),
        )
        cached_base = _lp_cache_get(base_cache_key)
        if cached_base is not None:
            all_rows_cached, factions_summary, corps_summary = cached_base
            candidates = [
                r
                for r in all_rows_cached
                if (type_filter == "all" or r.get("offer_type") == type_filter)
                and float(r.get("daily_isk_30d") or 0.0) >= float(min_daily_isk or 0.0)
                and (corp_filter <= 0 or int(r.get("corp_id") or 0) == corp_filter)
                and (not faction_filter or str(r.get("faction") or "") == faction_filter)
                and (
                    not query_lower
                    or query_lower in str(r.get("name") or "").lower()
                    or query_lower in str(r.get("en_name") or "").lower()
                    or query_lower in str(r.get("corp_name") or "").lower()
                    or query_lower in str(r.get("faction") or "").lower()
                    or query_lower in str(r.get("product_name") or "").lower()
                )
            ]
            cap_top = None if (limit is not None and int(limit) <= 0) else top
            return {
                "synced": True,
                "updated_at": updated_at,
                "rows": candidates if cap_top is None else candidates[:cap_top],
                "factions": factions_summary,
                "corps": corps_summary,
            }

        prices = _load_latest_prices(conn, region_id)
        daily_stats_map = _load_daily_stats_30d(conn, region_id)

        raw_offers = conn.execute(
            """SELECT corp_id, offer_id, type_id, quantity, lp_cost, isk_cost, ak_cost, req_items_json
               FROM lp_store_offers
               WHERE lp_cost > 0"""
        ).fetchall()

        offer_tids = sorted({int(r[2]) for r in raw_offers if r[2]})
        blueprint_cat_ids: set[int] = set()
        if offer_tids and _table_exists(conn, "item", schema="ref"):
            try:
                cols = {str(r[1]) for r in conn.execute("PRAGMA ref.table_info(item)").fetchall()}
                if "category_id" in cols:
                    for start in range(0, len(offer_tids), 900):
                        chunk = offer_tids[start : start + 900]
                        ph = ",".join("?" * len(chunk))
                        for (btid,) in conn.execute(
                            f"SELECT type_id FROM ref.item WHERE category_id = 9 AND type_id IN ({ph})",
                            chunk,
                        ).fetchall():
                            blueprint_cat_ids.add(int(btid))
            except Exception:
                log.debug("services/importers/getlpstore.py:370 suppressed exception", exc_info=True)

        system_cost_idx = _resolve_system_cost_index(conn, solar_system_id, activity="manufacturing", schema="ref")

        bp_product_map: dict[int, tuple[int, int]] = {}
        bp_materials_map: dict[int, list[tuple[int, float]]] = {}
        if offer_tids:
            try:
                with conn_mgr.connect("bp") as bconn:
                    if _table_exists(bconn, "blueprint_products"):
                        for start in range(0, len(offer_tids), 900):
                            chunk = offer_tids[start : start + 900]
                            ph = ",".join("?" * len(chunk))
                            for btid, pid, pqty in bconn.execute(
                                f"""SELECT blueprint_type_id, product_type_id, quantity
                                    FROM blueprint_products
                                    WHERE activity = 'manufacturing' AND blueprint_type_id IN ({ph})""",
                                chunk,
                            ).fetchall():
                                if btid is not None and pid is not None:
                                    bp_product_map.setdefault(int(btid), (int(pid), max(1, int(pqty or 1))))
                    if bp_product_map:
                        bp_materials_map = batch_load_blueprint_materials(
                            bconn, bp_product_map.keys(), activity="manufacturing", bp_schema="main"
                        )
            except Exception:
                log.debug("services/importers/getlpstore.py:396 suppressed exception", exc_info=True)

        all_valid: list[dict[str, Any]] = []
        faction_agg: dict[str, dict[str, Any]] = {}
        corp_agg: dict[int, dict[str, Any]] = {}
        for row_corp_id, offer_id, type_id, quantity, lp_cost, isk_cost, ak_cost, req_items_json in raw_offers:
            cid = int(row_corp_id)
            tid = int(type_id)
            qty = max(1, int(quantity or 1))
            lp = int(lp_cost or 0)
            if lp <= 0:
                continue

            is_bpc = (tid in blueprint_cat_ids) or (tid in bp_product_map)
            row_offer_type = "bpc" if is_bpc else "item"
            if type_filter != "all" and row_offer_type != type_filter:
                continue

            build_cost = 0.0
            install_fee = 0.0
            product_type_id = 0
            product_qty = 1

            if is_bpc:
                prod_info = bp_product_map.get(tid)
                if not prod_info:
                    continue
                product_type_id, product_qty = prod_info
                mats = bp_materials_map.get(tid, [])
                mat_missing = False
                eiv = 0.0
                for mat_tid, mat_qty in mats:
                    if mat_qty <= 0:
                        continue
                    mp_mat = prices.get(mat_tid)
                    if not mp_mat or float(mp_mat["sell_price"]) <= 0:
                        mat_missing = True
                        break
                    eff_qty = _calc_effective_qty(mat_qty, runs=qty, me=0.0)
                    unit_mp = float(mp_mat["sell_price"])
                    build_cost += unit_mp * eff_qty
                    eiv += (float(mp_mat.get("adjusted_price") or 0.0) or unit_mp) * mat_qty * qty
                if mat_missing:
                    continue
                install_fee = eiv * max(0.0, system_cost_idx) * 1.01
                build_cost += install_fee
                target_tid = product_type_id
            else:
                target_tid = tid

            price_row = prices.get(target_tid)
            if not price_row:
                continue
            sell_price = float(price_row["sell_price"])
            buy_price = float(price_row["buy_price"])
            ref_price = buy_price if mode == "buy" else sell_price
            if ref_price <= 0:
                continue
            daily_isk, daily_vol = daily_stats_map.get(target_tid, (0.0, 0.0))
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

            total_cost = float(isk_cost or 0.0) + req_cost + build_cost
            out_units = product_qty * qty if is_bpc else qty
            gross_rev = ref_price * out_units
            net_rev = gross_rev * (1.0 - tax_rate)
            net_profit = net_rev - total_cost
            isk_per_lp = net_profit / lp

            # 双口径净利润：即时吃买单（仅销售税）/ 挂卖单（销售税 + 经纪人费）
            instant_net = (buy_price * out_units * (1.0 - tax_rate)) - total_cost if buy_price > 0 else 0.0
            instant_isk_per_lp = (instant_net / lp) if buy_price > 0 else 0.0
            order_fee_rate = tax_rate + broker_rate
            order_net = (sell_price * out_units * (1.0 - order_fee_rate)) - total_cost if sell_price > 0 else 0.0
            order_isk_per_lp = (order_net / lp) if sell_price > 0 else 0.0
            liquidity_score = max(0.0, order_isk_per_lp) * math.log10(max(1.0, daily_isk)) if daily_isk > 0 else 0.0

            reliable = sell_price_reliable(price_row)
            fac = _faction_label(cid)

            f_entry = faction_agg.setdefault(fac, {"faction": fac, "offer_count": 0, "best_isk_per_lp": isk_per_lp})
            f_entry["offer_count"] += 1
            if isk_per_lp > f_entry["best_isk_per_lp"]:
                f_entry["best_isk_per_lp"] = isk_per_lp

            c_entry = corp_agg.setdefault(
                cid,
                {
                    "corp_id": cid,
                    "corp_name": DEFAULT_LP_CORPS.get(cid, str(cid)),
                    "faction": fac,
                    "offer_count": 0,
                    "best_isk_per_lp": isk_per_lp,
                },
            )
            c_entry["offer_count"] += 1
            if isk_per_lp > c_entry["best_isk_per_lp"]:
                c_entry["best_isk_per_lp"] = isk_per_lp

            all_valid.append(
                {
                    "corp_id": cid,
                    "corp_name": DEFAULT_LP_CORPS.get(cid, str(cid)),
                    "faction": fac,
                    "offer_id": int(offer_id),
                    "type_id": tid,
                    "name": str(tid),
                    "en_name": "",
                    "offer_type": row_offer_type,
                    "product_type_id": product_type_id,
                    "product_name": "",
                    "product_qty": product_qty if is_bpc else 1,
                    "build_cost": round(build_cost, 2),
                    "install_fee": round(install_fee, 2),
                    "quantity": qty,
                    "lp_cost": lp,
                    "isk_cost": float(isk_cost or 0.0),
                    "ak_cost": int(ak_cost or 0),
                    "req_cost": round(req_cost, 2),
                    "req_items_cost": round(req_cost, 2),
                    "sell_price": sell_price,
                    "buy_price": buy_price,
                    "net_profit": round(net_profit, 2),
                    "daily_isk": round(daily_isk, 2),
                    "daily_isk_30d": round(daily_isk, 2),
                    "daily_vol_30d": round(daily_vol, 2),
                    "isk_per_lp": round(isk_per_lp, 2),
                    "instant_isk_per_lp": round(instant_isk_per_lp, 2),
                    "order_isk_per_lp": round(order_isk_per_lp, 2),
                    "liquidity_score": round(liquidity_score, 2),
                    "reliable": reliable,
                }
            )

        factions_summary = sorted(
            [
                {
                    "faction": str(v["faction"]),
                    "offer_count": int(v["offer_count"]),
                    "best_isk_per_lp": round(float(v["best_isk_per_lp"]), 2),
                }
                for v in faction_agg.values()
            ],
            key=lambda x: (-int(str(x["offer_count"])), str(x["faction"])),
        )
        corps_summary = sorted(
            [
                {
                    "corp_id": int(v["corp_id"]),
                    "corp_name": str(v["corp_name"]),
                    "faction": str(v["faction"]),
                    "offer_count": int(v["offer_count"]),
                    "best_isk_per_lp": round(float(v["best_isk_per_lp"]), 2),
                }
                for v in corp_agg.values()
            ],
            key=lambda x: (str(x["faction"]), str(x["corp_name"]), int(str(x["corp_id"]))),
        )

        # 缓存全量排序后的列表（仅当无外部过滤时写入缓存，确保跨军团/阵营/排序全命中）
        is_unfiltered_base = (
            type_filter == "all"
            and float(min_daily_isk or 0.0) <= 0.0
            and corp_filter <= 0
            and not faction_filter
            and not query_lower
        )
        all_valid.sort(key=lambda r: (-r["isk_per_lp"], -r["daily_isk_30d"], r["type_id"]))
        if is_unfiltered_base:
            _attach_lp_names_inplace(conn_mgr, all_valid)
            _lp_cache_set(base_cache_key, list(all_valid), factions_summary, corps_summary)

        candidates = all_valid
        if corp_filter > 0:
            candidates = [r for r in candidates if r["corp_id"] == corp_filter]
        if faction_filter:
            candidates = [r for r in candidates if r["faction"] == faction_filter]

        if not candidates:
            return {
                "synced": True,
                "updated_at": updated_at,
                "rows": [],
                "factions": factions_summary,
                "corps": corps_summary,
            }

        # 如果有关键词过滤或 limit<=0（全量缓存模式），先解析名称再按需截断
        cap_top = None if (limit is not None and int(limit) <= 0) else top
        target_rows = candidates if (query_lower or cap_top is None) else candidates[:cap_top]
        if not is_unfiltered_base:
            _attach_lp_names_inplace(conn_mgr, target_rows)
        if query_lower:
            filtered_rows = [
                r
                for r in target_rows
                if query_lower in r["name"].lower()
                or query_lower in r["en_name"].lower()
                or query_lower in r["corp_name"].lower()
                or query_lower in r["faction"].lower()
                or query_lower in r["product_name"].lower()
            ]
            target_rows = filtered_rows if cap_top is None else filtered_rows[:cap_top]

        return {
            "synced": True,
            "updated_at": updated_at,
            "rows": target_rows,
            "factions": factions_summary,
            "corps": corps_summary,
        }


def _attach_lp_names_inplace(conn_mgr, rows: list[dict[str, Any]]) -> None:
    """用 ref 为主库的连接批量填充中英文名及 BPC 产物名，避免 `no such table: item`。"""
    tids = sorted(
        {int(r["type_id"]) for r in rows}
        | {int(r["product_type_id"]) for r in rows if int(r.get("product_type_id") or 0) > 0}
    )
    if not tids:
        return
    zh_names: dict[int, str] = {}
    en_names: dict[int, str] = {}
    try:
        with conn_mgr.connect("ref") as rconn:
            zh_names = resolve_item_names_batch(rconn, tids)
            if _table_exists(rconn, "item"):
                cols = {str(r[1]) for r in rconn.execute("PRAGMA table_info(item)").fetchall()}
                if "en_name" in cols:
                    for start in range(0, len(tids), 900):
                        chunk = tids[start : start + 900]
                        ph = ",".join("?" * len(chunk))
                        for tid, en in rconn.execute(
                            f"SELECT type_id, en_name FROM item WHERE type_id IN ({ph})",
                            chunk,
                        ).fetchall():
                            if en:
                                en_names[int(tid)] = str(en)
    except Exception:
        log.debug("services/importers/getlpstore.py:642 suppressed exception", exc_info=True)
    for row in rows:
        tid = int(row["type_id"])
        row["name"] = zh_names.get(tid, str(tid))
        row["en_name"] = en_names.get(tid, "")
        pid = int(row.get("product_type_id") or 0)
        if pid > 0:
            row["product_name"] = zh_names.get(pid, str(pid))
        else:
            row["product_name"] = ""


def _attach_lp_names(conn_mgr, updated_at: str | None, top_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """用 ref 为主库的连接调用 `resolve_item_names_batch`，避免 `no such table: item`。"""
    _attach_lp_names_inplace(conn_mgr, top_rows)
    return {
        "synced": True,
        "updated_at": updated_at,
        "rows": top_rows,
    }


__all__ = [
    "CORP_FACTION_MAP",
    "DEFAULT_LP_CORPS",
    "LP_STORE_OFFERS_DDL",
    "get_lp_exchange_rates",
    "sync_lp_store_offers",
    "sync_lp_store_offers_async",
]
