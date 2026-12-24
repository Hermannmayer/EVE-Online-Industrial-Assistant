"""市场脉冲（产业链/宏观/PLEX&SP/LP）与关注列表 API。"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from core.constants import TRADE_HUB_IDS
from core.logger import log
from services import history_parquet_store
from services.database_manager import get_db
from services.event_bus import EVENT_WATCHLIST_CHANGED, get_event_bus

router = APIRouter()

_REGION_ID_BY_NAME: dict[str, int] = {k.lower(): int(v) for k, v in TRADE_HUB_IDS.items()}
_REGION_NAME_BY_ID: dict[int, str] = {int(v): k for k, v in TRADE_HUB_IDS.items()}
_PLEX_TYPE_ID = 44992
_PLEX_REGION_ID = 19000001
_SKILL_INJECTOR_TYPE_ID = 40520
_SKILL_EXTRACTOR_TYPE_ID = 40519


def _table_exists(db_key: str, table_name: str) -> bool:
    row = get_db().query_one(
        db_key,  # type: ignore[arg-type]
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    )
    return row is not None


def _resolve_region_id(region: str | None = None, region_id: int | None = None) -> int:
    if region_id and int(region_id) > 0:
        return int(region_id)
    key = (region or "").strip().lower()
    if key in _REGION_ID_BY_NAME:
        return _REGION_ID_BY_NAME[key]
    return int(TRADE_HUB_IDS.get("Jita", 10000002))


def _resolve_type_names(type_ids: list[int]) -> dict[int, str]:
    clean = sorted({int(t) for t in type_ids if int(t) > 0})
    if not clean:
        return {}
    db = get_db()
    ph = ",".join("?" for _ in clean)
    if _table_exists("ref", "item"):
        try:
            rows = db.query_all(
                "ref",
                f"SELECT type_id, zh_name, en_name FROM item WHERE type_id IN ({ph})",
                tuple(clean),
            )
            return {
                int(dict(r)["type_id"]): str(
                    dict(r).get("zh_name") or dict(r).get("en_name") or f"Type #{dict(r)['type_id']}"
                )
                for r in rows
            }
        except Exception:
            log.debug("从 item 解析物品名称失败", exc_info=True)
    if _table_exists("ref", "invTypes"):
        try:
            rows = db.query_all(
                "ref",
                f"SELECT typeID, typeName FROM invTypes WHERE typeID IN ({ph})",
                tuple(clean),
            )
            return {int(dict(r)["typeID"]): str(dict(r)["typeName"]) for r in rows}
        except Exception:
            log.debug("从 invTypes 解析物品名称失败", exc_info=True)
    return {}


def _resolve_corp_names(corp_ids: list[int]) -> dict[int, str]:
    clean = sorted({int(c) for c in corp_ids if int(c) > 0})
    if not clean:
        return {}
    db = get_db()
    if _table_exists("ref", "npc_corporation"):
        ph = ",".join("?" for _ in clean)
        try:
            rows = db.query_all(
                "ref",
                f"SELECT corporation_id AS cid, zh_name, en_name FROM npc_corporation WHERE corporation_id IN ({ph})",
                tuple(clean),
            )
            if rows:
                return {
                    int(dict(r)["cid"]): str(dict(r).get("zh_name") or dict(r).get("en_name") or "")
                    for r in rows
                    if dict(r).get("zh_name") or dict(r).get("en_name")
                }
        except Exception:
            log.debug("从 npc_corporation 解析军团名称失败", exc_info=True)
    for table, id_col, name_col in (
        ("invNames", "itemID", "itemName"),
        ("crpNPCCorporations", "corporationID", "corporationName"),
    ):
        if not _table_exists("ref", table):
            continue
        ph = ",".join("?" for _ in clean)
        try:
            rows = db.query_all(
                "ref",
                f"SELECT {id_col} AS cid, {name_col} AS cname FROM {table} WHERE {id_col} IN ({ph})",
                tuple(clean),
            )
            if rows:
                return {int(dict(r)["cid"]): str(dict(r)["cname"]) for r in rows if dict(r).get("cname")}
        except Exception:
            log.debug("解析军团名称失败 table=%s", table, exc_info=True)
    return {}


def _latest_prices_map(type_ids: list[int], region_id: int = 10000002) -> dict[int, dict[str, Any]]:
    clean = sorted({int(t) for t in type_ids if int(t) > 0})
    if not clean or not _table_exists("mkt", "market_prices"):
        return {}
    ph = ",".join("?" for _ in clean)
    try:
        rows = get_db().query_all(
            "mkt",
            f"SELECT type_id, buy_price, sell_price, buy_volume, sell_volume, fetch_time "
            f"FROM market_prices WHERE region_id = ? AND type_id IN ({ph})",
            (int(region_id), *clean),
        )
        out: dict[int, dict[str, Any]] = {}
        for raw in rows:
            r = dict(raw)
            tid = int(r["type_id"])
            if tid not in out or str(r.get("fetch_time") or "") >= str(out[tid].get("fetch_time") or ""):
                out[tid] = r
        return out
    except Exception:
        log.debug("批量查询最新市场报价失败", exc_info=True)
        return {}


def _compute_ma(values: list[float], window: int) -> list[float | None]:
    out: list[float | None] = []
    acc = 0.0
    for idx, val in enumerate(values):
        acc += val
        if idx >= window:
            acc -= values[idx - window]
        if idx >= window - 1:
            out.append(round(acc / window, 4))
        else:
            out.append(None)
    return out


def _read_item_history(type_id: int, region_id: int, days: int) -> tuple[list[dict[str, Any]], str]:
    if history_parquet_store.has_parquet_history():
        rows = history_parquet_store.query_item_history(type_id, region_id=region_id, days=days)
        if rows:
            return rows, "parquet"
    if not _table_exists("mkt", "price_history"):
        return [], "none"
    try:
        raw_rows = get_db().query_all(
            "mkt",
            "SELECT date, average, highest, lowest, volume, order_count "
            "FROM price_history WHERE type_id = ? AND region_id = ? "
            "ORDER BY date DESC LIMIT ?",
            (int(type_id), int(region_id), max(1, int(days))),
        )
        rows = [dict(r) for r in reversed(raw_rows)]
        return rows, "sqlite"
    except Exception:
        log.warning("读取 SQLite price_history 失败 type_id=%s", type_id, exc_info=True)
        return [], "error"


def _parse_float_opt(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        num = float(value)
        return num if num >= 0 else None
    except (TypeError, ValueError):
        return None


def _watchlist_table_name() -> str | None:
    if _table_exists("user", "watchlist_items"):
        return "watchlist_items"
    if _table_exists("user", "watchlist"):
        return "watchlist"
    return None


def _resolve_added_price(type_id: int, region_id: int) -> float | None:
    jita_id = int(TRADE_HUB_IDS.get("Jita", 10000002))
    candidates = [int(region_id)]
    if jita_id not in candidates:
        candidates.append(jita_id)
    for rid in candidates:
        prices = _latest_prices_map([int(type_id)], rid)
        sell = prices.get(int(type_id), {}).get("sell_price")
        if sell is not None and float(sell) > 0:
            return float(sell)
    return None


@router.get("/watchlist")
def list_watchlist() -> dict[str, Any]:
    """查询关注物品列表及最新报价与名称（按每行 region_id 查价）。"""
    table = _watchlist_table_name()
    if not table:
        return {"items": []}
    db = get_db()
    rows = [dict(r) for r in db.query_all("user", f"SELECT * FROM {table} ORDER BY id DESC")]
    default_rid = int(TRADE_HUB_IDS.get("Jita", 10000002))
    type_ids = [int(r["type_id"]) for r in rows if r.get("type_id")]
    names = _resolve_type_names(type_ids)
    tids_by_region: dict[int, list[int]] = {}
    for r in rows:
        tid = int(r.get("type_id") or 0)
        if tid <= 0:
            continue
        rid = int(r.get("region_id") or _resolve_region_id(r.get("region"), None) or default_rid)
        tids_by_region.setdefault(rid, []).append(tid)
    prices_by_region: dict[int, dict[int, dict[str, Any]]] = {
        rid: _latest_prices_map(tids, rid) for rid, tids in tids_by_region.items()
    }
    enriched: list[dict[str, Any]] = []
    for r in rows:
        tid = int(r.get("type_id") or 0)
        rid = int(r.get("region_id") or _resolve_region_id(r.get("region"), None) or default_rid)
        p = prices_by_region.get(rid, {}).get(tid, {})
        buy_th = r.get("price_threshold_buy", r.get("buy_threshold"))
        sell_th = r.get("price_threshold_sell", r.get("sell_threshold"))
        enriched.append(
            {
                **r,
                "name": names.get(tid, f"Type #{tid}"),
                "region": r.get("region") or _REGION_NAME_BY_ID.get(rid, str(rid)),
                "region_id": rid,
                "price_threshold_buy": buy_th,
                "price_threshold_sell": sell_th,
                "buy_threshold": buy_th,
                "sell_threshold": sell_th,
                "last_buy_price": p.get("buy_price", r.get("last_buy_price")),
                "last_sell_price": p.get("sell_price", r.get("last_sell_price")),
            }
        )
    return {"items": enriched}


@router.post("/watchlist")
def add_watchlist_item(payload: dict[str, Any]) -> dict[str, Any]:
    """向关注列表添加或更新物品（新增时记录 added_price 锚点）。"""
    db = get_db()
    tid = int(payload.get("type_id") or 0)
    if tid <= 0:
        raise HTTPException(status_code=400, detail="type_id 必须为正整数")
    rid = _resolve_region_id(payload.get("region"), payload.get("region_id"))
    note = str(payload.get("note") or "")
    buy_th = _parse_float_opt(payload.get("price_threshold_buy", payload.get("buy_threshold")))
    sell_th = _parse_float_opt(payload.get("price_threshold_sell", payload.get("sell_threshold")))
    vol_ratio = _parse_float_opt(payload.get("volume_ratio_threshold"))
    min_spread = _parse_float_opt(payload.get("min_net_spread_pct"))
    added_price: float | None = None
    table = _watchlist_table_name() or "watchlist_items"
    if table == "watchlist_items":
        existing = db.query_one(
            "user",
            "SELECT id, added_price FROM watchlist_items WHERE type_id = ? AND region_id = ?",
            (tid, rid),
        )
        if existing:
            added_price = existing["added_price"]
            db.execute_write(
                "user",
                "UPDATE watchlist_items SET note = ?, price_threshold_buy = ?, price_threshold_sell = ?, "
                "volume_ratio_threshold = ?, min_net_spread_pct = ?, "
                "updated_at = datetime('now') WHERE id = ?",
                (note, buy_th, sell_th, vol_ratio, min_spread, int(existing["id"])),
            )
        else:
            added_price = _resolve_added_price(tid, rid)
            db.execute_write(
                "user",
                "INSERT INTO watchlist_items (type_id, region_id, note, price_threshold_buy, price_threshold_sell, "
                "volume_ratio_threshold, min_net_spread_pct, added_price) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (tid, rid, note, buy_th, sell_th, vol_ratio, min_spread, added_price),
            )
    else:
        region_name = str(payload.get("region") or _REGION_NAME_BY_ID.get(rid, "Jita"))
        db.execute_write(
            "user",
            "INSERT OR IGNORE INTO watchlist (type_id, region, note) VALUES (?, ?, ?)",
            (tid, region_name, note),
        )
    get_event_bus().publish(EVENT_WATCHLIST_CHANGED, {"action": "add", "type_id": tid, "region_id": rid})
    return {"ok": True, "type_id": tid, "region_id": rid, "added_price": added_price}


def _find_watchlist_row(db: Any, table: str, item_id: int) -> dict[str, Any] | None:
    row = db.query_one("user", f"SELECT * FROM {table} WHERE id = ? LIMIT 1", (int(item_id),))
    if row is not None:
        return dict(row)
    row = db.query_one("user", f"SELECT * FROM {table} WHERE type_id = ? LIMIT 1", (int(item_id),))
    return dict(row) if row is not None else None


@router.patch("/watchlist/{item_id}")
def update_watchlist_item(item_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    """更新关注物品的买卖价阈值与备注（优先按主键 id 精确操作，兼容按 type_id 兜底）。"""
    table = _watchlist_table_name()
    if not table:
        raise HTTPException(status_code=404, detail="关注列表表不存在")
    db = get_db()
    cur = _find_watchlist_row(db, table, item_id)
    if cur is None:
        raise HTTPException(status_code=404, detail=f"关注列表中未找到 id/type_id={item_id}")
    row_id = int(cur["id"])
    if table == "watchlist_items":
        note = str(payload["note"]) if "note" in payload else str(cur.get("note") or "")
        buy_th = (
            _parse_float_opt(payload.get("price_threshold_buy", payload.get("buy_threshold")))
            if ("price_threshold_buy" in payload or "buy_threshold" in payload)
            else cur.get("price_threshold_buy")
        )
        sell_th = (
            _parse_float_opt(payload.get("price_threshold_sell", payload.get("sell_threshold")))
            if ("price_threshold_sell" in payload or "sell_threshold" in payload)
            else cur.get("price_threshold_sell")
        )
        vol_ratio = (
            _parse_float_opt(payload.get("volume_ratio_threshold"))
            if "volume_ratio_threshold" in payload
            else cur.get("volume_ratio_threshold")
        )
        min_spread = (
            _parse_float_opt(payload.get("min_net_spread_pct"))
            if "min_net_spread_pct" in payload
            else cur.get("min_net_spread_pct")
        )
        db.execute_write(
            "user",
            "UPDATE watchlist_items SET note = ?, price_threshold_buy = ?, price_threshold_sell = ?, "
            "volume_ratio_threshold = ?, min_net_spread_pct = ?, updated_at = datetime('now') WHERE id = ?",
            (note, buy_th, sell_th, vol_ratio, min_spread, row_id),
        )
        updated = db.query_one("user", "SELECT * FROM watchlist_items WHERE id = ? LIMIT 1", (row_id,))
        get_event_bus().publish(
            EVENT_WATCHLIST_CHANGED,
            {"action": "update", "id": row_id, "type_id": int(cur.get("type_id") or 0)},
        )
        return {"ok": True, "item": dict(updated) if updated else {}}

    note = str(payload["note"]) if "note" in payload else str(cur.get("note") or "")
    db.execute_write("user", "UPDATE watchlist SET note = ? WHERE id = ?", (note, row_id))
    get_event_bus().publish(
        EVENT_WATCHLIST_CHANGED,
        {"action": "update", "id": row_id, "type_id": int(cur.get("type_id") or 0)},
    )
    return {"ok": True, "id": row_id, "type_id": int(cur.get("type_id") or 0), "note": note}


@router.delete("/watchlist/{item_id}")
def delete_watchlist_item(item_id: int) -> dict[str, Any]:
    """从关注列表移除物品（优先按主键 id 精确删除，兼容按 type_id 兜底）。"""
    table = _watchlist_table_name()
    deleted_id: int | None = None
    deleted_tid: int | None = None
    if table:
        db = get_db()
        cur = _find_watchlist_row(db, table, item_id)
        if cur is not None:
            deleted_id = int(cur["id"])
            deleted_tid = int(cur.get("type_id") or 0)
            db.execute_write("user", f"DELETE FROM {table} WHERE id = ?", (deleted_id,))
            get_event_bus().publish(
                EVENT_WATCHLIST_CHANGED,
                {"action": "delete", "id": deleted_id, "type_id": deleted_tid},
            )
    return {"ok": True, "id": deleted_id, "type_id": deleted_tid if deleted_tid is not None else int(item_id)}


@router.get("/overview")
def pulse_overview() -> dict[str, Any]:
    """返回市场脉冲概览：Parquet 历史最新日期、热点指数与产业链快照。"""
    pq_ready = history_parquet_store.has_parquet_history()
    latest = history_parquet_store.query_latest_history_date() if pq_ready else None
    db = get_db()
    indices: list[dict[str, Any]] = []
    if _table_exists("mkt", "market_index_daily"):
        indices = [
            dict(r)
            for r in db.query_all(
                "mkt",
                "SELECT * FROM market_index_daily ORDER BY date DESC LIMIT 60",
            )
        ]
    chains: list[dict[str, Any]] = []
    if _table_exists("mkt", "market_chain_daily"):
        try:
            chains = [
                dict(r)
                for r in db.query_all(
                    "mkt",
                    "SELECT * FROM market_chain_daily ORDER BY date DESC LIMIT 60",
                )
            ]
        except Exception:
            log.debug("读取 market_chain_daily 失败", exc_info=True)
    return {
        "parquet_ready": pq_ready,
        "latest_date": latest,
        "indices": indices,
        "chains": chains,
    }


@router.get("/plex")
def pulse_plex(days: int = Query(default=90, ge=7, le=365)) -> dict[str, Any]:
    """返回 PLEX 与 SP 关键商品历史走势（优先走 DuckDB Parquet）。"""
    plex_rows, source = _read_item_history(_PLEX_TYPE_ID, _PLEX_REGION_ID, days)
    if not plex_rows:
        plex_rows, source = _read_item_history(_PLEX_TYPE_ID, 10000002, days)
    injector_rows, _ = _read_item_history(_SKILL_INJECTOR_TYPE_ID, 10000002, days)
    extractor_rows, _ = _read_item_history(_SKILL_EXTRACTOR_TYPE_ID, 10000002, days)
    return {
        "type_id": _PLEX_TYPE_ID,
        "name": "伊甸币 (PLEX)",
        "source": source,
        "history": plex_rows,
        "sp": {
            "injector_history": injector_rows,
            "extractor_history": extractor_rows,
        },
    }


@router.get("/item/{type_id}/kline")
def item_kline(
    type_id: int,
    days: int = Query(default=120, ge=7, le=365),
    region_id: int = Query(default=10000002),
) -> dict[str, Any]:
    """读取单品日线（优先 DuckDB Parquet，回退 SQLite）并计算 MA5/MA10/MA20。"""
    eff_region_id = (
        _PLEX_REGION_ID if (int(type_id) == _PLEX_TYPE_ID and int(region_id) == 10000002) else int(region_id)
    )
    rows, source = _read_item_history(int(type_id), eff_region_id, int(days))
    if not rows and eff_region_id != int(region_id):
        rows, source = _read_item_history(int(type_id), int(region_id), int(days))
    closes = [float(r.get("average") or 0.0) for r in rows]
    ma5 = _compute_ma(closes, 5)
    ma10 = _compute_ma(closes, 10)
    ma20 = _compute_ma(closes, 20)
    names = _resolve_type_names([int(type_id)])
    candles = []
    for idx, r in enumerate(rows):
        avg = float(r.get("average") or 0.0)
        high = float(r.get("highest") or avg)
        low = float(r.get("lowest") or avg)
        prev_avg = float(rows[idx - 1].get("average") or avg) if idx > 0 else avg
        open_p = prev_avg
        close_p = avg
        candles.append(
            {
                "date": str(r.get("date") or ""),
                "open": round(open_p, 4),
                "close": round(close_p, 4),
                "low": round(min(low, open_p, close_p), 4),
                "high": round(max(high, open_p, close_p), 4),
                "average": round(avg, 4),
                "volume": int(r.get("volume") or 0),
                "order_count": int(r.get("order_count") or 0),
                "ma5": ma5[idx],
                "ma10": ma10[idx],
                "ma20": ma20[idx],
            }
        )
    latest_price = _latest_prices_map([int(type_id)], int(region_id)).get(int(type_id), {})
    return {
        "type_id": int(type_id),
        "name": names.get(int(type_id), f"Type #{type_id}"),
        "region_id": int(region_id),
        "source": source,
        "latest_buy_price": latest_price.get("buy_price"),
        "latest_sell_price": latest_price.get("sell_price"),
        "items": candles,
    }


@router.get("/macro")
def pulse_macro(region_id: int = Query(default=10000002)) -> dict[str, Any]:
    """汇总 6 大典型板块或 market_index_daily 的 1日/7日/30日/90日涨跌幅矩阵。"""
    try:
        from services.market_chain_service import get_macro_sector_matrix

        matrix = get_macro_sector_matrix(region_id=int(region_id))
        if isinstance(matrix, dict) and matrix.get("sectors"):
            return matrix
    except Exception:
        log.warning("调用 get_macro_sector_matrix 失败，将回退 market_index_daily", exc_info=True)

    sectors: list[dict[str, Any]] = []
    if _table_exists("mkt", "market_index_daily"):
        rows = [
            dict(r)
            for r in get_db().query_all(
                "mkt",
                "SELECT type_id, date, price, volume FROM market_index_daily "
                "WHERE region_id = ? ORDER BY type_id ASC, date ASC",
                (int(region_id),),
            )
        ]
        grouped: dict[int, list[dict[str, Any]]] = {}
        for r in rows:
            grouped.setdefault(int(r["type_id"]), []).append(r)
        names = _resolve_type_names(list(grouped.keys()))

        def _pct(pts: list[dict[str, Any]], offset: int) -> float | None:
            if len(pts) <= offset:
                return None
            base = float(pts[-1 - offset].get("price") or 0.0)
            cur = float(pts[-1].get("price") or 0.0)
            if base <= 0:
                return None
            return round((cur - base) / base * 100.0, 2)

        for tid, pts in grouped.items():
            latest = pts[-1]
            sectors.append(
                {
                    "key": f"idx_{tid}",
                    "name": names.get(tid, f"指数 #{tid}"),
                    "item_count": 1,
                    "daily_isk_30d": float(latest.get("price") or 0.0) * float(latest.get("volume") or 0.0),
                    "chg_1d": _pct(pts, 1),
                    "chg_7d": _pct(pts, 7),
                    "chg_30d": _pct(pts, 30),
                    "chg_90d": _pct(pts, 90),
                    "benchmarks": [],
                }
            )
    return {
        "region_id": int(region_id),
        "updated_date": None,
        "sectors": sectors,
    }


@router.get("/lp")
def pulse_lp(
    limit: int = Query(default=150, ge=10, le=500),
    corp_id: int = Query(default=0),
    q: str = Query(default=""),
    price_basis: str = Query(default="sell"),
    offer_type: str = Query(default="all"),
    min_profit: float = Query(default=-1e18),
) -> dict[str, Any]:
    """查询 LP 商店兑换排行；若本地无 lp_store_offers 表则返回空列表及友好提示。"""
    if not _table_exists("mkt", "lp_store_offers"):
        return {
            "items": [],
            "total": 0,
            "hint": "本地暂无 lp_store_offers 数据表，请先同步 LP 商店数据后再查看。",
        }
    db = get_db()
    sql = "SELECT corp_id, offer_id, type_id, quantity, lp_cost, isk_cost, ak_cost, req_items_json, updated_at FROM lp_store_offers"
    params: list[Any] = []
    if corp_id and int(corp_id) > 0:
        sql += " WHERE corp_id = ?"
        params.append(int(corp_id))
    raw_rows = [dict(r) for r in db.query_all("mkt", sql, tuple(params))]
    if not raw_rows:
        return {
            "items": [],
            "total": 0,
            "hint": "lp_store_offers 表当前为空，请先同步 LP 商店数据。",
        }

    all_tids: set[int] = set()
    corp_ids: set[int] = set()
    parsed_reqs: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for r in raw_rows:
        all_tids.add(int(r.get("type_id") or 0))
        corp_ids.add(int(r.get("corp_id") or 0))
        cid_key = int(r.get("corp_id") or 0)
        offer_id = int(r.get("offer_id") or 0)
        try:
            req_list = json.loads(str(r.get("req_items_json") or "[]"))
            if isinstance(req_list, list):
                parsed_reqs[(cid_key, offer_id)] = req_list
                for req in req_list:
                    if isinstance(req, dict) and req.get("type_id"):
                        all_tids.add(int(req["type_id"]))
        except (TypeError, ValueError):
            parsed_reqs[(cid_key, offer_id)] = []

    names = _resolve_type_names(list(all_tids))
    corp_names = _resolve_corp_names(list(corp_ids))
    prices = _latest_prices_map(list(all_tids), int(TRADE_HUB_IDS.get("Jita", 10000002)))

    kw = (q or "").strip().lower()
    items: list[dict[str, Any]] = []
    for r in raw_rows:
        tid = int(r.get("type_id") or 0)
        cid = int(r.get("corp_id") or 0)
        offer_id = int(r.get("offer_id") or 0)
        qty = max(1, int(r.get("quantity") or 1))
        lp_cost = int(r.get("lp_cost") or 0)
        isk_cost = float(r.get("isk_cost") or 0.0)
        item_name = names.get(tid, f"Type #{tid}")
        corp_name = corp_names.get(cid, f"军团 #{cid}")
        if kw and kw not in item_name.lower() and kw not in corp_name.lower() and kw != str(tid):
            continue
        p = prices.get(tid, {})
        is_bpc = "蓝图" in item_name or "Blueprint" in item_name
        if offer_type == "bpc" and not is_bpc:
            continue
        if offer_type == "item" and is_bpc:
            continue
        sell_price = float(p.get("sell_price") or 0.0)
        buy_price = float(p.get("buy_price") or 0.0)
        unit_val = buy_price if price_basis == "buy" else sell_price
        gross_value = unit_val * qty
        req_cost = 0.0
        for req in parsed_reqs.get((cid, offer_id), []):
            rtid = int(req.get("type_id") or 0)
            rqty = float(req.get("quantity") or 0.0)
            rp_row = prices.get(rtid, {})
            rp = float(
                rp_row.get("buy_price" if price_basis == "buy" else "sell_price") or rp_row.get("sell_price") or 0.0
            )
            req_cost += rp * rqty
        net_profit = gross_value - isk_cost - req_cost
        if unit_val > 0 and net_profit < min_profit:
            continue
        isk_per_lp = round(net_profit / lp_cost, 2) if (lp_cost > 0 and unit_val > 0) else None
        items.append(
            {
                "corp_id": cid,
                "corp_name": corp_name,
                "offer_id": offer_id,
                "type_id": tid,
                "name": item_name,
                "quantity": qty,
                "lp_cost": lp_cost,
                "isk_cost": isk_cost,
                "req_cost": round(req_cost, 2),
                "sell_price": sell_price or None,
                "buy_price": buy_price or None,
                "gross_value": round(gross_value, 2) if unit_val > 0 else None,
                "net_profit": round(net_profit, 2) if unit_val > 0 else None,
                "isk_per_lp": isk_per_lp,
                "updated_at": r.get("updated_at"),
            }
        )

    items.sort(key=lambda x: x["isk_per_lp"] if x["isk_per_lp"] is not None else -1e18, reverse=True)
    return {
        "items": items[: int(limit)],
        "total": len(items),
        "hint": None,
    }
