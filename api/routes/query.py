"""物品查询域 API：搜索建议、仪表盘（资产走势/挂单/产线占用）、四宫格详情与全物品浏览。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from services import history_parquet_store, item_valuation_service, launcher_service
from services.database_manager import get_db

router = APIRouter()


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
    plans = db.query_all("user", "SELECT * FROM production_plans ORDER BY id DESC LIMIT 300")
    try:
        occupancy = launcher_service.compute_occupancy_snapshot(plans)
    except Exception:
        occupancy = []

    orders = (
        [
            dict(r)
            for r in db.query_all(
                "user", "SELECT * FROM player_orders ORDER BY is_buy_order DESC, price DESC LIMIT 200"
            )
        ]
        if _table_exists("user", "player_orders")
        else []
    )

    asset_rows = (
        [dict(r) for r in db.query_all("user", "SELECT * FROM asset_snapshots ORDER BY snap_date ASC LIMIT 365")]
        if _table_exists("user", "asset_snapshots")
        else []
    )

    return {
        "range_key": range_key,
        "occupancy": occupancy,
        "buy_orders": [o for o in orders if o.get("is_buy_order")],
        "sell_orders": [o for o in orders if not o.get("is_buy_order")],
        "asset_history": asset_rows,
        "parquet_ready": history_parquet_store.has_parquet_history(),
    }


@router.get("/item/{type_id}")
def get_item_detail(type_id: int, region: str = "Jita") -> dict[str, Any]:
    """返回单个物品的四宫格详情：基础属性、5 大中心报价、精炼/BOM 材料与 30 日历史。"""
    db = get_db()
    item = db.query_one("ref", "SELECT * FROM item WHERE type_id = ?", (type_id,))
    if not item:
        raise HTTPException(status_code=404, detail=f"未找到物品 type_id={type_id}")

    hub_prices = [
        dict(r)
        for r in db.query_all(
            "mkt",
            "SELECT region_name, sell_price, buy_price, avg_price, fetch_time FROM market_prices WHERE type_id = ?",
            (type_id,),
        )
    ]
    history = []
    if history_parquet_store.has_parquet_history():
        history = history_parquet_store.query_item_history(type_id, days=90)
    else:
        history = [
            dict(r)
            for r in db.query_all(
                "mkt",
                "SELECT date, average, highest, lowest, volume, order_count FROM price_history WHERE type_id = ? ORDER BY date DESC LIMIT 90",
                (type_id,),
            )
        ]
        history.reverse()

    snap = item_valuation_service.get_price_snapshot(type_id, region)
    mfg = item_valuation_service.evaluate_item_manufacturing(type_id, region)

    return {
        "item": dict(item),
        "region": region,
        "price_snapshot": snap,
        "hub_prices": hub_prices,
        "history": history,
        "manufacturing": mfg,
    }


@router.get("/all-items")
def list_all_items(q: str = "", category: str = "", limit: int = 120) -> dict[str, Any]:
    """查询全物品目录（内嵌 AllItemsPane 使用）。"""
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
        f"SELECT type_id, zh_name, en_name, zh_group_name AS group_name, zh_market_group_name AS category_name, volume "
        f"FROM item WHERE {' AND '.join(where)} ORDER BY zh_name LIMIT ?"
    )
    params.append(min(limit, 500))
    rows = [dict(r) for r in db.query_all("ref", sql, tuple(params))]
    return {"items": rows, "count": len(rows)}


def _table_exists(db_key: str, table: str) -> bool:
    row = get_db().query_one(
        db_key,
        "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    )
    return row is not None
