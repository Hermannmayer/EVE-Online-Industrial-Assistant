"""交易建议 —— 单个物品「挂单还是吃单」的只读判定（纯计算 + 只读查询）。

完整说明见 docs/dev/module-notes.md 的 services/market_advice_service.py 一节。
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from core.eve_formulas import BROKER_FEE_BASE, SALES_TAX_BASE
from core.logger import log
from domain.eve_tick import next_undercut_price
from services.infra.database_manager import get_db
from services.infra.name_resolver import resolve_item_name
from services.infra.ui_text import text as t

#: 吉他（The Forge）与全服 PLEX 市场
JITA_RID = 10000002
PLEX_TYPE_ID = 44992
PLEX_REGION_ID = 19000001

#: 成交量窗口（**日历**天）：近 7 天 = [今天 - 6, 今天]
HISTORY_DAYS = 7

#: 双向挂单门槛倍数：价差 > 来回费用 × 该倍数才值得两侧都挂（v1 口径）
SPREAD_FEE_MULT = 2.0

#: 薄市场成交额门槛（ISK/天）：高价大船日成交 5 艘（15B/天）不算薄市场
MIN_DAILY_ISK = 5_000_000.0
MIN_TRADING_DAYS_30 = 3

#: 大盘方向阈值（CPI 近 30 天涨跌 %）：≤ -3 尽快出手，≥ +3 可以慢慢卖
TREND_DOWN_PCT = -3.0
TREND_UP_PCT = 3.0

#: 卖单队列超过这么多天量就提示排队
TURN_DAYS_WARN = 14.0

#: 口径说明（`caliber` 字段逐字，UI 直接显示）
CALIBER = "买卖价=挂单价；成交量=成交历史（近 7 个日历天）"
CALIBER_EN = "Buy/sell price = order price; volume = trade history (last 7 calendar days)"

#: 拿不到报价时的固定建议（规则 1）
NO_DATA_ADVICE = "先跑一次「更新价格」（本页数据来自本地缓存）"
NO_DATA_ADVICE_EN = 'Run "Update Prices" once first (this page uses the local cache)'


# ════════════════════════════════════════════════════════════════
#  纯计算
# ════════════════════════════════════════════════════════════════


def _price(value: float | None) -> float | None:
    """价格列取值：NULL 或 ≤ 0 都当「没有这个报价」→ `None`（0 不是可成交的价）。"""
    if value is None:
        return None
    price = float(value)
    return price if price > 0 else None


def _spread_pct(buy: float, sell: float) -> float | None:
    """价差 % = (卖价 − 买价) ÷ 卖价 × 100；卖价 ≤ 0 算不出 → `None`（不除零）。"""
    if sell <= 0:
        return None
    return (sell - buy) / sell * 100.0


def _round_trip_fee_pct(broker_pct: float, sales_tax_pct: float) -> float:
    """来回一次挂单的费用率 % = 买侧经纪人费 + 卖侧经纪人费 + 卖出的销售税。"""
    return 2.0 * broker_pct + sales_tax_pct


def _turn_days(order_volume: float | None, day_volume: float | None) -> float | None:
    """卖完当前卖单队列要几天 = 挂单量 ÷ 日均成交量。

    任一侧未知、或日均成交为 0 → `None`（不除零，也不拿 0 冒充「立刻卖完」）。
    """
    if order_volume is None or day_volume is None or day_volume <= 0:
        return None
    return order_volume / day_volume


def _isk(value: float | None) -> str:
    """ISK 金额文案；`None` 如实写「无报价」。

    ≥ 1 ISK 按 2 位小数；< 1 ISK 的小额报价（0.01 级）按 6 位小数并去掉尾随 0 ——
    否则「买价 0.02 × 1.01」会被四舍五入成 0.02，给不出能用的挂单价。
    """
    if value is None:
        return t("无报价", "No quote")
    if abs(value) >= 1:
        return f"{value:,.2f}"
    return f"{value:.6f}".rstrip("0").rstrip(".") or "0"


def _pct(value: float | None) -> str:
    """百分比文案；`None`（未知）如实写「未知」，不拿 0 冒充。"""
    return t("未知", "Unknown") if value is None else f"{value:,.2f}%"


# ════════════════════════════════════════════════════════════════
#  只读查询
# ════════════════════════════════════════════════════════════════


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    """`market.db` 里有没有这张表（从没「更新价格」过的库缺表，不是错误）。

    裸 `sqlite_master` 指的是**主库**，而本模块的连接主库就是 `mkt`；哪天主库换成
    `ref`，这里必须改写成 `mkt.sqlite_master`（踩过的坑见
    `services/market_chain_service._table_exists` 的说明）。
    """
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _load_quotes(conn: sqlite3.Connection, type_id: int, region_id: int) -> tuple[float | None, float | None]:
    """`(最高买价, 最低卖价)`；缺行 / 缺表 / 价格列为 0 → 对应侧给 `None`。"""
    if not _table_exists(conn, "market_prices"):
        return None, None
    row = conn.execute(
        "SELECT buy_price, sell_price FROM market_prices WHERE type_id = ? AND region_id = ? "
        "ORDER BY fetch_time DESC LIMIT 1",
        (type_id, region_id),
    ).fetchone()
    if row is None:
        return None, None
    return _price(row["buy_price"]), _price(row["sell_price"])


def _latest_history_anchor(conn: sqlite3.Connection, type_id: int, region_id: int) -> date:
    """读取该物品（或该区域）最新历史成交日，避免行情滞后时误低估日均量。"""
    if not _table_exists(conn, "price_history"):
        return date.today()
    row = conn.execute(
        "SELECT MAX(date) FROM price_history WHERE type_id = ? AND region_id = ?",
        (type_id, region_id),
    ).fetchone()
    if row and row[0]:
        try:
            return date.fromisoformat(str(row[0])[:10])
        except ValueError:
            pass
    row_r = conn.execute(
        "SELECT MAX(date) FROM price_history WHERE region_id = ?",
        (region_id,),
    ).fetchone()
    if row_r and row_r[0]:
        try:
            return date.fromisoformat(str(row_r[0])[:10])
        except ValueError:
            pass
    return date.today()


def _load_day_volume(
    conn: sqlite3.Connection,
    type_id: int,
    region_id: int,
    days: int,
    anchor: date | None = None,
) -> float | None:
    """近 `days` 个日历天的日均成交量（成交量之和 ÷ days）；窗口内一条记录都没有 → `None`。"""
    if not _table_exists(conn, "price_history"):
        return None
    end_d = anchor or _latest_history_anchor(conn, type_id, region_id)
    start = (end_d - timedelta(days=days - 1)).isoformat()
    row = conn.execute(
        "SELECT COUNT(*) AS n, SUM(volume) AS vol FROM price_history "
        "WHERE type_id = ? AND region_id = ? AND date BETWEEN ? AND ?",
        (type_id, region_id, start, end_d.isoformat()),
    ).fetchone()
    if row is None or int(row["n"] or 0) == 0:
        return None
    return float(row["vol"] or 0) / days


def _load_trading_days_30(
    conn: sqlite3.Connection,
    type_id: int,
    region_id: int,
    anchor: date | None = None,
) -> int:
    """近 30 个日历天有正成交量的天数。"""
    if not _table_exists(conn, "price_history"):
        return 0
    end_d = anchor or _latest_history_anchor(conn, type_id, region_id)
    start = (end_d - timedelta(days=29)).isoformat()
    row = conn.execute(
        "SELECT COUNT(DISTINCT date) FROM price_history "
        "WHERE type_id = ? AND region_id = ? AND date BETWEEN ? AND ? AND volume > 0",
        (type_id, region_id, start, end_d.isoformat()),
    ).fetchone()
    return int(row[0] or 0) if row else 0


def _load_order_volume(conn: sqlite3.Connection, type_id: int, region_id: int) -> float | None:
    """最新一天的卖单挂单量；没有快照行（或列为 NULL）→ `None`。"""
    if not _table_exists(conn, "market_volume_snapshots"):
        return None
    row = conn.execute(
        "SELECT sell_volume FROM market_volume_snapshots WHERE type_id = ? AND region_id = ? "
        "ORDER BY date DESC LIMIT 1",
        (type_id, region_id),
    ).fetchone()
    if row is None or row["sell_volume"] is None:
        return None
    return float(row["sell_volume"])


def _load_percentile_90d(
    conn: sqlite3.Connection,
    type_id: int,
    region_id: int,
    reference_price: float | None,
    anchor: date | None = None,
) -> float | None:
    """计算 `reference_price` 在近 90 天日成交均价里的分位（0~100）；无历史或无参考价 → `None`。"""
    if reference_price is None or reference_price <= 0 or not _table_exists(conn, "price_history"):
        return None
    end_d = anchor or _latest_history_anchor(conn, type_id, region_id)
    start = (end_d - timedelta(days=89)).isoformat()
    rows = conn.execute(
        "SELECT average FROM price_history "
        "WHERE type_id = ? AND region_id = ? AND date BETWEEN ? AND ? AND average > 0",
        (type_id, region_id, start, end_d.isoformat()),
    ).fetchall()
    if not rows:
        return None
    prices = [float(r[0]) for r in rows]
    below_or_eq = sum(1 for p in prices if p <= reference_price)
    return round(below_or_eq / len(prices) * 100.0, 2)


def _resolve_name(conn: sqlite3.Connection, type_id: int) -> str:
    """物品名：terminology 覆盖 → `ref.item.zh_name` / `en_name` → type_id 字符串。

    reference.db 还没导入（`item` 表不存在）时退回 id —— 名字缺失不该让整条建议失败。
    """
    try:
        return resolve_item_name(conn, type_id)
    except sqlite3.Error:
        log.debug("item 表不可用，物品名退回 type_id=%s", type_id)
        return str(type_id)


# ════════════════════════════════════════════════════════════════
#  对外接口
# ════════════════════════════════════════════════════════════════


def get_trade_advice(
    type_id: int,
    region_id: int = JITA_RID,
    *,
    trend_30d: float | None = None,
    broker_pct: float | None = None,
    sales_tax_pct: float | None = None,
    min_daily_volume: float = 10.0,
    _db=None,
) -> dict:
    """单个物品的「挂单还是吃单」建议（只读；字段与口径见模块 docstring）。

    `trend_30d` = 大盘方向（CPI 近 30 天涨跌 %），`None` = 不知道 → 不做大盘修正。
    `broker_pct` / `sales_tax_pct` = 该角色的经纪人费率 / 销售税率（%），`None` 时取
    `core.eve_formulas` 的基础默认值（`BROKER_FEE_BASE` / `SALES_TAX_BASE`）——
    本函数**不读角色设置**，要按角色算就由调用方传参。
    `min_daily_volume` = 薄市场门槛（件/天）。

    浮点字段：价格与挂单量原样给出；百分比 / 日均保留 4 位小数，`turnDays` 保留 2 位。
    """
    broker = float(BROKER_FEE_BASE if broker_pct is None else broker_pct)
    tax = float(SALES_TAX_BASE if sales_tax_pct is None else sales_tax_pct)
    fee_pct = _round_trip_fee_pct(broker, tax)

    eff_region_id = (
        PLEX_REGION_ID if (int(type_id) == PLEX_TYPE_ID and int(region_id) != PLEX_REGION_ID) else int(region_id)
    )

    conn_mgr = _db or get_db()
    with conn_mgr.connect("mkt", "ref") as conn:
        name = _resolve_name(conn, type_id)
        buy, sell = _load_quotes(conn, type_id, eff_region_id)
        if buy is None and sell is None and eff_region_id != int(region_id):
            buy, sell = _load_quotes(conn, type_id, int(region_id))
        anchor = _latest_history_anchor(conn, type_id, eff_region_id)
        day_volume = _load_day_volume(conn, type_id, eff_region_id, HISTORY_DAYS, anchor=anchor)
        trading_days_30 = _load_trading_days_30(conn, type_id, eff_region_id, anchor=anchor)
        if day_volume is None and eff_region_id != int(region_id):
            anchor = _latest_history_anchor(conn, type_id, int(region_id))
            day_volume = _load_day_volume(conn, type_id, int(region_id), HISTORY_DAYS, anchor=anchor)
            trading_days_30 = _load_trading_days_30(conn, type_id, int(region_id), anchor=anchor)
        order_volume = _load_order_volume(conn, type_id, eff_region_id)
        if order_volume is None and eff_region_id != int(region_id):
            order_volume = _load_order_volume(conn, type_id, int(region_id))
        percentile_90d = _load_percentile_90d(
            conn, type_id, eff_region_id, sell if sell is not None else buy, anchor=anchor
        )

    spread = _spread_pct(buy, sell) if buy is not None and sell is not None else None
    turn = _turn_days(order_volume, day_volume)
    suggested_buy = next_undercut_price(buy, "buy") if buy is not None else None
    suggested_sell = next_undercut_price(sell, "sell") if sell is not None else None
    net_spread_pct = round(spread - fee_pct, 4) if spread is not None else None
    safe_daily_volume = round(day_volume * 0.1, 1) if day_volume is not None else None
    ref_mid = ((buy + sell) / 2.0) if (buy is not None and sell is not None) else (sell or buy or 0.0)
    daily_isk = (day_volume * ref_mid) if (day_volume is not None and ref_mid > 0) else 0.0
    is_thin_market = (day_volume is None) or (
        day_volume < min_daily_volume and not (daily_isk >= MIN_DAILY_ISK and trading_days_30 >= MIN_TRADING_DAYS_30)
    )
    buy_side_verdict = "no_data"
    sell_side_verdict = "no_data"
    market_making_advice = ""
    #: 成交量的一句话（缺数据时如实说「没有记录」，不说「0 件」）
    vol_phrase = (
        t(
            f"近 {HISTORY_DAYS} 个日历天没有成交记录",
            f"No trades recorded in the last {HISTORY_DAYS} calendar days",
        )
        if day_volume is None
        else t(
            f"近 {HISTORY_DAYS} 个日历天日均成交 {day_volume:,.2f} 件",
            f"Average daily volume {day_volume:,.2f} units over the last {HISTORY_DAYS} calendar days",
        )
    )
    fee_phrase = t(
        f"来回费用 {fee_pct:,.2f}%（买侧经纪人 {broker:,.2f}% + 卖侧经纪人 {broker:,.2f}% + 销售税 {tax:,.2f}%）",
        f"Round-trip fees {fee_pct:,.2f}% (buy-side broker {broker:,.2f}% + sell-side broker {broker:,.2f}% "
        f"+ sales tax {tax:,.2f}%)",
    )

    reasons: list[str] = []
    if buy is None or sell is None:
        # ── 规则 1：取不到买卖价 → no_data（任一侧缺价都算，见模块 docstring 收口 1）
        missing = (
            t("买价和卖价", "both buy and sell prices")
            if buy is None and sell is None
            else (t("买价", "buy price") if buy is None else t("卖价", "sell price"))
        )
        verdict = "no_data"
        reasons.append(
            t(
                f"取不到{missing}：本地 market_prices 里 region {region_id} 没有该物品挂单行，或价格列为 0",
                f"Cannot get {missing}: local market_prices has no order row for this item in region {region_id}, "
                "or the price column is 0",
            )
        )
        reasons.append(
            t(
                f"{vol_phrase}（有成交记录，但没有可挂的报价）",
                f"{vol_phrase} (trades exist, but there is no quotable price)",
            )
            if day_volume is not None
            else t(
                f"price_history 里也没有它近 {HISTORY_DAYS} 个日历天的成交记录",
                f"price_history also has no trades for it in the last {HISTORY_DAYS} calendar days",
            )
        )
        reasons.append(
            t(
                f"没有买卖价就算不出价差，{fee_phrase}也无从对比 → 先补一次本地报价",
                f"Without buy/sell prices the spread cannot be computed, and {fee_phrase} cannot be compared "
                "→ refresh local quotes first",
            )
        )
        buy_advice = sell_advice = t(NO_DATA_ADVICE, NO_DATA_ADVICE_EN)
    elif is_thin_market:
        # ── 规则 2：薄市场（按日均成交量 + 成交额 + 成交天数联合判定，不误杀高价大船）
        verdict = "avoid_thin"
        buy_side_verdict = "avoid_thin"
        sell_side_verdict = "avoid_thin"
        reasons.append(
            t(
                f"{vol_phrase}，低于薄市场门槛（{min_daily_volume:g} 件/天或日均额 {MIN_DAILY_ISK / 1e6:g}M ISK）",
                f"{vol_phrase}, below thin-market threshold ({min_daily_volume:g} units/day or {MIN_DAILY_ISK / 1e6:g}M ISK/day)",
            )
            if day_volume is not None
            else t(
                f"{vol_phrase}（不按 0 成交算），达不到流动性门槛",
                f"{vol_phrase} (not counted as zero trades), below liquidity threshold",
            )
        )
        reasons.append(
            t(
                f"最高买价 {_isk(buy)} / 最低卖价 {_isk(sell)} ISK，价差 {_pct(spread)}，{fee_phrase}",
                f"Best buy {_isk(buy)} / lowest sell {_isk(sell)} ISK, spread {_pct(spread)}, {fee_phrase}",
            )
        )
        reasons.append(
            t(
                f"卖单挂单量 {order_volume:,.0f} 件，没人接单就换不了手",
                f"Sell order volume {order_volume:,.0f} units; if nobody takes it, it will not move",
            )
            if order_volume is not None
            else t(
                "market_volume_snapshots 里没有该物品快照，卖单队列未知",
                "No snapshot for this item in market_volume_snapshots; sell queue unknown",
            )
        )
        buy_advice = t(
            f"薄市场，别挂大单：{vol_phrase}，挂上去可能长期不成交",
            f"Thin market, do not place big orders: {vol_phrase}; it may stay unsold for a long time",
        )
        sell_advice = (
            t(
                f"薄市场，别重仓：卖单挂单量 {order_volume:,.0f} 件，按当前成交量要慢慢排",
                f"Thin market, do not take a big position: sell order volume {order_volume:,.0f} units; "
                "at current volume it will take a long time to fill",
            )
            if order_volume is not None
            else t(
                "薄市场，别重仓：卖单队列未知，别压大单",
                "Thin market, do not take a big position: sell queue unknown, do not hold a big position",
            )
        )
        market_making_advice = t("不建议双边做市（流动性不足）", "Avoid two-sided market making (thin liquidity)")
    else:
        # ── 规则 3：三轨判定（单边买料 / 单边出货 / 双边做市），统一使用 4 位有效数字 1-Tick 报价
        q_buy = suggested_buy if suggested_buy is not None else buy
        q_sell = suggested_sell if suggested_sell is not None else sell
        can_two_sided = spread is not None and spread > fee_pct * SPREAD_FEE_MULT and q_buy < q_sell
        can_single_order = spread is not None and spread > broker and q_buy < q_sell

        if can_single_order and spread is not None:
            buy_side_verdict = "limit_order"
            buy_advice = t(
                f"挂买单 1-Tick：{_isk(q_buy)} ISK（价差 {_pct(spread)} > 买侧经纪费 {broker:,.2f}%）",
                f"1-Tick buy order: {_isk(q_buy)} ISK (spread {_pct(spread)} > broker fee {broker:,.2f}%)",
            )
            if turn is not None and turn > TURN_DAYS_WARN:
                sell_side_verdict = "limit_order_queue"
                sell_advice = t(
                    f"挂卖单 1-Tick：{_isk(q_sell)} ISK（比砸买单净多约 {spread - broker:.2f}%，但卖单排队约 {turn:.1f} 天）",
                    f"1-Tick sell order: {_isk(q_sell)} ISK (saves ~{spread - broker:.2f}% vs dumping to buy, ~{turn:.1f}d queue)",
                )
            else:
                sell_side_verdict = "limit_order"
                sell_advice = t(
                    f"挂卖单 1-Tick：{_isk(q_sell)} ISK（价差 {_pct(spread)} > 卖侧经纪费 {broker:,.2f}%，明显优于直接砸买单）",
                    f"1-Tick sell order: {_isk(q_sell)} ISK (spread {_pct(spread)} > broker fee {broker:,.2f}%, beats instant sell)",
                )
        else:
            buy_side_verdict = "take_orders"
            sell_side_verdict = "take_orders"
            buy_advice = t(
                f"价差太窄，直接吃卖单（{_isk(sell)} ISK）",
                f"Spread too narrow, buy from best sell order ({_isk(sell)} ISK)",
            )
            sell_advice = t(
                f"价差太窄，直接卖给最高买单（{_isk(buy)} ISK）",
                f"Spread too narrow, sell to best buy order ({_isk(buy)} ISK)",
            )

        if can_two_sided:
            verdict = "two_sided"
            market_making_advice = t(
                f"适合双边做市：1-Tick 买 {_isk(q_buy)} / 卖 {_isk(q_sell)}（净价差 {_pct(net_spread_pct)}）",
                f"Good for two-sided quotes: 1-Tick buy {_isk(q_buy)} / sell {_isk(q_sell)} (net spread {_pct(net_spread_pct)})",
            )
            reasons.append(
                t(
                    f"价差 {_pct(spread)} > {fee_phrase}的 {SPREAD_FEE_MULT:g} 倍（{_pct(fee_pct * SPREAD_FEE_MULT)}），"
                    "双边做市与单边挂单均划算",
                    f"Spread {_pct(spread)} > {fee_phrase} × {SPREAD_FEE_MULT:g} ({_pct(fee_pct * SPREAD_FEE_MULT)}); "
                    "both market making and one-sided orders are worthwhile",
                )
            )
        else:
            verdict = "take_orders"
            market_making_advice = t(
                f"不适合双边倒卖（价差 {_pct(spread)} 不足来回费用 {_pct(fee_pct)} 的 {SPREAD_FEE_MULT:g} 倍）",
                f"Avoid two-sided flipping (spread {_pct(spread)} below {SPREAD_FEE_MULT:g}× round-trip fee {_pct(fee_pct)})",
            )
            reasons.append(
                t(
                    f"价差 {_pct(spread)} 覆盖不了双边来回费用 {_pct(fee_pct)} 的 {SPREAD_FEE_MULT:g} 倍"
                    f"（{_pct(fee_pct * SPREAD_FEE_MULT)}），但单边只要价差 > 经纪费 {broker:,.2f}% 仍宜挂单",
                    f"Spread {_pct(spread)} cannot cover {SPREAD_FEE_MULT:g}× round-trip fee {_pct(fee_pct)}, "
                    f"but one-sided orders still pay off when spread > broker fee {broker:,.2f}%",
                )
            )

        reasons.append(
            t(
                f"{vol_phrase}，流动性充足（日均额约 {daily_isk / 1e6:,.1f}M ISK）",
                f"{vol_phrase}, sufficient liquidity (~{daily_isk / 1e6:,.1f}M ISK/day)",
            )
        )
        reasons.append(
            t(
                f"最高买价 {_isk(buy)} / 最低卖价 {_isk(sell)} ISK → 4 位有效数字 1-Tick 报价 {_isk(q_buy)} / {_isk(q_sell)}",
                f"Best buy {_isk(buy)} / lowest sell {_isk(sell)} ISK → 4-sig-fig 1-Tick quotes {_isk(q_buy)} / {_isk(q_sell)}",
            )
        )

    # ── 规则 4：大盘修正（no_data 的固定文案不接大盘话术，见模块 docstring 收口 2）
    if verdict != "no_data" and trend_30d is not None:
        trend = float(trend_30d)
        if trend <= TREND_DOWN_PCT:
            note = t(
                f"大盘近 30 天 {trend:+.1f}%：趋势向下，别挂高价等，尽快出手",
                f"Market over the last 30 days {trend:+.1f}%: trend is down, do not wait for a high price, "
                "sell as soon as possible",
            )
        elif trend >= TREND_UP_PCT:
            note = t(
                f"大盘近 30 天 {trend:+.1f}%：可以挂高一点慢慢卖",
                f"Market over the last 30 days {trend:+.1f}%: you can quote a bit higher and sell slowly",
            )
        else:
            note = ""
        if note:
            reasons.append(note)
            buy_advice = f"{buy_advice}{t('；', '; ')}{note}"
            sell_advice = f"{sell_advice}{t('；', '; ')}{note}"

    # ── 规则 5：卖单队列排得太久
    if turn is not None and turn > TURN_DAYS_WARN and order_volume is not None and day_volume:
        reasons.append(
            t(
                f"卖单队列约 {turn:,.1f} 天量（挂单量 {order_volume:,.0f} ÷ 近 {HISTORY_DAYS} 天日均 "
                f"{day_volume:,.2f}）：挂单要排队，想快出就贴着买价卖",
                f"Sell queue is about {turn:,.1f} days of volume (order volume {order_volume:,.0f} ÷ average daily "
                f"{day_volume:,.2f} over the last {HISTORY_DAYS} days): quoting has to wait; to sell fast, quote near "
                "the buy price",
            )
        )

    return {
        "typeId": int(type_id),
        "name": name,
        "buyPrice": buy,
        "sellPrice": sell,
        "suggestedBuyPrice": suggested_buy,
        "suggestedSellPrice": suggested_sell,
        "spreadPct": round(spread, 4) if spread is not None else None,
        "net_spread_pct": net_spread_pct,
        "roundTripFeePct": round(fee_pct, 4),
        "dayVolume": round(day_volume, 4) if day_volume is not None else None,
        "safe_daily_volume": safe_daily_volume,
        "percentile_90d": percentile_90d,
        "orderVolume": order_volume,
        "turnDays": round(turn, 2) if turn is not None else None,
        "caliber": t(CALIBER, CALIBER_EN),
        "verdict": verdict,
        "buySideVerdict": buy_side_verdict,
        "sellSideVerdict": sell_side_verdict,
        "marketMakingAdvice": market_making_advice,
        "buyAdvice": buy_advice,
        "sellAdvice": sell_advice,
        "reasons": reasons,
    }
