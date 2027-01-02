"""物品查询域路由聚合器，统一挂载仪表盘、物品与价格子路由并保持 URL 契约不变。"""

from fastapi import APIRouter

from . import bpo_npc, dashboard, items, prices
from .prices import _fetch_live_orders_async

router = APIRouter()
router.include_router(dashboard.router)
router.include_router(items.router)
router.include_router(prices.router)
router.include_router(bpo_npc.router)

__all__ = ["_fetch_live_orders_async", "router"]
