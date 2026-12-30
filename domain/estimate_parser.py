"""估价结果解析、折扣规整与汇总统计纯领域函数（零 IO / 零服务层依赖）。"""

from __future__ import annotations

from typing import Any


def resolve_discount(raw_discount: Any) -> float:
    """将用户输入折扣百分比规整到 ``[0.0, 200.0]``，非法值回退 ``100.0``。"""
    try:
        val = float(raw_discount)
    except (TypeError, ValueError):
        return 100.0
    if val < 0.0:
        return 0.0
    if val > 200.0:
        return 200.0
    return val


def build_estimate_totals(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """根据已计算的估价行列表汇总买卖总价、体积、精炼估值与缺失价格计数。"""
    total_sell = 0.0
    total_buy = 0.0
    total_volume = 0.0
    total_mfg = 0.0
    total_refine_sell = 0.0
    total_refine_buy = 0.0
    missing_price_count = 0

    for row in rows:
        total_sell += float(row.get("sell_total") or 0.0)
        total_buy += float(row.get("buy_total") or 0.0)
        total_volume += float(row.get("volume_total") or 0.0)
        total_mfg += float(row.get("mfg_profit") or 0.0)
        total_refine_sell += float(row.get("refine_sell_total") or 0.0)
        total_refine_buy += float(row.get("refine_buy_total") or 0.0)
        if not row.get("has_price", True):
            missing_price_count += 1

    return {
        "sell_total": round(total_sell, 2),
        "buy_total": round(total_buy, 2),
        "volume_total": round(total_volume, 4),
        "mfg_profit_total": round(total_mfg, 2),
        "refine_sell_total": round(total_refine_sell, 2),
        "refine_buy_total": round(total_refine_buy, 2),
        "item_count": len(rows),
        "missing_price_count": missing_price_count,
    }


def empty_estimate_response(hub: str, discount_pct: float = 100.0) -> dict[str, Any]:
    """构造空输入的标准化估价响应对象。"""
    return {
        "hub": hub,
        "discount_pct": resolve_discount(discount_pct),
        "rows": [],
        "unknown": [],
        "totals": build_estimate_totals([]),
    }


__all__ = ["build_estimate_totals", "empty_estimate_response", "resolve_discount"]
