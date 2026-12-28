"""贸易核心纯数学引擎 — 欧服真实税费、四位有效数字 tick、流动性均衡度与卫星星城白名单（零 DB/IO）。"""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

#: 1 跳卫星 Upwell 星城收单白名单（仅对存在成熟 1 跳收单枢纽的星域暴露开关）。
#: Hek (10000028/10000042) 与 Rens (10000030) 不在此表，前端自动隐藏开关。
SATELLITE_BUY_HUBS: dict[int, dict[str, Any]] = {
    10000002: {"name": "Perimeter", "system_id": 30000144, "default_owner_tax": 0.0},
    10000043: {"name": "Ashab", "system_id": 30003491, "default_owner_tax": 0.0},
    10000032: {"name": "Botane", "system_id": 30002661, "default_owner_tax": 0.0},
}

#: 标准 SDE meta_group_id 语义映射。
META_GROUP_LABELS: dict[int, tuple[str, str]] = {
    1: ("T1", "Tech I"),
    2: ("T2", "Tech II"),
    3: ("故事线", "Storyline"),
    4: ("势力", "Faction"),
    5: ("官员", "Officer"),
    6: ("死亡", "Deadspace"),
    14: ("T3", "Tech III"),
    15: ("深渊", "Abyssal"),
}


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _clamp_level(level: int) -> int:
    return int(_clamp(int(level), 0, 5))


def sales_tax_rate(accounting_level: int) -> float:
    """交易税率（卖单成交或砸买单均由卖方支付）。

    Lv0 = 7.50%, Lv5 = 3.375%。
    """
    lv = _clamp_level(accounting_level)
    return 0.075 * (1.0 - 0.11 * lv)


def npc_broker_rate(
    broker_relations_level: int,
    faction_standing: float = 0.0,
    corp_standing: float = 0.0,
) -> float:
    """NPC 空间站挂单中介费率（使用未受社交技能加成的原始声望 unmodified standing）。

    最低封底 1.0%（0.01）。
    """
    br = _clamp_level(broker_relations_level)
    fac = _clamp(float(faction_standing), -10.0, 10.0)
    corp = _clamp(float(corp_standing), -10.0, 10.0)
    return max(0.01, 0.03 - 0.003 * br - 0.0003 * fac - 0.0002 * corp)


def upwell_broker_rate(owner_tax_rate: float = 0.0) -> float:
    """玩家 Upwell 星城挂单中介费率（不受 Broker Relations 技能影响）。

    固定 0.5% SCC + 建筑主税率（如 0.0% -> 0.5%）。
    """
    return 0.005 + max(0.0, float(owner_tax_rate))


def relist_multiplier(abr_level: int) -> float:
    """单次改单费折算系数（相对中介费率的比例）。

    Lv0 = 0.50（基础 50% 折扣），Lv5 = 0.20（80% 折扣）。
    """
    lv = _clamp_level(abr_level)
    return round(1.0 - (0.50 + 0.06 * lv), 10)


def relist_fee_per_update(order_value: float, broker_rate: float, abr_level: int) -> float:
    """单次改单手续费（ISK），每次对剩余整单收费，最低 100 ISK；订单额或费率 ≤ 0 返回 0。"""
    if order_value <= 0 or broker_rate <= 0:
        return 0.0
    return max(100.0, float(broker_rate) * relist_multiplier(abr_level) * float(order_value))


def eve_tick_size(price: float) -> float:
    """EVE 市场四位有效数字（4 significant figures）最小报价步进。"""
    if price <= 0:
        return 0.01
    exp = math.floor(math.log10(price))
    return 10.0 ** (exp - 3) if exp - 3 >= -2 else 0.01


def round_eve_price(price: float) -> float:
    """将任意正价格规整为最接近的合法 EVE 四位有效数字报价（下限 0.01）。"""
    if price <= 0:
        return 0.01
    step = eve_tick_size(price)
    return max(0.01, round(round(price / step) * step, 2))


def next_buy_price(best_buy: float) -> float:
    """买一价 + 1 个合法 tick，自动处理 999.9 -> 1000.0 等进位边界。"""
    if best_buy <= 0:
        return 0.01
    step = eve_tick_size(best_buy)
    snapped = math.floor(best_buy / step + 1e-9) * step
    return max(0.01, round(snapped + step, 2))


