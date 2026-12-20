"""市场大盘纯格式化 / 视图 dict 装配 / 诊断文案（无 Qt 桥状态）。"""

from __future__ import annotations

import time
from typing import Any

from core.constants import TRADE_HUB_IDS
from core.logger import log

#: 缺值占位符（与全仓一致：不用 0 冒充「没数据」）
_DASH = "—"

#: 异动榜「薄市场」阈值：近 N 日**日均成交量**低于它就标「薄」。
#: 单笔成交就能推出来的百分比基本都出自这些行（实测 `共和舰队热能涂层` 3 天 +161843%，
#: 窗口里只有 1 笔成交）—— 指数侧有 ±20% 日收益截断，异动榜没有，所以这个标记必须有。
_THIN_VOLUME = 10
#: 异动榜涨幅的**显示**上限（百分点）：绝对值超过它就夹成这两个文案。
#: **只夹显示文本**，真值仍留在 `chg` 字段里（排序与后续判据都用真值）。
_CHG_OVER_TEXT = ">+9999%"
_CHG_UNDER_TEXT = "<-9999%"
_CHG_DISPLAY_CAP = 9999.0

#: 五个指数的折线颜色（token 名，QML 侧翻成 `Theme.*`）。按后端返回顺序取，多余的回环。
_SERIES_TOKENS = (
    "PRIMARY",
    "ACCENT_CYAN",
    "ACCENT_PURPLE",
    "ACCENT_YELLOW",
    "ACCENT_ORANGE",
    "ACCENT_GREEN",
)

#: 后端 `source` 字段（机器名）→ 人读的口径标签。
#: 计划 §4.1 要求传导链/成员表带「口径标签」：指数与异动榜只用成交均价，
#: 缺历史时才退回挂单卖价，这几十个像素的文字是用户判断数字可信度的依据。
_SOURCE_LABELS = {
    "history": "成交均价",
    "snapshot": "挂单卖价",
    "fixed": "固定篮子",
    "tier": "用途层级",
    "liquidity": "流动性 top-N",
}

#: 异动榜的观察窗口（天）与后端取数上限。
_MOVER_DAYS = 3
_MOVER_LIMIT = 50
#: 异动榜**每区**最多画多少行。后端给 50 条，全画进 Repeater 会让整页光建项就上千个；
#: 页面本身没有内层滚动，靠外层 Flickable，故这里就截断（并如实写出「显示前 N 条」）。
_MOVER_DISPLAY_CAP = 20
#: 篮子成员表最多画多少行（CPI 代理有 300 个成分，全画会拖垮页面）。
_MEMBER_CAP = 20
#: 传导链下钻层级（`get_transmission_chain` 的 depth）
_CHAIN_DEPTH = 2

#: 成交额序列的回看窗口（算「量价背离」用）
_TURNOVER_DAYS = 30
#: 各中心快照天数低于它就标「样本太短」（计划 §6：除 Jita 外只有 5–9 天）
_HUB_MIN_DAYS = 20
#: 量价背离判据：指数涨超这个百分点、且成交额环比跌超下面的百分点 → 虚涨提示
_DIVERGENCE_CHG_PCT = 0.5
_DIVERGENCE_TURNOVER_PCT = -5.0



def _contrast_color(color_or_token: str, bg_hex: str | None = None) -> str:
    """把主题 token 名或 #rrggbb 色值通过 `ensure_contrast` 校正到 WCAG 非文字 3:1。"""
    from domain.theme_contrast import MIN_NON_TEXT_RATIO, ensure_contrast
    from ui_qml.theme import registry as theme

    bg = bg_hex or theme.BG_SURFACE
    raw = str(color_or_token or "").strip()
    if raw.startswith("#") and len(raw) in (4, 7):
        color = raw
    else:
        resolved = getattr(theme, raw, None)
        color = resolved if isinstance(resolved, str) and resolved.startswith("#") else theme.PRIMARY
    try:
        return ensure_contrast(color, bg, MIN_NON_TEXT_RATIO)
    except Exception:
        log.debug("ui_qml/bridge/market_pulse_formatters.py:79 suppressed exception", exc_info=True)
        return color


def _spread_fill_hex(hex_color: str, alpha: str = "33") -> str:
    """#rrggbb → #aarrggbb（Qt 半透明填充色）。"""
    clean = str(hex_color or "").strip().lstrip("#")
    if len(clean) == 6:
        return f"#{alpha}{clean}"
    return f"#{alpha}22c55e"


#: 动态产业链中文兜底标签（防止后端只返回 key 或旧英文名）
_CHAIN_FALLBACK_LABELS: dict[str, str] = {
    "t1_ships": "T1 常规舰船链",
    "t2_ships_gear": "T2 舰船与装备链",
    "faction_ships_gear": "势力舰船与装备链",
    "capital_ships": "旗舰级舰船链",
    "special_ships": "特殊舰船链",
}
_CHAIN_FALLBACK_SUBTITLES: dict[str, str] = {
    "t1_ships": "常规 T1 帝国舰船（不含旗舰/特殊/势力）· 近 30 日成交额 Top 8",
    "t2_ships_gear": "T2 舰船与核心装备（不含特殊/T3）· 近 30 日成交额 Top 8",
    "faction_ships_gear": "海军/海盗/三神裔/EDENCOM/死亡无畏 · 近 30 日成交额 Top 8",
    "capital_ships": "泰坦/无畏/航母/超航/力辅/货舰/工业指挥 · 近 30 日成交额 Top 8",
    "special_ships": "实践/元帅/SoCT/AT 等特殊限定舰船 · 近 30 日成交额 Top 8",
}

#: 受影响物料来源中文映射
_ALERT_SOURCE_LABELS: dict[str, str] = {
    "inventory": "机库库存",
    "plan": "制造计划",
}

#: 晴雨表支持的时间窗口（天）
BAROMETER_DAY_OPTIONS: tuple[int, ...] = (90, 180, 365)
DEFAULT_BAROMETER_DAYS = 365

