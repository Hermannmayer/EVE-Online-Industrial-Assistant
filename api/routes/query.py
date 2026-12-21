"""物品查询域 API：搜索建议、仪表盘（资产走势/挂单/产线占用）、四宫格详情与全物品浏览。"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException

from core.logger import log
from services import history_parquet_store, item_valuation_service, launcher_service
from services.database_manager import get_db

router = APIRouter()


def _compute_occupancy_safe(plans: list[dict[str, Any]]) -> dict[str, Any]:
    try:
        from services.char_capacity import (
            CAPACITY_LINE_MANUFACTURING as CAPACITY_LINE_MFG,
        )
        from services.char_capacity import (
            CAPACITY_LINE_REACTION,
            CAPACITY_LINE_RESEARCH,
        )
        from services.char_config_resolver import get_character_list

        chars = get_character_list()
        line_types = (CAPACITY_LINE_MFG, CAPACITY_LINE_REACTION, CAPACITY_LINE_RESEARCH)
        usage, rows, summary, slot_total = launcher_service.compute_occupancy_snapshot(plans, chars, line_types)
        return {"summary": summary, "slot_total": slot_total, "rows": rows, "usage": usage}
    except Exception:
        log.debug("计算查询页产线占用失败", exc_info=True)
        return {"summary": "", "slot_total": 0, "rows": [], "usage": {}}


@router.get("/suggest")
def suggest_items(q: str = "", limit: int = 20) -> list[dict[str, Any]]:
    """按中英文名或 type_id 模糊检索物品候选列表。"""
    kw = q.strip()
    if not kw:
        return []
    db = get_db()
    if kw.isdigit():
        return [
            dict(r)
            for r in db.query_all(
                "ref",
                "SELECT type_id, zh_name, en_name, volume FROM item WHERE type_id = ? LIMIT 1",
                (int(kw),),
            )
        ]
    like = f"%{kw}%"
    return [
        dict(r)
        for r in db.query_all(
            "ref",
            "SELECT type_id, zh_name, en_name, volume FROM item WHERE zh_name LIKE ? OR en_name LIKE ? ORDER BY length(zh_name), zh_name LIMIT ?",
            (like, like, min(limit, 50)),
        )
    ]


@router.get("/dashboard")
def get_dashboard(range_key: str = "month") -> dict[str, Any]:
    """返回查询页空闲态仪表盘：产线占用快照、资产曲线序列与买卖挂单汇总。"""
    db = get_db()
    plans = [dict(r) for r in db.query_all("user", "SELECT * FROM production_plans ORDER BY id DESC LIMIT 300")]
    occupancy = _compute_occupancy_safe(plans)

    orders: list[dict[str, Any]] = []
    if _table_exists("user", "open_orders"):
        orders = [
            dict(r)
            for r in db.query_all("user", "SELECT * FROM open_orders ORDER BY is_buy DESC, price DESC LIMIT 300")
        ]
    elif _table_exists("user", "player_orders"):
        orders = [
            dict(r)
            for r in db.query_all(
                "user", "SELECT * FROM player_orders ORDER BY is_buy_order DESC, price DESC LIMIT 300"
            )
        ]
    if orders:
        char_map: dict[int, str] = {}
        if _table_exists("user", "characters"):
            for c in db.query_all("user", "SELECT char_id, name FROM characters"):
                if c["char_id"] is not None:
                    char_map[int(c["char_id"])] = str(c["name"] or "")
        tids = list({int(o["type_id"]) for o in orders if o.get("type_id") is not None})
        meta = (
            {
                int(m["type_id"]): dict(m)
                for m in db.query_by_ids(
                    "ref",
                    "SELECT type_id, zh_name, en_name FROM item WHERE type_id IN ({placeholders})",
                    tids,
                )
            }
            if tids
            else {}
        )
        for o in orders:
            info = meta.get(int(o.get("type_id") or 0), {})
            o.setdefault(
                "name", o.get("type_name") or info.get("zh_name") or info.get("en_name") or str(o.get("type_id") or "")
            )
            if not o.get("char_name") and o.get("char_id") is not None:
                o["char_name"] = char_map.get(int(o["char_id"]), str(o["char_id"]))

    cutoff_days = {"7d": 7, "month": 30, "year": 365, "all": 3650}.get(range_key, 30)
    cutoff_iso = (date.today() - timedelta(days=cutoff_days)).isoformat()
    if _table_exists("user", "asset_snapshots"):
        if range_key == "all":
            asset_rows = [
                dict(r) for r in db.query_all("user", "SELECT * FROM asset_snapshots ORDER BY snap_date ASC LIMIT 1000")
            ]
        else:
            asset_rows = [
                dict(r)
                for r in db.query_all(
                    "user",
                    "SELECT * FROM asset_snapshots WHERE snap_date >= ? ORDER BY snap_date ASC LIMIT 500",
                    (cutoff_iso,),
                )
            ]
    else:
        asset_rows = []

    return {
        "range_key": range_key,
        "occupancy": occupancy,
        "buy_orders": [o for o in orders if o.get("is_buy") or o.get("is_buy_order")],
        "sell_orders": [o for o in orders if not (o.get("is_buy") or o.get("is_buy_order"))],
        "asset_history": asset_rows,
        "parquet_ready": history_parquet_store.has_parquet_history(),
    }


@router.get("/item/{type_id}")
def get_item_detail(type_id: int, region: str = "Jita") -> dict[str, Any]:
    """返回单个物品的四宫格详情：基础属性、5 大中心报价、精炼/BOM 材料与 90 日历史。"""
    db = get_db()
    item = db.query_one("ref", "SELECT * FROM item WHERE type_id = ?", (type_id,))
    if not item:
        raise HTTPException(status_code=404, detail=f"未找到物品 type_id={type_id}")

    hub_by_rid = {int(v): k for k, v in item_valuation_service.TRADE_HUB_IDS.items()}
    raw_hub_rows = db.query_all(
        "mkt",
        "SELECT region_id, sell_price, buy_price, adjusted_price, buy_volume, sell_volume, fetch_time FROM market_prices WHERE type_id = ?",
        (type_id,),
    )
    hub_prices = []
    for raw in raw_hub_rows:
        r = dict(raw)
        rid = int(r.get("region_id") or 0)
        sp = float(r.get("sell_price") or 0.0)
        bp = float(r.get("buy_price") or 0.0)
        avg_p = (sp + bp) / 2.0 if (sp > 0 and bp > 0) else (sp or bp or float(r.get("adjusted_price") or 0.0))
        hub_prices.append(
            {
                "region_id": rid,
                "region_name": hub_by_rid.get(rid, str(rid)),
                "sell_price": sp,
                "buy_price": bp,
                "avg_price": avg_p,
                "buy_volume": r.get("buy_volume") or 0,
                "sell_volume": r.get("sell_volume") or 0,
                "fetch_time": r.get("fetch_time") or "",
            }
        )
    target_rid = int(item_valuation_service.TRADE_HUB_IDS.get(region, 10000002))
    if history_parquet_store.has_parquet_history():
        history = history_parquet_store.query_item_history(type_id, region_id=target_rid, days=90)
    else:
        history = [
            dict(r)
            for r in db.query_all(
                "mkt",
                "SELECT date, average, highest, lowest, volume, order_count FROM price_history WHERE type_id = ? AND region_id = ? ORDER BY date DESC LIMIT 90",
                (type_id, target_rid),
            )
        ]
        history.reverse()

    snap_map = item_valuation_service.get_price_snapshot([type_id], hub=region)
    snap = snap_map.get(type_id, {})
    try:
        mfg = item_valuation_service.evaluate_item_manufacturing(type_id, hub=region)
    except Exception:
        log.debug("物品制造评估失败 type_id=%s", type_id, exc_info=True)
        mfg = None

    # 尝试读取精炼产物（兼容不同 ref 表结构）
    refine_materials: list[dict[str, Any]] = []
    for tbl in ("reprocessing_materials", "type_materials", "inv_type_materials"):
        if _table_exists("ref", tbl):
            rows = [
                dict(r)
                for r in db.query_all(
                    "ref",
                    f"SELECT material_type_id, quantity FROM {tbl} WHERE type_id = ?",
                    (type_id,),
                )
            ]
            if rows:
                mtids = [int(r["material_type_id"]) for r in rows]
                mnames = {
                    int(m["type_id"]): (m["zh_name"] or m["en_name"] or str(m["type_id"]))
                    for m in db.query_by_ids(
                        "ref",
                        "SELECT type_id, zh_name, en_name FROM item WHERE type_id IN ({placeholders})",
                        mtids,
                    )
                }
                mprices = item_valuation_service.get_price_snapshot(mtids, hub=region)
                for r in rows:
                    mtid = int(r["material_type_id"])
                    qty = int(r["quantity"] or 0)
                    mp = mprices.get(mtid, {})
                    sell_p = float(mp.get("sell_price") or 0.0)
                    buy_p = float(mp.get("buy_price") or 0.0)
                    refine_materials.append(
                        {
                            "type_id": mtid,
                            "name": mnames.get(mtid, str(mtid)),
                            "quantity": qty,
                            "sell_price": sell_p,
                            "buy_price": buy_p,
                            "sell_total": sell_p * qty,
                            "buy_total": buy_p * qty,
                        }
                    )
            break

    # 尝试读取制造 BOM 材料
    bom_materials: list[dict[str, Any]] = []
    if _table_exists("bp", "blueprint_products") and _table_exists("bp", "blueprint_materials"):
        bp_row = db.query_one(
            "bp",
            "SELECT blueprint_type_id, quantity FROM blueprint_products WHERE product_type_id = ? AND activity = 'manufacturing' LIMIT 1",
            (type_id,),
        )
        if bp_row:
            bpid = int(bp_row["blueprint_type_id"])
            mrows = [
                dict(r)
                for r in db.query_all(
                    "bp",
                    "SELECT material_type_id, quantity FROM blueprint_materials WHERE blueprint_type_id = ? AND activity = 'manufacturing'",
                    (bpid,),
                )
            ]
            if mrows:
                mtids = [int(r["material_type_id"]) for r in mrows]
                mnames = {
                    int(m["type_id"]): (m["zh_name"] or m["en_name"] or str(m["type_id"]))
                    for m in db.query_by_ids(
                        "ref",
                        "SELECT type_id, zh_name, en_name FROM item WHERE type_id IN ({placeholders})",
                        mtids,
                    )
                }
                mprices = item_valuation_service.get_price_snapshot(mtids, hub=region)
                for r in mrows:
                    mtid = int(r["material_type_id"])
                    qty = int(r["quantity"] or 0)
                    mp = mprices.get(mtid, {})
                    sell_p = float(mp.get("sell_price") or 0.0)
                    buy_p = float(mp.get("buy_price") or 0.0)
                    bom_materials.append(
                        {
                            "type_id": mtid,
                            "name": mnames.get(mtid, str(mtid)),
                            "quantity": qty,
                            "sell_price": sell_p,
                            "buy_price": buy_p,
                            "sell_total": sell_p * qty,
                            "buy_total": buy_p * qty,
                        }
                    )

    return {
        "item": dict(item),
        "region": region,
        "price_snapshot": snap,
        "hub_prices": hub_prices,
        "history": history,
        "manufacturing": mfg,
        "refine_materials": refine_materials,
        "bom_materials": bom_materials,
    }


@router.get("/all-items")
def list_all_items(q: str = "", category: str = "", region: str = "Jita", limit: int = 120) -> dict[str, Any]:
    """查询全物品目录（内嵌 AllItemsPane 及可制造浏览器使用），返回可用类别列表与市场报价。"""
    db = get_db()
    params: list[Any] = []
    where = ["market_group_id IS NOT NULL"]
    if q.strip():
        like = f"%{q.strip()}%"
        where.append("(zh_name LIKE ? OR en_name LIKE ?)")
        params.extend([like, like])
    if category.strip():
        where.append("zh_group_name = ?")
        params.append(category.strip())
    sql = (
        f"SELECT type_id, zh_name, en_name, zh_group_name AS group_name, zh_group_name AS category, "
        f"zh_category_name AS category_name, volume "
        f"FROM item WHERE {' AND '.join(where)} ORDER BY zh_name LIMIT ?"
    )
    params.append(min(limit, 1500))
    rows = [dict(r) for r in db.query_all("ref", sql, tuple(params))]
    if rows:
        tids = [int(r["type_id"]) for r in rows]
        try:
            snap_map = item_valuation_service.get_price_snapshot(tids, hub=region)
        except Exception:
            snap_map = {}
        for r in rows:
            sp = snap_map.get(int(r["type_id"]), {})
            r["sell_price"] = float(sp.get("sell_price") or 0.0)
            r["buy_price"] = float(sp.get("buy_price") or 0.0)
    cat_rows = db.query_all(
        "ref",
        "SELECT DISTINCT zh_group_name FROM item WHERE market_group_id IS NOT NULL AND zh_group_name IS NOT NULL AND zh_group_name != '' ORDER BY zh_group_name LIMIT 200",
    )
    categories = [str(r["zh_group_name"]) for r in cat_rows if r["zh_group_name"]]
    return {"items": rows, "count": len(rows), "categories": categories}


def _table_exists(db_key: str, table: str) -> bool:
    row = get_db().query_one(
        db_key,  # type: ignore[arg-type]
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    )
    return row is not None