def next_sell_price(best_sell: float) -> float:
    """卖一价 - 1 个合法 tick，自动处理 1000.0 -> 999.9 等退位边界（下限 0.01）。"""
    if best_sell <= 0.01:
        return 0.01
    exp = math.floor(math.log10(best_sell))
    if exp >= 2 and abs(best_sell - 10.0**exp) <= 1e-9 * 10.0**exp:
        step = max(0.01, 10.0 ** (exp - 4))
        return max(0.01, round(best_sell - step, 2))
    step = eve_tick_size(best_sell)
    snapped = math.ceil(best_sell / step - 1e-9) * step
    return max(0.01, round(snapped - step, 2))


def calc_unit_net_profit(
    buy_price: float,
    sell_price: float,
    *,
    sales_tax: float,
    buy_broker_rate: float = 0.0,
    sell_broker_rate: float = 0.0,
    buy_relists: int = 0,
    sell_relists: int = 0,
    abr_level: int = 5,
    extra_unit_cost: float = 0.0,
) -> float:
    """计算扣除交易税、挂单中介费、预计改单磨损及附加运费后的单件净利。"""
    mult = relist_multiplier(abr_level)
    buy_cost = buy_price * (1.0 + buy_broker_rate * (1.0 + max(0, buy_relists) * mult))
    sell_rev = sell_price * (1.0 - sales_tax - sell_broker_rate * (1.0 + max(0, sell_relists) * mult))
    return sell_rev - buy_cost - extra_unit_cost


def calc_breakeven_relists(
    buy_price: float,
    sell_price: float,
    *,
    sales_tax: float,
    buy_broker_rate: float,
    sell_broker_rate: float,
    abr_level: int = 5,
) -> int:
    """计算零改单净利能承受的平均保本最大改单次数。"""
    zero_profit = sell_price * (1.0 - sales_tax - sell_broker_rate) - buy_price * (1.0 + buy_broker_rate)
    if zero_profit <= 0:
        return 0
    mult = relist_multiplier(abr_level)
    buy_relist_cost = buy_price * buy_broker_rate * mult
    sell_relist_cost = sell_price * sell_broker_rate * mult
    active_sides = (1 if buy_broker_rate > 0 else 0) + (1 if sell_broker_rate > 0 else 0)
    if active_sides == 0:
        return 999
    avg_unit_relist_cost = (buy_relist_cost + sell_relist_cost) / active_sides
    if avg_unit_relist_cost <= 0:
        return 999
    return max(0, math.floor(zero_profit / avg_unit_relist_cost))


def calc_breakeven_sell_price(
    cost_basis: float,
    *,
    sales_tax: float,
    sell_broker_rate: float = 0.0,
    historical_relist_cost_per_unit: float = 0.0,
) -> float:
    """计算覆盖成本、交易税、卖方中介费及历史改单磨损的保本卖价（按 4 位有效数字向上规整）。"""
    denom = 1.0 - sales_tax - sell_broker_rate
    if cost_basis <= 0 or denom <= 0:
        return 0.01
    raw = (cost_basis + max(0.0, historical_relist_cost_per_unit)) / denom
    if raw <= 0.01:
        return 0.01
    step = Decimal(str(eve_tick_size(raw)))
    d_raw = Decimal(str(raw))
    snapped = math.ceil(float(d_raw / step) - 1e-12) * step
    return max(0.01, float(snapped.normalize()))


def calc_fill_bias(
    average: float,
    highest: float,
    lowest: float,
    *,
    avg_daily_isk: float,
    avg_daily_orders: float,
    min_daily_isk: float = 50_000_000.0,
) -> tuple[float, str]:
    """基于近 7 日成交汇总计算买卖双向流动性均衡度与标签。

    返回 `(fill_bias, tag)`，tag 取值：`balanced` / `sell_heavy` / `buy_heavy` / `illiquid`。
    """
    bias = (average - lowest) / (highest - lowest) if highest > lowest else 0.5
    bias = _clamp(bias, 0.0, 1.0)
    if avg_daily_isk < min_daily_isk or avg_daily_orders < 3:
        return round(bias, 4), "illiquid"
    if bias > 0.75:
        return round(bias, 4), "sell_heavy"
    if bias < 0.25:
        return round(bias, 4), "buy_heavy"
    if 0.30 <= bias <= 0.70 and avg_daily_orders >= 10:
        return round(bias, 4), "balanced"
    return round(bias, 4), "balanced" if 0.25 <= bias <= 0.75 else "illiquid"