#: 经济晴雨表空态模板（避免 QML 读 undefined）
_EMPTY_BAROMETER: dict[str, Any] = {
    "plexPriceText": _DASH,
    "plexChg1Text": _DASH,
    "plexChg1Token": "TEXT_SECONDARY",
    "plexChg7Text": _DASH,
    "plexChg7Token": "TEXT_SECONDARY",
    "omegaMonthlyText": _DASH,
    "injectorPriceText": _DASH,
    "injectorChg7Text": _DASH,
    "injectorChg7Token": "TEXT_SECONDARY",
    "extractorPriceText": _DASH,
    "extractorChg7Text": _DASH,
    "extractorChg7Token": "TEXT_SECONDARY",
    "netYieldText": _DASH,
    "netYieldToken": "TEXT_SECONDARY",
    "skillFarmNetText": _DASH,
    "skillFarmNetToken": "TEXT_SECONDARY",
    "singleSlotMonthlyGrossText": _DASH,
    "breakevenPlexText": _DASH,
    "priceBasisText": _DASH,
    "spCostTable": [],
    "spreadSeries": [],
    "brainProfitBars": [],
    "brainProfitSeries": [],
    "trainingProfile": {
        "remapMode": "optimal",
        "implantBonus": 5,
        "biologyLevel": 5,
        "spTier": "50m_80m",
        "monthlyPlex": 500.0,
        "spPerHourText": "2,700 SP/h",
        "monthlySpText": "1,944,000 SP",
        "monthlyExtractionsText": "3.89 管/月",
    },
    "plexCandles": [],
    "xLabels": [],
    "days": DEFAULT_BAROMETER_DAYS,
    "note": "等待经济晴雨表数据（PLEX / 脑浆）",
}


def _calc_sales_tax_pct(accounting: int) -> float:
    """按会计学等级计算销售税率（%）。"""
    from core.eve_formulas import calc_sales_tax_rate
    from core.skill_keys import ACCOUNTING

    lvl = max(0, min(5, int(accounting)))
    return float(calc_sales_tax_rate({ACCOUNTING: lvl}))


def _calc_training_profile_defaults(
    remap_mode: str = "optimal",
    implant_bonus: int = 5,
    biology_level: int = 5,
    sp_tier: str = "50m_80m",
    monthly_plex: float = 500.0,
) -> dict[str, Any]:
    """按属性重分配与插头本地估算训练速率（后端未返回 training_profile 时的兜底）。"""
    mode = str(remap_mode or "optimal")
    imp = max(0, min(5, int(implant_bonus)))
    bio = max(0, min(5, int(biology_level)))
    if mode == "optimal":
        primary, secondary = 27, 21
    elif mode == "unremapped":
        primary, secondary = 20, 20
    else:
        primary, secondary = 24, 20
    sp_per_min = (primary + imp) + (secondary + imp) * 0.5
    sp_per_hour = sp_per_min * 60.0
    monthly_sp = sp_per_hour * 24.0 * 30.0
    monthly_extractions = monthly_sp / 500_000.0
    return {
        "remapMode": mode,
        "implantBonus": imp,
        "biologyLevel": bio,
        "spTier": str(sp_tier or "50m_80m"),
        "monthlyPlex": max(50.0, min(1000.0, float(monthly_plex))),
        "spPerHourText": f"{sp_per_hour:,.0f} SP/h",
        "monthlySpText": f"{monthly_sp:,.0f} SP",
        "monthlyExtractionsText": f"{monthly_extractions:.2f} 管/月",
    }


def _format_sp_cost_row(r: dict[str, Any]) -> dict[str, Any]:
    """把后端 SP 成本表行统一归一化成 QML 使用的 camelCase dict。"""
    sp_gain = r.get("sp_gain")
    unit_price = r.get("unit_price")
    isk_per_100k = r.get("isk_per_100k_sp")
    cost_1m_sp = r.get("cost_1m_sp") if "cost_1m_sp" in r else r.get("cost1mSp")
    cost_1m_val = _as_float(cost_1m_sp)
    time_1m_sp = r.get("time_1m_sp") if "time_1m_sp" in r else r.get("time1mSp")
    return {
        "method": str(r.get("method") or r.get("name") or _DASH),
        "spText": str(r.get("spText") or (f"{int(sp_gain):,}" if sp_gain else _DASH)),
        "priceText": str(r.get("priceText") or (f"{_isk_compact(unit_price)} ISK" if unit_price else _DASH)),
        "costPer100kText": str(r.get("costPer100kText") or (_isk_compact(isk_per_100k) if isk_per_100k else _DASH)),
        "cost1mText": str(
            r.get("cost1mText") or (f"{_isk_compact(cost_1m_val)} ISK" if cost_1m_val is not None else _DASH)
        ),
        "time1mText": str(r.get("time1mText") or (str(time_1m_sp) if time_1m_sp not in (None, "") else _DASH)),
        "note": str(r.get("note") or ""),
        "spGain": int(_as_float(r.get("sp_gain") or r.get("spGain")) or 0),
        "spGainText": _int_text(r.get("sp_gain") or r.get("spGain"))
        if (r.get("sp_gain") or r.get("spGain"))
        else str(r.get("spText") or _DASH),
        "unitPrice": _as_float(r.get("unit_price") or r.get("unitPrice")) or 0.0,
        "unitPriceText": _isk_compact(r.get("unit_price") or r.get("unitPrice"))
        if (r.get("unit_price") or r.get("unitPrice"))
        else str(r.get("priceText") or _DASH),
        "iskPer10kSp": (
            float(_as_float(r.get("isk_per_10k_sp")))
            if _as_float(r.get("isk_per_10k_sp")) is not None
            else (
                round(float(_as_float(r.get("isk_per_100k_sp"))) / 10.0, 2)
                if _as_float(r.get("isk_per_100k_sp")) is not None
                else 1e18
            )
        ),
        "iskPer10kText": (
            _isk_compact(r.get("isk_per_10k_sp"))
            if _as_float(r.get("isk_per_10k_sp")) is not None
            else (
                _isk_compact(float(_as_float(r.get("isk_per_100k_sp"))) / 10.0)
                if _as_float(r.get("isk_per_100k_sp")) is not None
                else _DASH
            )
        ),
        "premiumVsOmegaPct": (
            float(_as_float(r.get("premium_vs_omega_pct")))
            if _as_float(r.get("premium_vs_omega_pct")) is not None
            else 1e9
        ),
        "premiumVsOmegaText": (
            "基准"
            if (
                _as_float(r.get("premium_vs_omega_pct")) is not None
                and abs(float(_as_float(r.get("premium_vs_omega_pct")))) < 0.05
            )
            else (
                _pct(r.get("premium_vs_omega_pct")) if _as_float(r.get("premium_vs_omega_pct")) is not None else _DASH
            )
        ),
        "premiumToken": _chg_token(
            -float(_as_float(r.get("premium_vs_omega_pct")))
            if _as_float(r.get("premium_vs_omega_pct")) is not None
            else None
        ),
        "recommended": bool(r.get("recommended", False)),
        "isUserTier": bool(r.get("is_user_tier") or r.get("isUserTier") or False),
    }


def _format_chain_profit_summary(prod_chg_7: Any, cost_chg_7: Any, spread_7d: float | None) -> str:
    """生成人话产业链利润变化摘要（如「成品 +5.7% vs 原料 +2.9% → 制造毛利扩张 +2.8pp」）。"""
    p_val = _as_float(prod_chg_7)
    c_val = _as_float(cost_chg_7)
    gap = spread_7d if spread_7d is not None else (None if p_val is None or c_val is None else (p_val - c_val))
    if p_val is None or c_val is None or gap is None:
        return "成品与原料变化数据不足"
    if gap >= 0.5:
        verdict = f"制造毛利扩张 {gap:+.1f}pp"
    elif gap <= -0.5:
        verdict = f"成本承压 {gap:+.1f}pp"
    else:
        verdict = f"毛利基本持平 {gap:+.1f}pp"
    return f"成品 {p_val:+.1f}% vs 原料 {c_val:+.1f}% → {verdict}"


