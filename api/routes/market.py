"""市场查价、历史 K 线（DuckDB + Parquet）、指数与贸易购物车路由。"""

from __future__ import annotations

import math
from typing import Any

from fastapi import APIRouter, HTTPException, Path, Query

from services.market import item_valuation_service
from services.market.trade_cart_service import TradeCartService
from services.storage import history_parquet_store

from ._i18n_text import text

router = APIRouter()


@router.get("/prices")
def get_prices(
    type_ids: str = Query(..., description="逗号分隔的 type_id 列表"),
    hub: str = Query(default="Jita"),
) -> dict[str, Any]:
    """批量查询最新市场价格快照。"""
    ids = [int(x.strip()) for x in type_ids.split(",") if x.strip().isdigit()]
    data = item_valuation_service.get_price_snapshot(ids, hub=hub)
    return {"hub": hub, "items": list(data.values())}


@router.get("/history/{type_id}")
def get_item_history(
    type_id: int = Path(..., ge=1),
    region_id: int = Query(default=10000002, ge=1),
    days: int | None = Query(default=180, ge=1, le=730),
) -> dict[str, Any]:
    """从 DuckDB + Parquet 查询单物品历史 K 线（未就绪时自动回退 SQLite）。"""
    if history_parquet_store.has_parquet_history():
        rows = history_parquet_store.query_item_history(type_id, region_id, days=days)
        source = "duckdb_parquet"
    else:
        from services.market.price_history import read_history

        raw = read_history(type_id, region_id)
        if days is not None:
            raw = raw[-days:]
        rows = [
            {"date": dt, "average": avg, "highest": avg, "lowest": avg, "volume": vol, "order_count": 0}
            for dt, avg, vol in raw
        ]
        source = "sqlite_fallback"
    return {"type_id": type_id, "region_id": region_id, "source": source, "items": rows}


@router.get("/index")
def get_weighted_index(
    type_ids: str = Query(default="34,35,36,37,38,39,40,11399"),
    region_id: int = Query(default=10000002, ge=1),
    ma_window: int = Query(default=7, ge=1, le=60),
) -> dict[str, Any]:
    """基于 DuckDB 窗口函数计算加权价格指数与移动均线。"""
    ids = [int(x.strip()) for x in type_ids.split(",") if x.strip().isdigit()]
    items = history_parquet_store.query_daily_weighted_index(ids, region_id, ma_window=ma_window)
    return {"region_id": region_id, "type_ids": ids, "ma_window": ma_window, "items": items}


@router.post("/estimate")
def estimate_batch(payload: dict[str, Any]) -> dict[str, Any]:
    """批量物品估价接口（直接复用 `item_valuation_service.evaluate_estimate_batch`）。"""
    raw_items = payload.get("items")
    if raw_items is None:
        raw_items = []
    if not isinstance(raw_items, list):
        raise HTTPException(status_code=400, detail=text("items 必须为对象数组", "items must be an array of objects"))
    for entry in raw_items:
        if not isinstance(entry, dict):
            raise HTTPException(
                status_code=400, detail=text("items 必须为对象数组", "items must be an array of objects")
            )
        try:
            int(entry.get("type_id") or 0)
            qty_val = float(entry.get("quantity") or 0)
        except (TypeError, ValueError, OverflowError) as exc:
            raise HTTPException(
                status_code=400,
                detail=text("items 的 type_id/quantity 必须为数字", "type_id/quantity must be numeric"),
            ) from exc
        if not math.isfinite(qty_val):
            raise HTTPException(
                status_code=400,
                detail=text("items 的 quantity 必须为有限数字", "quantity must be a finite number"),
            )
    raw_discount = payload.get("discount")
    if raw_discount is None:
        discount = 1.0
    else:
        if isinstance(raw_discount, bool):
            raise HTTPException(status_code=400, detail=text("discount 必须为数字", "discount must be a number"))
        try:
            discount = float(raw_discount)
        except (TypeError, ValueError) as exc:
            raise HTTPException(
                status_code=400, detail=text("discount 必须为数字", "discount must be a number")
            ) from exc
        if not math.isfinite(discount) or not 0.01 <= discount <= 10.0:
            raise HTTPException(
                status_code=400,
                detail=text(
                    "discount 必须为 0.01 到 10 之间的有限数字",
                    "discount must be a finite number between 0.01 and 10",
                ),
            )
    return item_valuation_service.evaluate_estimate_batch(
        raw_items,
        hub=str(payload.get("hub") or "Jita"),
        discount=discount,
        price_type=str(payload.get("price_type") or "sell"),
    )


@router.get("/cart")
def get_trade_cart() -> dict[str, Any]:
    """读取当前贸易购物车分组与汇总。"""
    svc = TradeCartService()
    svc.load()
    return {"groups": svc.groups(), "totals": svc.totals(), "count": svc.count()}
