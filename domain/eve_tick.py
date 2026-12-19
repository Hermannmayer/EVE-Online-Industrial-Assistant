"""EVE 市场 4 位有效数字价格舍入、压价步进与净毛利率纯函数。"""

from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal

_SIG_FIGS = 4
_VALID_SIDES = ("sell", "buy")


def _to_eve_decimal(price: float) -> Decimal:
    """将有限正浮点数按 EVE 4 位有效数字舍入为 Decimal；非正或非有限返回 0。"""
    if not math.isfinite(price) or price <= 0:
        return Decimal("0")
    d = Decimal(str(price))
    tick_exp = max(-2, d.adjusted() - (_SIG_FIGS - 1))
    quant = Decimal((0, (1,), tick_exp))
    return d.quantize(quant, rounding=ROUND_HALF_UP)


def round_eve_price(price: float) -> float:
    """按 EVE 市场 4 位有效数字规则舍入价格。

    参数:
        price: 原始价格。
    返回:
        舍入后的价格；当 ``price <= 0`` 或非有限数值时返回 ``0.0``。
    """
    rounded = _to_eve_decimal(price)
    if rounded <= 0:
        return 0.0
    return float(rounded)


def next_undercut_price(price: float, side: str = "sell") -> float:
    """计算卖单压价一档或买单加价一档的 EVE 有效价格。

    参数:
        price: 当前挂单价格。
        side: 订单方向，``"sell"`` 表示卖单压价一档，``"buy"`` 表示买单加价一档。
    返回:
        步进一档后的 4 位有效数字价格；``price <= 0`` 或非有限数值时返回 ``0.0``。
    异常:
        ValueError: ``side`` 不是 ``"sell"`` 或 ``"buy"`` 时抛出。
    """
    if side not in _VALID_SIDES:
        raise ValueError(f"Unsupported side: {side!r}; expected 'sell' or 'buy'")
    d = _to_eve_decimal(price)
    if d <= 0:
        return 0.0

    exp = d.adjusted()
    if side == "sell":
        power_boundary = Decimal(10) ** exp
        tick_exp = max(-2, (exp - _SIG_FIGS) if d == power_boundary else (exp - (_SIG_FIGS - 1)))
        step = Decimal(10) ** tick_exp
        result = d - step
        return float(result) if result > 0 else 0.0

    step = Decimal(10) ** max(-2, exp - (_SIG_FIGS - 1))
    return float(d + step)


def undercut_net_margin(
    new_price: float,
    unit_cost: float,
    *,
    broker_rate: float = 0.0,
    sales_tax_rate: float = 0.0,
) -> float:
    """计算压价后的净毛利率（小数比例）。

    契约语义:
        净毛利率 = ``(new_price * (1 - broker_rate - sales_tax_rate) - unit_cost) / new_price``，
        返回小数比例（例如 ``0.15`` 表示 ``15%``）；当 ``new_price <= 0`` 或入参非有限数时返回 ``0.0``。

    参数:
        new_price: 压价后的挂单单价。
        unit_cost: 单位成本。
        broker_rate: 中介费率（小数，如 ``0.03`` 表示 ``3%``）。
        sales_tax_rate: 交易税率（小数，如 ``0.036`` 表示 ``3.6%``）。
    返回:
        净毛利率小数比例。
    """
    if not (
        math.isfinite(new_price)
        and math.isfinite(unit_cost)
        and math.isfinite(broker_rate)
        and math.isfinite(sales_tax_rate)
    ):
        return 0.0
    if new_price <= 0:
        return 0.0
    net_revenue = new_price * (1.0 - broker_rate - sales_tax_rate)
    return (net_revenue - unit_cost) / new_price