def _format_catalog_row(c: dict[str, Any]) -> dict[str, Any]:
    """统一格式化产业链目录/成分行（兼容 snake_case 与 camelCase）。"""
    role = str(c.get("role") or "product")
    raw_price = c.get("price")
    price_val = _as_float(raw_price)
    chg1 = c.get("chg_1d") if "chg_1d" in c else (c.get("chg1") if "chg1" in c else c.get("chg_pct"))
    chg7 = c.get("chg_7d") if "chg_7d" in c else (c.get("chg7") if "chg7" in c else c.get("chg"))
    turnover = (
        c.get("daily_isk")
        if c.get("daily_isk") is not None
        else (c.get("turnover") if c.get("turnover") is not None else c.get("isk"))
    )
    chg1_val = _as_float(chg1)
    chg7_val = _as_float(chg7)
    daily_isk_val = _as_float(turnover)
    chg1_text = str(c.get("chg1Text") or c.get("chg1dText") or _pct(chg1))
    chg1_token = str(c.get("chg1Token") or c.get("chg1dToken") or _chg_token(chg1))
    chg7_text = str(c.get("chg7Text") or c.get("chg7dText") or _pct(chg7))
    chg7_token = str(c.get("chg7Token") or c.get("chg7dToken") or _chg_token(chg7))
    turnover_text = str(c.get("turnoverText") or c.get("dailyIskText") or _isk_compact(turnover))
    price_text = _isk_compact(price_val) if price_val is not None else str(c.get("priceText") or _DASH)
    price_full_text = (
        _num(price_val) if price_val is not None else str(c.get("priceFullText") or c.get("priceText") or _DASH)
    )
    vol_ratio_text = str(c.get("volRatioText") or _ratio(c.get("vol_ratio") or c.get("volume_ratio") or c.get("ratio")))
    build_cost = c.get("build_cost") if "build_cost" in c else c.get("buildCost")
    margin_pct = c.get("margin_pct") if "margin_pct" in c else c.get("marginPct")
    margin_pct_val = _as_float(margin_pct)
    build_cost_text = str(c.get("buildCostText") or (_isk_compact(build_cost) if build_cost is not None else _DASH))
    margin_pct_text = str(c.get("marginPctText") or (_pct(margin_pct) if margin_pct is not None else _DASH))
    margin_token = str(c.get("marginToken") or _chg_token(margin_pct))
    return {
        "typeId": int(_as_float(c.get("typeId") or c.get("type_id")) or 0),
        "name": str(c.get("name") or ""),
        "role": role,
        "roleLabel": "原料" if role == "material" else "成品",
        "roleToken": "ACCENT_YELLOW" if role == "material" else "ACCENT_CYAN",
        "priceText": price_text,
        "priceFullText": price_full_text,
        "priceVal": price_val,
        "chg1Text": chg1_text,
        "chg1Token": chg1_token,
        "chg1dText": chg1_text,
        "chg1dToken": chg1_token,
        "chg1dVal": chg1_val,
        "chg7Text": chg7_text,
        "chg7Token": chg7_token,
        "chg7dText": chg7_text,
        "chg7dToken": chg7_token,
        "chg7dVal": chg7_val,
        "turnoverText": turnover_text,
        "dailyIskText": turnover_text,
        "dailyIskVal": daily_isk_val,
        "volRatioText": vol_ratio_text,
        "buildCostText": build_cost_text,
        "marginPctText": margin_pct_text,
        "marginPctVal": margin_pct_val,
        "marginToken": margin_token,
    }


def _format_macro_sector(raw: dict[str, Any]) -> dict[str, Any]:
    """统一格式化宏观行业板块矩阵行（兼容 chg1Text/chg1dText 等前后端字段别名）。"""
    chg1 = raw.get("chg_1d") if "chg_1d" in raw else raw.get("chg1")
    chg7 = raw.get("chg_7d") if "chg_7d" in raw else raw.get("chg7")
    chg30 = raw.get("chg_30d") if "chg_30d" in raw else raw.get("chg30")
    chg90 = raw.get("chg_90d") if "chg_90d" in raw else raw.get("chg90")
    turnover = (
        raw.get("daily_isk_30d")
        if "daily_isk_30d" in raw
        else (raw.get("daily_isk") if "daily_isk" in raw else raw.get("turnover"))
    )
    t_text = _isk_compact(turnover)

    def _fmt_macro_item(bm: dict[str, Any]) -> dict[str, Any]:
        b_c1 = bm.get("chg_1d") if "chg_1d" in bm else bm.get("chg1")
        b_c7 = bm.get("chg_7d") if "chg_7d" in bm else bm.get("chg7")
        b_c30 = bm.get("chg_30d") if "chg_30d" in bm else bm.get("chg30")
        b_turn = bm.get("daily_isk") if "daily_isk" in bm else bm.get("turnover")
        b_price = _as_float(bm.get("price"))
        b_w = _as_float(bm.get("weight_pct"))
        return {
            "typeId": int(_as_float(bm.get("type_id") or bm.get("typeId")) or 0),
            "name": str(bm.get("name") or ""),
            "price": b_price if b_price is not None else 0.0,
            "priceText": _num(b_price),
            "chg1d": _as_float(b_c1) if _as_float(b_c1) is not None else -999999.0,
            "chg1dText": _pct(b_c1),
            "chg1dToken": _chg_token(b_c1),
            "chg7d": _as_float(b_c7) if _as_float(b_c7) is not None else -999999.0,
            "chg7dText": _pct(b_c7),
            "chg7dToken": _chg_token(b_c7),
            "chg30d": _as_float(b_c30) if _as_float(b_c30) is not None else -999999.0,
            "chg30dText": _pct(b_c30),
            "chg30dToken": _chg_token(b_c30),
            "dailyIsk": _as_float(b_turn) or 0.0,
            "turnoverText": _isk_compact(b_turn),
            "weightPct": b_w if b_w is not None else 0.0,
            "weightText": f"{b_w:.1f}%" if b_w is not None else _DASH,
        }

    benchmarks = [_fmt_macro_item(bm) for bm in list(raw.get("benchmarks") or []) if isinstance(bm, dict)]
    raw_all = list(raw.get("all_items") or [])
    all_items = [_fmt_macro_item(it) for it in raw_all if isinstance(it, dict)] if raw_all else list(benchmarks)
    return {
        "key": str(raw.get("key") or ""),
        "label": str(raw.get("label") or raw.get("name") or raw.get("key") or ""),
        "itemCount": int(_as_float(raw.get("item_count") or raw.get("itemCount")) or len(all_items)),
        "chg1": _as_float(chg1) if _as_float(chg1) is not None else -999999.0,
        "chg1Text": _pct(chg1),
        "chg1Token": _chg_token(chg1),
        "chg1dText": _pct(chg1),
        "chg1dToken": _chg_token(chg1),
        "chg7": _as_float(chg7) if _as_float(chg7) is not None else -999999.0,
        "chg7Text": _pct(chg7),
        "chg7Token": _chg_token(chg7),
        "chg7dText": _pct(chg7),
        "chg7dToken": _chg_token(chg7),
        "chg30": _as_float(chg30) if _as_float(chg30) is not None else -999999.0,
        "chg30Text": _pct(chg30),
        "chg30Token": _chg_token(chg30),
        "chg30dText": _pct(chg30),
        "chg30dToken": _chg_token(chg30),
        "chg90": _as_float(chg90) if _as_float(chg90) is not None else -999999.0,
        "chg90Text": _pct(chg90),
        "chg90Token": _chg_token(chg90),
        "chg90dText": _pct(chg90),
        "chg90dToken": _chg_token(chg90),
        "dailyIsk": _as_float(turnover) or 0.0,
        "turnoverText": t_text,
        "turnover30dText": t_text,
        "benchmarks": benchmarks,
        "allItems": all_items,
    }



