"""滞销清仓与盈亏比分析 API。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from services.market.liquidation_service import analyze_liquidation

router = APIRouter()


@router.get("/trade/liquidation")
async def get_trade_liquidation(
    character_id: int | None = None,
    stale_days: int = Query(default=7, ge=1, le=90),
    period_days: int = Query(default=30, ge=7, le=90),
) -> dict[str, Any]:
    """分析指定角色滞销/被压价/破发卖单，并返回三档透明清仓报价与盈亏比 KPI。"""
    return await analyze_liquidation(character_id=character_id, stale_days=stale_days, period_days=period_days)
