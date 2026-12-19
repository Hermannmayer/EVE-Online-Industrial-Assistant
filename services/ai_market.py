"""市场分析：把逐日行情压成「趋势 / 波动 / 流动性 / 竞争度」四组结论（纯函数）。

数据只有 `market.db.price_history`（官方逐日 average/volume/order_count）与
`market_prices`（当前最优买卖价与挂单量）。这里**只做算术**，不查库、不碰 Qt，
便于单测；取值与分档都由调用方传进来。

为什么单独成模块：这些口径（斜率用最小二乘、波动率用日收益标准差、流动性分档）
后面会被对话、面板、异动榜多处复用，散在 SQL 里迟早分叉。
"""

from __future__ import annotations

import math
from statistics import fmean, pstdev
from typing import Any

__all__ = ["ISK_LIQUIDITY_HIGH", "ISK_LIQUIDITY_LOW", "analyze", "liquidity_label", "trend_label"]

#: 日均成交量分档（件/天）：低于前者算「很差」，高于后者算「很好」
LIQUIDITY_LOW = 20.0
LIQUIDITY_HIGH = 500.0
#: 日均成交额分档（ISK/天）：低于 50M 算「差」，达到 500M 算「好」
ISK_LIQUIDITY_LOW = 50_000_000.0
ISK_LIQUIDITY_HIGH = 500_000_000.0
#: 日波动率分档（百分比）：超过高的算「剧烈」
VOLATILITY_CALM = 2.0
VOLATILITY_WILD = 8.0


def trend_label(slope_pct_per_day: float) -> str:
    """按每天涨跌幅给趋势定档（±0.3%/天 以内算横盘）。"""
    if slope_pct_per_day > 0.3:
        return "上行"
    if slope_pct_per_day < -0.3:
        return "下行"
    return "横盘"


def liquidity_label(avg_volume: float, *, avg_daily_isk: float | None = None) -> str:
    """按日均成交额（优先，传入时）或日均成交量给流动性定档。"""
    if avg_daily_isk is not None:
        if avg_daily_isk < ISK_LIQUIDITY_LOW:
            return "差"
        if avg_daily_isk >= ISK_LIQUIDITY_HIGH:
            return "好"
        return "一般"
    if avg_volume < LIQUIDITY_LOW:
        return "差"
    if avg_volume >= LIQUIDITY_HIGH:
        return "好"
    return "一般"


def _slope(points: list[float]) -> float:
    """最小二乘斜率（每日价格变化量）；点数不足 2 返回 0。"""
    n = len(points)
    if n < 2:
        return 0.0
    xs = list(range(n))
    mean_x = fmean(xs)
    mean_y = fmean(points)
    denom = sum((x - mean_x) ** 2 for x in xs)
    if denom <= 0:
        return 0.0
    return sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, points, strict=True)) / denom


def analyze(
    rows: list[dict[str, Any]],
    *,
    order_volume: float | None = None,
    days: int = 30,
) -> dict[str, Any]:
    """`rows` 为按日期升序的历史行（`date/average/volume/order_count`）。

    返回：
      - price：最新价、区间均价、区间涨跌幅
      - trend：斜率（每天百分比）、档位（上行/横盘/下行）
      - volatility_pct：日收益标准差（百分比），以及档位
      - liquidity：日均成交量与档位
      - competition：挂单量 ÷ 日均成交（倍）；`order_volume` 缺失时为 None
      - verdict：一句话结论（给模型和服务面板共用）
    """
    usable = [row for row in rows if row.get("average") and row["average"] > 0][-max(2, int(days)) :]
    if len(usable) < 3:
        return {
            "ok": False,
            "reason": "历史不足 3 天，无法判断趋势",
            "points": len(usable),
        }

    prices = [float(row["average"]) for row in usable]
    volumes = [float(row.get("volume") or 0) for row in usable]
    avg_price = fmean(prices)
    last_price = prices[-1]
    first_price = prices[0]
    chg_pct = (last_price / first_price - 1.0) * 100.0 if first_price else 0.0

    slope = _slope(prices)
    slope_pct = (slope / avg_price * 100.0) if avg_price else 0.0

    returns = [
        (prices[i] / prices[i - 1] - 1.0) * 100.0
        for i in range(1, len(prices))
        if prices[i - 1]
    ]
    vol = pstdev(returns) if len(returns) >= 2 else 0.0

    avg_volume = fmean(volumes)
    avg_daily_isk = fmean(p * v for p, v in zip(prices, volumes, strict=True))
    competition = (float(order_volume) / avg_volume) if (order_volume and avg_volume > 0) else None

    trend = trend_label(slope_pct)
    liquidity = liquidity_label(avg_volume, avg_daily_isk=avg_daily_isk if avg_daily_isk > 0 else None)
    if vol >= VOLATILITY_WILD:
        volatility = "剧烈"
    elif vol >= VOLATILITY_CALM:
        volatility = "正常"
    else:
        volatility = "平稳"

    notes = [f"近 {len(usable)} 天{trend}", f"波动{volatility}", f"流动性{liquidity}"]
    if competition is not None:
        notes.append(f"挂单是日成交的 {competition:.1f} 倍")
    verdict = "；".join(notes)

    return {
        "ok": True,
        "points": len(usable),
        "price": {
            "last": round(last_price, 2),
            "avg": round(avg_price, 2),
            "change_pct": round(chg_pct, 2),
        },
        "trend": {"label": trend, "slope_pct_per_day": round(slope_pct, 3)},
        "volatility_pct": round(vol if not math.isnan(vol) else 0.0, 2),
        "volatility_label": volatility,
        "liquidity": {
            "avg_volume": round(avg_volume, 1),
            "avg_daily_isk": round(avg_daily_isk, 2),
            "label": liquidity,
        },
        "competition": None if competition is None else round(competition, 2),
        "verdict": verdict,
    }