# ═══════════════════════════════════════════════════════════
#  纯格式化（桥层用例直接断言这些）
# ═══════════════════════════════════════════════════════════


def _as_float(value: Any) -> float | None:
    """转 float；`None`/空串/非数值一律 `None`（调用方据此显示 `—`）。"""
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _num(value: Any) -> str:
    """两位小数（价格/指数现值）。"""
    number = _as_float(value)
    return _DASH if number is None else f"{number:,.2f}"


def _int_text(value: Any) -> str:
    """整数千分位（成交量/家数/天数）。"""
    number = _as_float(value)
    return _DASH if number is None else f"{int(number):,}"


def _qty_text(value: Any) -> str:
    """用量：整数就不带小数点，否则两位（反应配方里有小数用量）。"""
    number = _as_float(value)
    if number is None:
        return _DASH
    return f"{int(number):,}" if number == int(number) else f"{number:,.2f}"


def _pct(value: Any) -> str:
    """百分点 → 带符号百分比（`chg*` 口径）。"""
    number = _as_float(value)
    return _DASH if number is None else f"{number:+.2f}%"


def _share(value: Any) -> str:
    """0–1 份额 → 百分比（`weight` / `cost_share` 口径）。"""
    number = _as_float(value)
    return _DASH if number is None else f"{number * 100:.2f}%"


def _ratio(value: Any) -> str:
    """量比（倍数）。"""
    number = _as_float(value)
    return _DASH if number is None else f"{number:.1f}×"


def _isk_compact(value: Any) -> str:
    """紧凑 ISK 金额（成交额显示用）。"""
    number = _as_float(value)
    if number is None:
        return _DASH
    abs_v = abs(number)
    if abs_v >= 1e12:
        return f"{number / 1e12:.2f}T"
    if abs_v >= 1e9:
        return f"{number / 1e9:.2f}B"
    if abs_v >= 1e6:
        return f"{number / 1e6:.2f}M"
    if abs_v >= 1e3:
        return f"{number / 1e3:.1f}K"
    return f"{number:,.0f}"


def _source_text(value: Any) -> str:
    """口径机器名 → 人读标签（未知值原样回显，缺值 `—`）。"""
    raw = str(value or "")
    return _SOURCE_LABELS.get(raw, raw) or _DASH


def _chg_token(value: Any) -> str:
    """涨跌 → token 名。涨绿跌红、零与缺值用次要色（0 不该看着像上涨）。"""
    number = _as_float(value)
    if number is None or number == 0:
        return "TEXT_SECONDARY"
    return "ACCENT_GREEN" if number > 0 else "ACCENT_RED"


def _short_date(value: str) -> str:
    """`2026-10-05` → `10-05`（横轴标签，一年内的图不需要年份）。"""
    return value[5:] if len(value) >= 10 and value[4] == "-" else value


def _ma7(points: list[dict]) -> list[dict]:
    """7 日移动平均（**尾部窗口**：第 i 点取 i-6..i 的均值，开头够不到 7 天就有几天算几天）。

    放在桥里而不是 QML 里：这是「后端给原始值、桥给可直接画的序列」分工的一部分
    （FLineChart 只画曲线与轴，不做统计；见组件头部说明）。
    """
    values = [float(p.get("y") or 0.0) for p in points]
    out: list[dict] = []
    for index, point in enumerate(points):
        window = values[max(0, index - 6) : index + 1]
        out.append({"x": int(point.get("x") or index), "y": sum(window) / len(window)})
    return out


# ── 各段数据的「视图」装配 ──────────────────────────────────


def _card_hint(key: str, days: int, value: float | None) -> str:
    """卡片的补充说明（空串 = 不显示）。

    PLEX 必须单独说清口径：它**全服统一交易、没有本地市场划分**，历史来自官方
    **Global PLEX Market** region（`19000001`，ESI 里 region 名 `GPMR-01`，CCP ESI
    dev blog 2025-07-04 公布）的 `/markets/19000001/history/`，随 `price_history` 一起入库，
    **带真实 volume / order_count**。`global_price_daily`（`/markets/prices/` 每日快照，
    只有价、没有成交量）只是它**还没拉过全域历史时的兜底**。
    与另外四条（各贸易中心的区域成交均价）不是一个 region、也不是同一种权重口径，
    不能让人以为它是同口径的第五个指数。
    """
    if key == "plex":
        if value is None:
            return "全服统一价：先在「更新价格」里拉到 PLEX 全域市场（19000001）历史才有序列"
        return "全服统一价（历史取自官方 Global PLEX Market，口径不同于另外四条的区域成交均价）"
    if days < 30:
        return "基期短，长窗口不全"
    return ""


def _card_view(raw: dict) -> dict:
    """指数卡：现值 + 今日/7/30/90/180 涨跌（缺值 `—`）+ 口径/基期提示。"""
    changes = (
        ("今日", raw.get("chg1")),
        ("7日", raw.get("chg7")),
        ("30日", raw.get("chg30")),
        ("90日", raw.get("chg90")),
        ("180日", raw.get("chg180")),
    )
    key = str(raw.get("key") or "")
    days = int(_as_float(raw.get("days")) or 0)
    return {
        "key": key,
        "label": str(raw.get("label") or raw.get("key") or ""),
        "valueText": _num(raw.get("value")),
        "chg1": _as_float(raw.get("chg1")),  # 量价背离要用原始值，不解析文案
        "chg30": _as_float(raw.get("chg30")),  # 图例与诊断要原始值
        "days": days,
        "baseDate": str(raw.get("base_date") or _DASH),
        "selected": False,
        "hint": _card_hint(key, days, _as_float(raw.get("value"))),
        "chgs": [{"label": label, "text": _pct(value), "token": _chg_token(value)} for label, value in changes],
    }


