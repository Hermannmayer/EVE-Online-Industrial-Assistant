"""订单簿深度取价 — 纯函数，无 DB/Qt/缓存。

完整说明见 docs/dev/module-notes.md 的 domain/market_depth.py 一节。
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from statistics import median

from core.constants import (
    PRICE_CREDIBLE_MIN_SELL_VOLUME,
    PRICE_CREDIBLE_SELL_BUY_VOLUME_RATIO,
    PRICE_DEPTH_MIN_BOOK,
    PRICE_DEPTH_MIN_UNITS,
    PRICE_DEPTH_VOLUME_PCT,
)

SELL = "sell"
BUY = "buy"


def depth_price(levels: list[tuple[float, int]], side: str) -> float | None:
    """按挂单量累计取价。

    Args:
        levels: `[(price, volume_remain), ...]`，顺序无关。
        side: `SELL`（从低价往上累计）或 `BUY`（从高价往下累计）。

    Returns:
        取到的价格；`levels` 为空时返回 None。

    盘口总量低于 `PRICE_DEPTH_MIN_BOOK` 时直接取极值——整个市场都很薄时，
    薄单就是真实价，没有「凑数单」可剔除。
    """
    if side not in (SELL, BUY):
        raise ValueError(f"invalid side: {side!r} (expected {SELL!r} or {BUY!r})")
    if not levels:
        return None

    valid_levels: list[tuple[float, int]] = []
    for raw_price, raw_vol in levels:
        if isinstance(raw_price, bool) or isinstance(raw_vol, bool):
            continue
        try:
            price = float(raw_price)
            vol = int(raw_vol)
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(price) and price > 0 and vol > 0:
            valid_levels.append((price, vol))
    if not valid_levels:
        return None

    ordered = sorted(valid_levels, key=lambda lv: lv[0], reverse=side == BUY)
    volumes = [vol for _, vol in ordered]
    total = sum(volumes)

    if total < PRICE_DEPTH_MIN_BOOK:
        return ordered[0][0]

    threshold = max(
        PRICE_DEPTH_MIN_UNITS,
        min(total * PRICE_DEPTH_VOLUME_PCT, median(volumes)),
    )
    cumulative = 0
    for price, vol in ordered:
        cumulative += vol
        if cumulative >= threshold:
            return price
    return ordered[-1][0]  # 兜底：threshold ≤ total，正常不会走到这里


def _book_volume(row: Mapping[str, object], key: str) -> float:
    """盘口量取值：缺失/None/bool/非有限数值/负数一律按 0。"""
    raw = row.get(key)
    if raw is None or isinstance(raw, bool) or not isinstance(raw, (int, float, str)):
        return 0.0  # 认不出的类型（dict/list/bool 等）—— 当没量，调用方按 0 处理
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(val):
        return 0.0
    return max(0.0, val)


def sell_price_reliable(row: Mapping[str, object]) -> bool | None:
    """卖单价能不能拿去估值 —— 三态判定，纯函数，只读这 4 个键。

    入参 dict 键：``sell_price`` / ``buy_price`` / ``buy_volume`` / ``sell_volume``
    （就是 ``market_prices`` 的同名列；volume 是该侧总挂单量）。

    Returns:
        - `None`：**没有卖单价**（缺/None/0）—— 本来就没价可估，谈不上可不可信。
          调用方据此把这类行不进「不可信」统计，否则没市价的物品（基础矿物等）
          会把「N 项未计入」刷成大数字，失去意义。
        - `False`：有卖单价但**立不住**，其中两种情形：
          1. 卖侧盘口量低于 `PRICE_CREDIBLE_MIN_SELL_VOLUME`，且相对买侧不足
             `PRICE_CREDIBLE_SELL_BUY_VOLUME_RATIO` —— 极薄单边，一笔离谱卖单就是「最低卖价」；
          2. 没有买单价（缺/0）—— 「卖得掉」这件事根本没有对手盘作证。
        - `True`：可信，可以拿去估值。两侧都很薄的品种只要卖侧 ≥ 阈值就放行 ——
          薄但真实的市场不该被误杀（实例：内部隔层卖侧 486 件 / 买侧 85.9 万件）。
    """
    if _book_volume(row, "sell_price") <= 0:
        return None
    if _book_volume(row, "buy_price") <= 0:
        return False
    sell_vol = _book_volume(row, "sell_volume")
    if sell_vol >= PRICE_CREDIBLE_MIN_SELL_VOLUME:
        return True
    return sell_vol >= _book_volume(row, "buy_volume") * PRICE_CREDIBLE_SELL_BUY_VOLUME_RATIO
