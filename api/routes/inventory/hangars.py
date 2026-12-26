"""机库配置与库存查询路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from services.storage import inventory_manager

from .schemas import (
    _ensure_tables,
    _load_hangars_enriched,
)

router = APIRouter()


@router.get("/hangars")
def list_hangars() -> dict[str, Any]:
    """列出所有已配置机库（附带星系名与展示标签；空库时自动创建默认机库）。"""
    hangars, _names, _labels = _load_hangars_enriched()
    return {"items": hangars, "count": len(hangars)}


@router.get("/hangars/{hangar_id}/stock")
def get_hangar_stock(hangar_id: int, limit: int = Query(default=200, ge=1, le=2000)) -> dict[str, Any]:
    """查询指定机库库存（按数量降序截断）。"""
    _ensure_tables()
    stock = inventory_manager.get_hangar_stock(hangar_id)
    pairs = sorted(stock.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    return {
        "hangar_id": hangar_id,
        "total_types": len(stock),
        "items": [{"type_id": int(tid), "quantity": int(qty)} for tid, qty in pairs],
    }