#: 折线图的时间粒度（点数 = 交易日数）。用户口径：「如果我想看近 7 日或者近 30 天的，
#: 这个时间粒度没有筛选」——图默认拉满 180 天，五条线挤在一起看不出近期的拐点。
RANGE_OPTIONS: tuple[int, ...] = (7, 30, 90, 180)
RANGE_LABELS: tuple[str, ...] = ("近 7 天", "近 30 天", "近 90 天", "近 180 天")
DEFAULT_RANGE_INDEX = 3  # 默认 180 天（与「刷新指数」的物化窗口一致）



#: 抽屉里物品走势的时间粒度（与主图 RANGE_OPTIONS 分开：price_history 是逐日数据，
#: 这里按自然日切；0 = 全部）
ITEM_RANGE_DAYS = (30, 90, 180, 0)
ITEM_RANGE_LABELS = ("近 30 天", "近 90 天", "近 180 天", "全部")
DEFAULT_ITEM_RANGE_INDEX = 1

#: 主图高度（px）：0 = 还没拖过，由页面按视口算默认值
_CHART_HEIGHT_MIN = 260
_CHART_HEIGHT_MAX = 1400


def _clamp_item_range_index(raw: Any) -> int:
    """物品走势粒度下标 → 合法值（越界/缺失退回默认）。"""
    try:
        index = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_ITEM_RANGE_INDEX
    return index if 0 <= index < len(ITEM_RANGE_DAYS) else DEFAULT_ITEM_RANGE_INDEX


def _clamp_chart_height(raw: Any) -> int:
    """主图高度（px）→ 0（没拖过）或拖动范围内的合法值（脏设置不让图撑爆页面）。"""
    if raw is None:
        return 0
    try:
        height = int(float(raw))
    except (TypeError, ValueError):
        return 0
    if height <= 0:
        return 0
    return max(_CHART_HEIGHT_MIN, min(_CHART_HEIGHT_MAX, height))


def _change_at(points: list[dict], index: int, back: int) -> float | None:
    """第 index 个点相对 back 个点前的涨跌（百分点）；越界/前值为 0 → None。"""
    if back <= 0 or index < back or index >= len(points):
        return None
    now = _as_float(points[index].get("y"))
    before = _as_float(points[index - back].get("y"))
    if now is None or before is None or before == 0:
        return None
    return (now / before - 1.0) * 100.0


def _longest_dates(raw_series: list[dict]) -> list[str]:
    """切片后最长那条序列的完整日期（与 _series_views 的 x 序号一一对应）。

    五条指数同源但长短可能不一（某条早期缺历史）；横轴标签本来就取最长那条，
    明细条必须用同一条的日期，否则「点第 N 个点」会标错日子。
    """
    best: list[str] = []
    for item in raw_series or []:
        points = sorted(
            (p for p in (item.get("points") or []) if _as_float(p.get("value")) is not None),
            key=lambda p: str(p.get("date") or ""),
        )
        if len(points) > len(best):
            best = [str(p.get("date") or "") for p in points]
    return best


def _clamp_range_index(raw: Any) -> int:
    """设置文件里的粒度下标 → 合法下标（越界/缺失退回默认）。"""
    try:
        index = int(raw)
    except (TypeError, ValueError):
        return DEFAULT_RANGE_INDEX
    return index if 0 <= index < len(RANGE_OPTIONS) else DEFAULT_RANGE_INDEX


def _format_data_time(fetched_at: Any) -> str:
    """缓存时间戳 → 「数据时间 MM-DD HH:MM」（界面用；坏值给 `—`）。"""
    try:
        return time.strftime("%m-%d %H:%M", time.localtime(float(fetched_at)))
    except (TypeError, ValueError, OverflowError, OSError):
        return "—"



def _series_views(raw_series: list[dict]) -> tuple[list[dict], list[dict], list[str]]:
    """`get_index_series` → `(原线, 7 日均线, 横轴日期标签)`。

    每条线给 `{key, label, token, points:[{x,y}]}` —— `x` 是**序号**、`y` 是真实值：
    FLineChart 的轴与窗口数学在组件里做（`normalize: true` 时按首点归一到 100），
    桥只把原始值按日期排好序。
    """
    lines: list[dict] = []
    smooth: list[dict] = []
    x_labels: list[str] = []
    longest = 0
    for index, item in enumerate(raw_series or []):
        points = sorted(
            (p for p in (item.get("points") or []) if _as_float(p.get("value")) is not None),
            key=lambda p: str(p.get("date") or ""),
        )
        key = str(item.get("key") or "")
        label = str(item.get("label") or key)
        token = _SERIES_TOKENS[index % len(_SERIES_TOKENS)]
        base = [{"x": i, "y": float(_as_float(p.get("value")) or 0.0)} for i, p in enumerate(points)]
        lines.append({"key": key, "label": label, "token": token, "points": base})
        smooth.append({"key": key, "label": f"{label} 7日均线", "token": token, "points": _ma7(base)})
        # 横轴标签取**最长**那条线的日期（五条线同源，长短不一说明某条缺历史）
        if len(points) > longest:
            longest = len(points)
            x_labels = [_short_date(str(p.get("date") or "")) for p in points]
    return lines, smooth, x_labels


def _members_by_key(raw_series: list[dict]) -> dict[str, list[dict]]:
    """`get_index_series` → `{指数 key: members}`（点卡切篮子时按 key 取）。"""
    out: dict[str, list[dict]] = {}
    for item in raw_series or []:
        key = str(item.get("key") or "")
        if key:
            out[key] = list(item.get("members") or [])
    return out


def _member_view(raw: dict) -> dict:
    """篮子成员行：权重、现价、30 日涨跌、**对指数的贡献**、是否触顶（`capped`）、口径。

    `price` 是后端在**锚定指数日（含）之前最近一次成交均价**（当日没成交就往前找，
    完全没有观测给 `None`）—— 与指数、异动榜同一口径，不用挂单价。

    贡献（百分点）= 权重 × 该成员 30 日涨跌：指数跌 8% 时，一眼看出是**谁在拖**（哪几个
    成分贡献了大部分跌幅）—— 只按权重排序看不出这件事。
    """
    weight = _as_float(raw.get("weight"))
    chg30 = _as_float(raw.get("chg30"))
    contrib = None if weight is None or chg30 is None else weight * chg30
    return {
        "typeId": int(_as_float(raw.get("typeId")) or 0),
        "name": str(raw.get("name") or raw.get("typeId") or ""),
        "weightText": _share(raw.get("weight")),
        "priceText": _num(raw.get("price")),
        "chg30Text": _pct(raw.get("chg30")),
        "chg30Token": _chg_token(raw.get("chg30")),
        "contribText": _pp_text(contrib),
        "contribToken": _chg_token(contrib),
        "capped": bool(raw.get("capped")),
        "sourceText": _source_text(raw.get("source")),
    }