def calc_fill_ease(
    fill_bias: float,
    avg_daily_orders: float,
    avg_daily_isk: float = 0.0,
    min_daily_isk: float = 10_000_000.0,
) -> tuple[str, str]:
    """根据成交价位置百分位与日均订单数，客观诊断买单收货难易与卖单出货难易。

    返回 `(buy_fill_ease, sell_fill_ease)`，取值均为 `fast` / `medium` / `slow`。
    - `fill_bias` 靠近 0 表示成交多发生于买一附近（砸买单多 → 好收、难卖）；
    - `fill_bias` 靠近 1 表示成交多发生于卖一附近（吃卖单多 → 好卖、难收）。
    """
    if avg_daily_isk < min_daily_isk or avg_daily_orders < 3:
        return "slow", "slow"

    if avg_daily_orders >= 10 and fill_bias <= 0.65:
        buy_ease = "fast"
    elif avg_daily_orders >= 4 and fill_bias <= 0.80:
        buy_ease = "medium"
    else:
        buy_ease = "slow"

    if avg_daily_orders >= 10 and fill_bias >= 0.35:
        sell_ease = "fast"
    elif avg_daily_orders >= 4 and fill_bias >= 0.20:
        sell_ease = "medium"
    else:
        sell_ease = "slow"

    return buy_ease, sell_ease


def calc_price_deviation_pct(current_price: float, avg_7d_price: float) -> float:
    """计算当前报价相对近 7 日历史成交均价的偏离百分比（正值代表偏高/可能虚高操纵）。"""
    if avg_7d_price <= 0 or current_price <= 0:
        return 0.0
    return round((current_price - avg_7d_price) / avg_7d_price * 100.0, 2)


_OFFICER_KEYWORDS = (
    "tobias'",
    "cormack's",
    "estamel's",
    "chelm's",
    "draclira's",
    "ahremen's",
    "tuvan's",
    "vepas'",
    "brynn's",
    "setele's",
    "kaikka's",
    "thon's",
    "hakim's",
    "mizuro's",
    "gotan's",
    "brokara's",
    "raysere's",
    "selynne's",
    "unit ",
    "官员",
)

_DEADSPACE_KEYWORDS = (
    "a-type",
    "b-type",
    "c-type",
    "x-type",
    "pithum ",
    "pith ",
    "gistum ",
    "gist ",
    "gistii ",
    "corelum ",
    "core ",
    "coreli ",
    "corpus ",
    "corpum ",
    "corpii ",
    "centus ",
    "centum ",
    "centii ",
)

_FACTION_KEYWORDS = (
    "caldari navy",
    "federation navy",
    "imperial navy",
    "republic fleet",
    "dread guristas",
    "dark blood",
    "domination",
    "shadow serpentis",
    "true sansha",
    "sisters ",
    "khanid ",
    "ammatar ",
    "mordu's",
    "syndicate ",
)

_STORYLINE_KEYWORDS = (
    "storyline",
    "'integrated'",
    "'augmented'",
    "'arbalest'",
    "'malkuth'",
    "'liminal'",
    "故事线",
)


def infer_meta_group_id(meta_group_id: int | None, en_name: str, zh_name: str = "") -> int:
    """在 `reference.db.item.meta_group_id` 为空时按欧服标准命名兜底识别分级 ID。"""
    if meta_group_id is not None and meta_group_id > 0:
        return int(meta_group_id)
    en_l = (en_name or "").strip().lower()
    zh_l = (zh_name or "").strip().lower()
    if any(k in en_l for k in _OFFICER_KEYWORDS) or ("官员" in zh_l):
        return 5
    if any(k in en_l for k in _DEADSPACE_KEYWORDS):
        return 6
    if any(k in en_l for k in _FACTION_KEYWORDS):
        return 4
    if any(k in en_l for k in _STORYLINE_KEYWORDS) or ("故事线" in zh_l):
        return 3
    if (
        en_l.endswith(" iii")
        or zh_l.endswith(" iii")
        or "strategic cruiser" in en_l
        or "tactical destroyer" in en_l
        or "subsystem" in en_l
        or "战略巡洋舰" in zh_l
        or "战术驱逐舰" in zh_l
        or "子系统" in zh_l
    ):
        return 14
    if en_l.endswith(" ii") or zh_l.endswith(" ii"):
        return 2
    return 1


def satellite_hub_for_region(region_id: int) -> dict[str, Any] | None:
    """若该星域存在 1 跳卫星星城收单白名单则返回配置，否则返回 None。"""
    return SATELLITE_BUY_HUBS.get(int(region_id))