def _pp_text(value: float | None) -> str:
    """百分点文案（贡献度）：`-1.23pp` / `—`。"""
    if value is None:
        return _DASH
    return f"{value:+.2f}pp"


#: 首次使用引导：这一页能回答什么问题、3 步怎么用（用户口径：「有点门槛，我不太会用」）。
_GUIDE_TEXT = (
    "这一页回答一个问题：现在这个市场，该囤、该卖、还是该停。\n"
    "① 先看上面的诊断条与四条实体线的方向（10 秒）；\n"
    "② 哪条线明显偏离就去点它的成员表，看是谁在拉/在拖（「贡献」那一列）；\n"
    "③ 成员表与异动榜的**每一行都能点**：左键开右侧抽屉（挂单建议 + BOM 传导链），"
    "右键出菜单（复制名称 / 加入关注列表 / 加入制造列表）—— 提前备料或提前出货。\n"
    "口径：只用 Jita 的成交均价（挂单价一个人就能推，只做供给予警）；指数 100 = 基期，"
    "跌 = 这一篮子东西整体变便宜。PLEX 是全服统一价，历史取自官方 Global PLEX Market "
    "（region 19000001），与另外四条的区域成交均价不是同一种口径。"
)


#: 每张指数卡的「构成 + 口径」副标题与「怎么看」提示（键 = 指数 key，成员数在调用处补）。
_CARD_META: dict[str, tuple[str, str]] = {
    "mpi": (
        "8 种矿物 · 成交额加权 · 30 天滚动再平衡",
        "CCP 官方 MPI 同款篮子。100 = 基期水平；读数 82 表示这 8 种矿比基期平均便宜 18%。"
        "矿物全线涨 → 采矿端紧缩或需求爆发（该抢料）；全线跌 → 上游在松，别囤料。",
    ),
    "pppi": (
        "官方 MER 初级生产者篮子（2026-09 清单）· 成交额加权 · 30 天滚动再平衡",
        "官方 MER PPPI 成员：矿石/冰/月矿/行星产物/发明投入品等（1,022 个 type）。它涨而 SPPI 没涨 → 冶炼与中间品在吃利润。",
    ),
    "sppi": (
        "官方 MER 次级生产者篮子（2026-09 清单）· 成交额加权 · 30 天滚动再平衡",
        "官方 MER SPPI 成员：T2 组件、打捞物、蓝图、增效体等（3,356 个 type）。它涨得比 CPI 快 → 生产端瓶颈，该卖组件而不是卖成品。",
    ),
    "cpi": (
        "官方 MER CPI 篮子（2026-09 清单）· 成交额加权 · 30 天滚动再平衡",
        "官方 CCP MER 消费品篮子（14,483 个 type，含舰船/模块/弹药/植入体等）。"
        "终端需求的温度计：成品在跌而原料没跌 → 加工利润被压缩；成品跌得比原料快 → 需求在退，别囤料、成品早出手。",
    ),
    "plex": (
        "全服统一价 · ISK 锚（官方 Global PLEX Market 成交历史）",
        "PLEX 价格**全服统一、没有区域划分**，历史取自官方 **Global PLEX Market** region"
        "（region 19000001，ESI 里 region 名 GPMR-01，CCP ESI dev blog 2025-07-04 公布）的日线，"
        "随「更新价格」入库、带真实成交量与订单量；/markets/prices/ 的每日快照仅作兜底。"
        "它涨 = ISK 贬值；四条实体线不动而它涨，说明只是货币现象，不是供需。",
    ),
}


def _card_meta(key: str, members: int) -> tuple[str, str]:
    """卡片副标题（构成/口径）与「怎么看」提示；成员数塞进 N 占位（无 N 的文案原样）。"""
    subtitle, tip = _CARD_META.get(key, ("", ""))
    if members > 0:
        subtitle = subtitle.replace("N", str(members))
    elif "N" in subtitle:
        subtitle = "官方 MER CPI 篮子（成员数暂不可用）"
    return subtitle, tip


def _diagnosis(cards: list[dict], breadth: dict, adv_decl: str) -> list[dict]:
    """把指数与广度压成 2~4 条**带含义的结论**（规则推导，不是预测）。

    每条给 `{text, token}`：`text` 是人话结论 + 「含义：…」，`token` 决定颜色
    （涨绿/跌红/中性）。用户口径是「不知道这页有什么用」——所以这里必须把数字翻译成
    「那我该干什么」，而不是再摆一遍数字。
    """
    by_key = {card["key"]: card for card in cards}
    real = [k for k in ("mpi", "pppi", "sppi", "cpi") if by_key.get(k, {}).get("chg30") is not None]
    out: list[dict] = []

    if not real:
        return [
            {
                "text": "还没有可算的指数 —— 先在顶栏「更新价格」拉一次市场历史"
                "（成交历史在 ESI 侧一次给全，跑一轮就有 90/180 天窗口）",
                "token": "TEXT_SECONDARY",
            }
        ]

    avg30 = sum(float(by_key[k]["chg30"]) for k in real) / len(real)
    if avg30 <= -3:
        out.append(
            {
                "text": f"整体在通缩：四条实体线近 30 天平均 {avg30:+.1f}%"
                "。含义：现金更值钱，别囤料、成品尽快出手，扩产要谨慎。",
                "token": "ACCENT_GREEN" if avg30 > 0 else "ACCENT_RED",
            }
        )
    elif avg30 >= 3:
        out.append(
            {
                "text": f"整体在通胀：四条实体线近 30 天平均 {avg30:+.1f}%"
                "。含义：实物在涨价，可考虑提前备料；但先看是全线涨还是单环节涨。",
                "token": "ACCENT_YELLOW",
            }
        )
    else:
        out.append(
            {
                "text": f"大盘走平：四条实体线近 30 天平均 {avg30:+.1f}%（±3% 以内视为横盘）"
                "。含义：趋势不帮忙，收益主要看具体物品的价差与产能。",
                "token": "TEXT_SECONDARY",
            }
        )

    mpi = _as_float(by_key.get("mpi", {}).get("chg30"))
    cpi = _as_float(by_key.get("cpi", {}).get("chg30"))
    if mpi is not None and cpi is not None:
        gap = cpi - mpi  # 成品相对原料的强弱
        if gap >= 1.5:
            out.append(
                {
                    "text": f"加工端在改善：成品（CPI {cpi:+.1f}%）比原料（MPI {mpi:+.1f}%）更抗跌。"
                    "含义：制造出售的价差在变宽，值得多排产。",
                    "token": "ACCENT_GREEN",
                }
            )
        elif gap <= -1.5:
            out.append(
                {
                    "text": f"加工端在恶化：成品（CPI {cpi:+.1f}%）比原料（MPI {mpi:+.1f}%）跌得更狠。"
                    "含义：造出来卖不上价，先按需生产、别压库存。",
                    "token": "ACCENT_RED",
                }
            )

    adv = _as_float(breadth.get("advancers"))
    dec = _as_float(breadth.get("decliners"))
    if adv is not None and dec is not None and (adv + dec) > 0:
        ratio = adv / max(1.0, dec)
        if ratio >= 1.5:
            word, token = "普涨（涨家数明显多于跌家数）", "ACCENT_GREEN"
        elif ratio <= 0.67:
            word, token = "普跌（跌家数明显多于涨家数）", "ACCENT_RED"
        else:
            word, token = "分化（涨跌家数接近，说明是个别板块在动）", "TEXT_SECONDARY"
        out.append(
            {
                "text": f"广度：{word} —— {adv_decl}。含义："
                + ("普涨时跟大盘走比较安全；" if ratio >= 1.5 else "")
                + ("普跌时优先保现金；" if ratio <= 0.67 else "")
                + "分化时去看下面的异动榜找线索。",
                "token": token,
            }
        )

    thin = [card["key"] for card in cards if card.get("days", 0) < 180 and card["key"] != "plex"]
    if thin:
        out.append(
            {
                "text": "长窗口还在补数："
                + "、".join(card["label"] for card in cards if card["key"] in thin)
                + " 的 90/180 天窗口未满 —— 成交历史一次能拉全，跑一轮「更新价格」即可。",
                "token": "TEXT_SECONDARY",
            }
        )
    return out


def _chg_display_text(value: Any) -> str:
    """异动榜涨幅文案：绝对值超过显示上限就夹住。

    `+161843%` 这种数字在界面上看着像 bug 而不是行情（实测来自**一笔**成交），
    所以只夹**显示文本**；真值仍由 `_mover_view` 的 `chg` 字段带出去。
    """
    number = _as_float(value)
    if number is None:
        return _DASH
    if number > _CHG_DISPLAY_CAP:
        return _CHG_OVER_TEXT
    if number < -_CHG_DISPLAY_CAP:
        return _CHG_UNDER_TEXT
    return _pct(number)


def _mover_view(raw: dict, labels: dict[str, str]) -> dict:
    """异动行：现价、涨跌、成交量、量比、命中哪些指数（key 翻成人读的 label）。

    `thin` = 近 N 日日均成交量低于 `_THIN_VOLUME`（**薄市场**）—— 界面给这行打「薄」标记：
    这种行的百分比往往只是一笔成交推出来的，`qualified` 那区才过流动性门槛。
    成交量查不到（`None`）时不打标记：「不知道」不等于「薄」。
    """
    keys = raw.get("index_keys") or []
    names = [labels.get(str(k), str(k)) for k in keys]
    volume = _as_float(raw.get("volume"))
    return {
        "typeId": int(_as_float(raw.get("typeId")) or 0),
        "name": str(raw.get("name") or raw.get("typeId") or ""),
        "priceText": _num(raw.get("price")),
        "chg": _as_float(raw.get("chg")),  # 真值（显示文本可能被夹过）
        "chgText": _chg_display_text(raw.get("chg")),
        "chgToken": _chg_token(raw.get("chg")),
        "volumeText": _int_text(raw.get("volume")),
        "ratioText": _ratio(raw.get("volume_ratio")),
        "thin": volume is not None and volume < _THIN_VOLUME,
        "qualified": bool(raw.get("qualified")),
        #: |涨幅| ≥ 200%（`market_movers_service.EXTREME_CHG_PCT`）：可能是真行情、
        #: 也可能是数据问题 —— UI 上标一下让用户自己判断，而不是替用户过滤掉
        "extreme": bool(raw.get("extreme")),
        "indexText": "、".join(names) if names else _DASH,
    }


def _chain_view(raw: dict) -> dict:
    """传导链行：层级（QML 按它缩进）、用量、成本占比、30/90/180 涨跌、未跟涨、口径。"""
    return {
        "level": int(_as_float(raw.get("level")) or 0),
        "typeId": int(_as_float(raw.get("typeId")) or 0),
        "parentTypeId": int(_as_float(raw.get("parent_type_id")) or 0),
        "name": str(raw.get("name") or raw.get("typeId") or ""),
        "qtyText": _qty_text(raw.get("qty")),
        "priceText": _num(raw.get("price")),
        "costShareText": _share(raw.get("cost_share")),
        "chg30Text": _pct(raw.get("chg30")),
        "chg30Token": _chg_token(raw.get("chg30")),
        "chg90Text": _pct(raw.get("chg90")),
        "chg90Token": _chg_token(raw.get("chg90")),
        "chg180Text": _pct(raw.get("chg180")),
        "chg180Token": _chg_token(raw.get("chg180")),
        # `not_caught_up` 算不出来时后端给 `None`（不是 False）—— 只有**确实**没跟涨才高亮，
        # 「不知道」不该看着像「安全」。
        "notCaughtUp": raw.get("not_caught_up") is True,
        "sourceText": _source_text(raw.get("source")),
    }


def _status_view(raw: dict) -> dict:
    """数据状态行：`Jita：29 天 · 最后 2026-10-05`（样本太短的标黄）。"""
    days = int(_as_float(raw.get("days")) or 0)
    last = str(raw.get("last") or _DASH)
    hub = str(raw.get("hub") or "")
    suffix = "" if days else "（还没有快照）"
    return {
        "hub": hub,
        "days": days,
        "text": f"{hub}：{days} 天 · 最后 {last}{suffix}",
        "token": "ACCENT_YELLOW" if raw.get("short") else "TEXT_SECONDARY",
    }


def _status_hint(rows: list[dict], region_id: int) -> str:
    """状态条的说明文案 —— 计划 §6 要求把「其余中心天数不足」明确写出来。"""
    if not rows:
        return "本地还没有各中心快照 —— 先在顶栏点「更新价格」"
    short = [r for r in rows if r.get("short")]
    if not short:
        return ""
    listed = "、".join(f"{r['hub']} {r['days']} 天" for r in short)
    jita_days = next((r["days"] for r in rows if int(TRADE_HUB_IDS.get(str(r["hub"]), 0)) == region_id), 0)
    return f"指数只用 Jita（{jita_days} 天历史）；以下中心快照太短，不参与计算：{listed}"


def _turnover_text(series: list[dict], breadth: dict) -> str:
    """成交额文案：优先用本地算的日序列（只有它带环比），没有就退回 `get_breadth` 的当日值。"""
    if series:
        last = _as_float(series[-1].get("isk"))
        if last is not None:
            text = f"成交额 {last:,.0f} ISK（{series[-1].get('date') or _DASH}）"
            previous = _as_float(series[-2].get("isk")) if len(series) >= 2 else None
            if previous:
                text += f" 环比 {(last - previous) / previous * 100:+.1f}%"
            return text
    value = _as_float(breadth.get("turnover"))
    if value is None:
        return "成交额 —"
    return f"成交额 {value:,.0f} ISK（{breadth.get('date') or _DASH}）"


def _adv_decl_text(breadth: dict) -> str:
    """涨跌家数文案。"""
    if _as_float(breadth.get("advancers")) is None and _as_float(breadth.get("decliners")) is None:
        return "涨跌家数 —"
    return f"涨 {_int_text(breadth.get('advancers'))} / 跌 {_int_text(breadth.get('decliners'))} / 平 {_int_text(breadth.get('unchanged'))}"


def _divergence(chg_pct: float | None, series: list[dict]) -> tuple[str, str]:
    """量价背离判据 → `(文案, token)`。

    计划 §4.1：「价涨量跌＝虚涨」。这里取**指数涨超 +0.5% 而成交额环比跌超 5%** ——
    成交额下来了说明推动价格的不是真实成交（挂单/个别玩家），指数涨得不牢。
    判据的两个阈值是命名常量，改口径只改常量。
    """
    if chg_pct is None or len(series) < 2:
        return "", ""
    last = _as_float(series[-1].get("isk"))
    previous = _as_float(series[-2].get("isk"))
    if not last or not previous:
        return "", ""
    ratio = (last - previous) / previous * 100.0
    if chg_pct > _DIVERGENCE_CHG_PCT and ratio < _DIVERGENCE_TURNOVER_PCT:
        return (
            f"⚠ 量价背离：指数 {chg_pct:+.2f}% 而成交额环比 {ratio:+.1f}% —— 可能是虚涨（挂单推动，成交没跟上）",
            "ACCENT_YELLOW",
        )
    return "", ""



_ADVICE_TITLES: dict[str, str] = {
    "two_sided": "两侧挂单划算",
    "take_orders": "直接吃单更划算",
    "avoid_thin": "薄市场：别挂大单",
    "no_data": "本地没有这只物品的挂单/成交数据",
}

_ADVICE_TOKENS: dict[str, str] = {
    "two_sided": "ACCENT_GREEN",
    "take_orders": "PRIMARY",
    "avoid_thin": "ACCENT_YELLOW",
    "no_data": "TEXT_SECONDARY",
}

#: 没有建议时的**完整形状**（而不是空 dict）：QML 直接读 `advice.buyAdvice`，
#: 空 dict 上取键在 QML 里是 `undefined` 并刷「Unable to assign [undefined]」告警。
_EMPTY_ADVICE: dict[str, Any] = {
    "verdict": "",
    "title": "",
    "token": "",
    "buyAdvice": "",
    "sellAdvice": "",
    "reasons": [],
    "caliber": "",
    "metrics": [],
    "buyPrice": None,
    "sellPrice": None,
    "percentile90dText": _DASH,
    "netSpreadPctText": _DASH,
    "safeDailyVolumeText": _DASH,
}


def _advice_view(raw: dict) -> dict:
    """`get_trade_advice` → QML 展示字段（含关键数字行）。

    数字行把「为什么这么建议」摊开：价差、来回费用、日均成交、卖单队列天数 ——
    只给一句「两侧挂单划算」用户无法判断该不该信。
    """
    if not raw:
        return dict(_EMPTY_ADVICE)
    verdict = str(raw.get("verdict") or "")
    metrics = [
        {"label": "价差（卖−买）", "value": _pct(raw.get("spreadPct"))},
        {"label": "来回费用（买+卖+税）", "value": _pct(raw.get("roundTripFeePct"))},
        {"label": "近 7 天日均成交", "value": _qty_text(raw.get("dayVolume"))},
        {"label": "卖单队列", "value": _order_queue_text(raw.get("orderVolume"), raw.get("turnDays"))},
    ]
    pct_90 = _as_float(raw.get("percentile_90d") if "percentile_90d" in raw else raw.get("percentile90d"))
    net_sp = _as_float(raw.get("net_spread_pct") if "net_spread_pct" in raw else raw.get("netSpreadPct"))
    safe_vol = _as_float(raw.get("safe_daily_volume") if "safe_daily_volume" in raw else raw.get("safeDailyVolume"))
    if pct_90 is not None:
        metrics.append({"label": "90 日价格分位", "value": f"{pct_90:.1f}%"})
    if net_sp is not None:
        metrics.append({"label": "净价差（扣费后）", "value": _pct(net_sp)})
    if safe_vol is not None:
        metrics.append({"label": "安全日承接量", "value": _qty_text(safe_vol)})
    return {
        "verdict": verdict,
        "title": _ADVICE_TITLES.get(verdict, "—"),
        "token": _ADVICE_TOKENS.get(verdict, "TEXT_SECONDARY"),
        "buyAdvice": str(raw.get("buyAdvice") or ""),
        "sellAdvice": str(raw.get("sellAdvice") or ""),
        "reasons": [str(r) for r in (raw.get("reasons") or [])],
        "caliber": str(raw.get("caliber") or ""),
        "metrics": metrics,
        "buyPrice": _as_float(raw.get("buyPrice")),
        "sellPrice": _as_float(raw.get("sellPrice")),
        "percentile90dText": f"{pct_90:.1f}%" if pct_90 is not None else _DASH,
        "netSpreadPctText": _pct(net_sp),
        "safeDailyVolumeText": _qty_text(safe_vol),
    }


def _order_queue_text(order_volume: Any, turn_days: Any) -> str:
    """卖单队列：`2,705 件 ≈ 89.3 天` —— 挂单量除以日均成交量就是「要排队几天」。"""
    vol = _as_float(order_volume)
    days = _as_float(turn_days)
    if vol is None:
        return _DASH
    if days is None:
        return f"{_int_text(vol)} 件"
    return f"{_int_text(vol)} 件 ≈ {days:,.1f} 天"


def _detail_note(raw: list[dict]) -> str:
    """抽屉状态行：行数 + 最深层级 + 口径标签（计划 §4.1 的「带口径标签」）。"""
    if not raw:
        return "没有可下钻的制造链 —— 该物品不是任何蓝图的材料/产物（或本地蓝图库为空）"
    sources = "、".join(sorted({_source_text(row.get("source")) for row in raw}))
    depth = max(int(_as_float(row.get("level")) or 0) for row in raw)
    return f"{len(raw)} 行 · 最深 {depth} 级 · 口径：{sources}"
