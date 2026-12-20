"""市场大盘 bridge —— QML 与「指数 / 异动 / BOM 传导链」三个服务之间的唯一通道。

完整说明见 docs/dev/module-notes.md 的 ui_qml/bridge/market_pulse_bridge.py 一节。
"""

from __future__ import annotations

import json
import math
import os
import time
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Property, QObject, QThread, Signal, Slot
from PySide6.QtGui import QGuiApplication

from core.constants import TRADE_HUB_IDS
from core.logger import log
from core.paths import data_dir

__all__ = ["ChainRefreshWorker", "IndexRefreshWorker", "MarketPulseBridge"]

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


# ═══════════════════════════════════════════════════════════
#  后端取值函数（测试 monkeypatch 这三个就换掉整个后端）
# ═══════════════════════════════════════════════════════════


def _index_service() -> Any:
    """惰性取 `services.market_index_service`（测试里换成替身模块/命名空间）。"""
    from services import market_index_service

    return market_index_service


def _movers_service() -> Any:
    """惰性取 `services.market_movers_service`。"""
    from services import market_movers_service

    return market_movers_service


def _chain_service() -> Any:
    """惰性取 `services.market_chain_service`。"""
    from services import market_chain_service

    return market_chain_service


def _advice_service() -> Any:
    """惰性取 `services.market_advice_service`（挂单/卖单建议）。"""
    from services import market_advice_service

    return market_advice_service


def _watchlist_service() -> Any:
    """惰性取 `services.watchlist_manager`（行右键「加入关注列表」）。"""
    from services import watchlist_manager

    return watchlist_manager


def _blueprint_repo() -> Any:
    """惰性取蓝图仓储 —— 只用来回答「这一行是不是产物」。

    异动榜/成员表里两类都有：产物（有制造蓝图）和原料（矿物、月矿……没有）。
    加入制造列表要的正是**产物 id**，所以先问一次 `get_blueprint_for_product`：
    返回 `None` 就是服务侧没有这张制造蓝图，此时如实告诉用户，
    而不是插一条永远开不了工的计划。
    """
    from core.container import get_container

    return get_container().blueprint_repo


def _lp_store_service() -> Any:
    """惰性取 `services.importers.getlpstore`（LP 商店导入与兑换率）。"""
    from services.importers import getlpstore

    return getlpstore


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
#  就地查询（后端暂时没有的接口，见各自 docstring）
# ═══════════════════════════════════════════════════════════


def _hub_snapshot_rows() -> list[dict]:
    """各贸易中心「快照天数 / 最后日期」。"""
    from services.market_pulse_service import get_hub_snapshot_rows

    return get_hub_snapshot_rows(_HUB_MIN_DAYS)


def _turnover_series(region_id: int, days: int = _TURNOVER_DAYS) -> list[dict]:
    """近 `days` 天的日成交额（Σ 成交均价 × 成交量）。"""
    from services.market_pulse_service import get_turnover_series

    return get_turnover_series(region_id, days)


# ═══════════════════════════════════════════════════════════
#  行操作（右键「加入制造列表」）
# ═══════════════════════════════════════════════════════════

#: 「加入制造列表」的默认生产参数：右键菜单没有参数对话框，给一套能开局的最小值
#: （1 批 × 1 并行、ME/TE 0、人物留空）。要调参数去制造页改那一条计划。
_PLAN_DEFAULTS: dict[str, Any] = {"runs": 1, "parallels": 1, "me": 0, "te": 0, "fac": "", "char": ""}

#: 本页只做 Jita（见 `_region_id()`），计划的市场口径跟着它。
_PLAN_HUB = "Jita"


def _add_to_plan(type_id: int, name: str) -> None:
    """把一个**产物**写进制造计划 —— 复用全物品/可制造窗口那条唯一的落库路径。

    `insert_plan_from_score`（先例 `manufacturable_items_bridge.addToPlan`）内部就是
    `services.plan_service.insert_plan` + `inventory_manager` 取默认材料机库/星系，
    所以这里不抄第二份 INSERT：大盘页没有评分缓存、也没有参数对话框，
    评分给空字典、参数给 `_PLAN_DEFAULTS` 即可。

    **不做**「是不是产物」的判定：那是调用方（`MarketPulseBridge.addToPlan`）先查
    蓝图仓储的事 —— 失败原因要能在状态栏里说清，不是在这里静默 return。
    """
    from ui_qml.bridge.all_items_bridge import insert_plan_from_score

    insert_plan_from_score(type_id, name, {}, dict(_PLAN_DEFAULTS), {"hub": _PLAN_HUB})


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


def _settings_path() -> str:
    """大盘页自己的设置文件（引导是否已读、折线粒度）。"""
    return os.path.join(data_dir(), "market_monitor_settings.json")


def _cache_path(region_id: int) -> str:
    """整页数据的磁盘缓存文件（按区域分开）—— **大盘的默认数据源**。

    用户口径（2026-10-17）：「数据不要求实时性，只是看大盘趋势」→ 24h 内打开直接显示、
    不再后台重算；缺失/超期才拉一次新数据。
    """
    return os.path.join(data_dir(), f"market_monitor_cache_{int(region_id)}.json")


def _read_json(path: str) -> dict:
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as handle:
            loaded = json.load(handle)
    except Exception:
        # 吞的是「读缓存/设置」这类失败（文件损坏、权限、半截写入）—— 退回默认值即可
        log.exception("读取 %s 失败，按默认值处理", os.path.basename(path))
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _atomic_write_json(path: str, payload: dict) -> None:
    """先写临时文件再 `os.replace` —— 半截写入会毁掉缓存/设置，用户下次启动直接报错。"""
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False)
    os.replace(tmp, path)


def _read_settings() -> dict:
    return _read_json(_settings_path())


def _write_settings(payload: dict) -> None:
    _atomic_write_json(_settings_path(), payload)


#: 磁盘缓存的保鲜期（秒）。用户口径：「数据不要求实时性，只是看大盘趋势」——24h 内打开
#: **直接显示缓存、不再自动重算**；超期/缺失才由页面 `refresh()` 拉一次新数据。
#: 「刷新指数」按钮永远 `force=True` 重算并重写缓存（见 `_on_index_refreshed`）。
_CACHE_MAX_AGE_S = 24 * 3600
_CACHE_SCHEMA_VERSION = 8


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


def _latest_data_day(region_id: int) -> str | None:
    """最新成交日（毫秒级 MAX(date)，**不做覆盖度校验**）—— 判断缓存有没有跨交易日。

    服务侧不可用/接口漂移时返回 `None`：此时只按 `_CACHE_MAX_AGE_S` 兜底，不因这个
    新鲜度检查失败而把整页缓存判死。
    """
    try:
        day = _index_service().latest_price_day(region_id)
        return None if day is None else str(day)
    except Exception:
        # 吞的是「后端服务未落地/接口漂移」（ModuleNotFoundError/AttributeError）——
        # 缓存新鲜度退化为 24h 时间窗，不影响页面本身
        log.exception("读取最新成交日失败（缓存新鲜度退回 24h 时间窗）")
        return None


def _current_sync_cache_generation() -> int:
    """读取 data_sync_service 的全局缓存代际号（服务尚未就绪时返回 0）。"""
    try:
        from services import data_sync_service

        getter = getattr(data_sync_service, "get_cache_generation", None)
        if callable(getter):
            return int(getter() or 0)
    except Exception:
        pass
    return 0


def _load_cached_payload(region_id: int) -> dict:
    """读本区域的 dashboard 缓存（缺失/超期/跨交易日/代际过期/损坏 → `{}`）。

    返回值带上 `_fetched_at`（缓存时间戳，供界面显示「数据时间」）；其余键与 worker
    payload 同构，可直接交给 `_apply_payload`。

    「同日重复打开」命中：缓存未超 24h **且**最新成交日与缓存记录的一致（`_anchor`）。
    一旦出现新成交日（哪怕尾部残缺日）或 `cache_generation` 变化，就返回空。
    """
    cached = _read_json(_cache_path(region_id))
    if int(cached.get("schema_version") or 0) != _CACHE_SCHEMA_VERSION:
        return {}
    current_gen = _current_sync_cache_generation()
    stored_gen = cached.get("cache_generation")
    if stored_gen is None:
        if current_gen > 0:
            return {}
    elif int(stored_gen or 0) != current_gen:
        return {}
    fetched = cached.get("fetched_at")
    if not isinstance(fetched, (int, float)):
        return {}
    if time.time() - float(fetched) > _CACHE_MAX_AGE_S:
        return {}
    payload = cached.get("payload")
    if not isinstance(payload, dict):
        return {}
    current_day = _latest_data_day(region_id)
    if current_day is not None and payload.get("_anchor") != current_day:
        return {}
    return {**payload, "_fetched_at": float(fetched)}


def _save_cached_payload(payload: dict, region_id: int) -> None:
    """存一份本区域的 dashboard 缓存（失败只记日志：缓存坏了不该影响页面）。"""
    try:
        _atomic_write_json(
            _cache_path(region_id),
            {
                "schema_version": _CACHE_SCHEMA_VERSION,
                "cache_generation": _current_sync_cache_generation(),
                "fetched_at": time.time(),
                "payload": payload,
            },
        )
    except Exception:
        log.exception("写大盘页缓存失败（下次打开仍要等重算）")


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


# ═══════════════════════════════════════════════════════════
#  后台线程
# ═══════════════════════════════════════════════════════════


class IndexRefreshWorker(QThread):
    """「刷新指数」后台线程 —— 重算 `market_index_daily` 物化表。

    为什么必须开线程：`refresh_index_daily` 要按日聚合 `price_history` 几十万行再写物化表
    （计划 §3 实测一次聚合约 30 万行），同步跑会把界面冻住整秒级。写法照
    `ui_qml/workers/trade_workers.py` 的 `CrossRegionRankWorker`：结果走信号回主线程，
    异常收敛成 `failed_signal` —— 让它逃逸到 `sys.excepthook` 会被报成「程序遇到意外错误」
    并让按钮永久卡在「重算中」（贸易页踩过这个坑）。
    """

    finished_signal = Signal(int)  # 写入的日指数行数
    chains_ready_signal = Signal(object)  # list[dict] refreshed dynamic chains
    failed_signal = Signal(str)

    def __init__(self, region_id: int, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._region_id = int(region_id)

    def run(self) -> None:
        try:
            written = _index_service().refresh_index_daily(self._region_id)
            try:
                chain_svc = _chain_service()
                refresh_chain = getattr(chain_svc, "refresh_chain_daily", None)
                if callable(refresh_chain):
                    refresh_chain(self._region_id)
                get_chains = getattr(chain_svc, "get_dynamic_chains", None)
                if callable(get_chains):
                    refreshed = get_chains(region_id=self._region_id)
                    if refreshed:
                        self.chains_ready_signal.emit(list(refreshed))
            except Exception:
                log.exception("重算产业链日线失败（忽略，不影响基础指数）")
            self.finished_signal.emit(int(written or 0))
        except Exception as ex:
            log.exception("重算市场指数失败")
            self.failed_signal.emit(str(ex))


class ChainRefreshWorker(QThread):
    """快速刷新产业链物化缓存（只跑 `refresh_chain_daily`，不触碰 74 万行 MER 5 指数重算）。"""

    chains_ready_signal = Signal(object)  # list[dict] refreshed dynamic chains
    barometer_ready_signal = Signal(object)  # dict refreshed barometer
    finished_signal = Signal()
    failed_signal = Signal(str)

    def __init__(
        self, region_id: int, barometer_days: int = DEFAULT_BAROMETER_DAYS, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._region_id = int(region_id)
        self._barometer_days = int(barometer_days)

    def run(self) -> None:
        try:
            chain_svc = _chain_service()
            refresh_chain = getattr(chain_svc, "refresh_chain_daily", None)
            if callable(refresh_chain):
                refresh_chain(self._region_id)
            get_chains = getattr(chain_svc, "get_dynamic_chains", None)
            if callable(get_chains):
                refreshed = get_chains(region_id=self._region_id)
                if refreshed:
                    self.chains_ready_signal.emit(list(refreshed))
            get_baro = getattr(chain_svc, "get_economic_barometer", None)
            if callable(get_baro):
                try:
                    baro = get_baro(region_id=self._region_id, days=self._barometer_days)
                except TypeError:
                    baro = get_baro(region_id=self._region_id)
                if baro:
                    self.barometer_ready_signal.emit(dict(baro))
            self.finished_signal.emit()
        except Exception as ex:
            log.exception("刷新产业链物化缓存失败")
            self.failed_signal.emit(str(ex))


class LpSyncWorker(QThread):
    """「同步公开 LP 表」后台线程（调用 `services.importers.getlpstore.sync_lp_store_offers`）。"""

    finished_signal = Signal(object)  # dict result from get_lp_exchange_rates / sync
    failed_signal = Signal(str)

    def __init__(self, region_id: int, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._region_id = int(region_id)

    def run(self) -> None:
        try:
            lp_svc = _lp_store_service()
            sync_fn = getattr(lp_svc, "sync_lp_store_offers", None)
            if not callable(sync_fn):
                raise RuntimeError("LP 同步服务尚未就绪（services.importers.getlpstore.sync_lp_store_offers）")
            sync_fn()
            rates_fn = getattr(lp_svc, "get_lp_exchange_rates", None)
            if callable(rates_fn):
                try:
                    rates = rates_fn(region_id=self._region_id, limit=0)
                except TypeError:
                    rates = rates_fn(region_id=self._region_id)
            else:
                rates = {}
            self.finished_signal.emit(dict(rates or {}))
        except Exception as ex:
            log.exception("同步 LP 商店数据失败")
            self.failed_signal.emit(str(ex))


class EverefSyncWorker(QThread):
    """EVE Ref 历史行情快速补齐后台线程。"""

    finished_signal = Signal(object)  # int or dict result
    failed_signal = Signal(str)

    def __init__(self, region_id: int, days: int = 90, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._region_id = int(region_id)
        self._days = max(1, int(days or 90))

    def run(self) -> None:
        try:
            from services.importers import everef_history

            sync_fn = getattr(everef_history, "sync_everef_history", None)
            if not callable(sync_fn):
                raise RuntimeError("EVE Ref 历史补齐服务尚未就绪（services.importers.everef_history）")
            result = sync_fn(region_ids=[self._region_id, 19000001], days=self._days)
            self.finished_signal.emit(result)
        except Exception as ex:
            log.exception("EVE Ref 历史同步失败")
            self.failed_signal.emit(str(ex))


#: 切页重读的 TTL（秒）：窗口内重复切到本页直接复用上次结果。
#: 为什么要有：整页读取实测约 11 秒（卡片 3.1s + 曲线/成员 7.0s + 异动 0.8s，真实库 116 万行），
#: 每次切页都重跑既浪费又让用户等；数据变化只可能来自「更新价格」或「刷新指数」，
#: 那两个入口都会 `force=True` 绕开它。
_REFRESH_TTL_S = 60.0


def _load_payload(region_id: int, barometer_days: int = DEFAULT_BAROMETER_DAYS) -> dict[str, Any]:
    """整页要用的本地数据，**一次读全**（在后台线程里跑，绝不碰网络）。

    每一块的失败都单独吞掉并记日志（与桥里原来的 `_safe` 同口径）：某个后端没落地时
    那一块退化成空，其余照常显示，而不是整页打不开。
    """

    def read(what: str, load: Callable[[], Any], default: Any) -> Any:
        try:
            return load()
        except Exception:
            log.exception("%s 失败", what)
            return default

    try:
        api = _index_service()
    except Exception:
        log.exception("大盘后端未落地，整页退化成空态")
        return {}

    # 卡片 + 序列**一次算完**：分别调 `get_index_cards` / `get_index_series` 会把同一套
    # 成分/权重/逐日累乘跑两遍（真实库实测合计约 13s）。`get_dashboard` 是它们的合并版，
    # 形状逐字段一致 —— 服务还没落地时退回分别调（并行开发期的过渡路径）。
    def _load_dashboard() -> tuple[list, list]:
        dashboard = read("读取指数卡片与序列", lambda: dict(api.get_dashboard(region_id)), {})
        if dashboard:
            return list(dashboard.get("cards") or []), list(dashboard.get("series") or [])
        return (
            list(read("读取指数卡片", lambda: api.get_index_cards(region_id), [])),
            list(read("读取指数序列", lambda: api.get_index_series(keys=None, region_id=region_id), [])),
        )

    # Batch 1 新服务（惰性调用，未落地或空库时优雅降级）
    def _opt_call(mod_fn: Callable[[], Any], attr: str, *args: Any, default: Any = None, **kwargs: Any) -> Any:
        try:
            mod = mod_fn()
            fn = getattr(mod, attr, None)
            if callable(fn):
                return fn(*args, **kwargs)
        except Exception:
            log.debug("可选接口 %s 暂不可用或失败", attr, exc_info=True)
        return default

    from concurrent.futures import ThreadPoolExecutor

    def _load_barometer() -> dict[str, Any]:
        # 后台始终按至少 365 天拉取原始序列，后续切换 90/180/365 及画像参数全走纯内存重算（0ms）
        fetch_days = max(365, int(barometer_days))
        res = _opt_call(_chain_service, "get_economic_barometer", region_id=region_id, days=fetch_days, default={})
        if not res:
            res = _opt_call(_chain_service, "get_economic_barometer", region_id=region_id, default={})
        return dict(res or {})

    def _load_lp() -> dict[str, Any]:
        # 一次性全量加载 LP 目录（limit=0），后续所有筛选/排序全在内存完成（<2ms）
        res = _opt_call(_lp_store_service, "get_lp_exchange_rates", region_id=region_id, limit=0, default={})
        if not res:
            res = _opt_call(_lp_store_service, "get_lp_exchange_rates", region_id=region_id, default={})
        return dict(res or {})

    def _load_filtered_movers() -> dict[str, Any]:
        res = _opt_call(_chain_service, "get_filtered_movers", region_id=region_id, default={})
        if not res:
            res = _opt_call(_movers_service, "get_filtered_movers", region_id=region_id, default={})
        return dict(res or {})

    def _run_with_db_cleanup(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        finally:
            try:
                from services.database_manager import get_db

                get_db().close_thread_connections()
            except Exception:
                pass

    with ThreadPoolExecutor(max_workers=5, thread_name_prefix="pulse-load") as pool:
        f_dash = pool.submit(_run_with_db_cleanup, _load_dashboard)
        f_chains = pool.submit(
            _run_with_db_cleanup, _opt_call, _chain_service, "get_dynamic_chains", region_id=region_id, default=[]
        )
        f_baro = pool.submit(_run_with_db_cleanup, _load_barometer)
        f_lp = pool.submit(_run_with_db_cleanup, _load_lp)
        f_macro = pool.submit(
            _run_with_db_cleanup, _opt_call, _chain_service, "get_macro_sector_matrix", region_id=region_id, default=[]
        )
        f_alerts = pool.submit(
            _run_with_db_cleanup, _opt_call, _chain_service, "get_affected_plan_alerts", region_id=region_id, default=[]
        )
        f_impacts = pool.submit(
            _run_with_db_cleanup, _opt_call, _chain_service, "get_plan_cost_impacts", region_id=region_id, default=[]
        )
        f_fmovers = pool.submit(_run_with_db_cleanup, _load_filtered_movers)
        f_breadth = pool.submit(_run_with_db_cleanup, read, "读取市场广度", lambda: api.get_breadth(region_id), {})
        f_turn = pool.submit(_run_with_db_cleanup, read, "读取日成交额序列", lambda: _turnover_series(region_id), [])
        f_movers = pool.submit(
            _run_with_db_cleanup,
            read,
            "读取市场异动榜",
            lambda: _movers_service().get_movers(
                days=_MOVER_DAYS, limit=_MOVER_LIMIT, region_id=region_id, qualified_only=False
            ),
            [],
        )
        f_status = pool.submit(_run_with_db_cleanup, read, "读取各中心快照天数", _hub_snapshot_rows, [])

        cards_raw, series_raw = f_dash.result()
        dynamic_chains = f_chains.result()
        barometer = f_baro.result()
        lp_rates = f_lp.result()
        macro_sectors = f_macro.result()
        affected_alerts = f_alerts.result()
        plan_cost_impacts = f_impacts.result()
        filtered_movers = f_fmovers.result()
        breadth_val = dict(f_breadth.result() or {})
        turnover_val = list(f_turn.result() or [])
        movers_val = list(f_movers.result() or [])
        status_val = list(f_status.result() or [])

    raw_macro_list = macro_sectors.get("sectors", []) if isinstance(macro_sectors, dict) else (macro_sectors or [])
    macro_sectors_clean = [s for s in list(raw_macro_list) if isinstance(s, dict)]

    return {
        "cards": cards_raw,
        "series": series_raw,
        "breadth": breadth_val,
        "turnover": turnover_val,
        "movers": movers_val,
        "status": status_val,
        "dynamic_chains": list(dynamic_chains or []),
        "barometer": dict(barometer or {}),
        "affected_alerts": list(affected_alerts or []),
        "plan_cost_impacts": list(plan_cost_impacts or []),
        "filtered_movers": dict(filtered_movers or {}),
        "lp_rates": dict(lp_rates or {}),
        "macro_sectors": macro_sectors_clean,
    }


class PulseLoadWorker(QThread):
    """整页数据后台读取（卡片/曲线/篮子成员/广度/成交额/异动/数据状态行）。

    为什么必须开线程：实测真实库下这几步合计约 11 秒，同步跑会让「切到市场监控」卡住
    整个主窗口。用户口径：「每次点市场监控这一页都会卡半天」「重算指数不应该阻塞主窗口，
    应该自己在后台算就行」。写法同 :class:`IndexRefreshWorker`：结果走信号回主线程。
    """

    loaded_signal = Signal(object)  # dict payload
    failed_signal = Signal(str)

    def __init__(
        self, region_id: int, barometer_days: int = DEFAULT_BAROMETER_DAYS, parent: QObject | None = None
    ) -> None:
        super().__init__(parent)
        self._region_id = int(region_id)
        self._barometer_days = int(barometer_days)

    def run(self) -> None:
        try:
            self.loaded_signal.emit(_load_payload(self._region_id, barometer_days=self._barometer_days))
        except Exception as ex:
            log.exception("读取大盘页数据失败")
            self.failed_signal.emit(str(ex))


class _CatalogSearchWorker(QThread):
    """后台检索产业链目录（防止点击产业链卡片时阻塞主线程 2-3s）。"""

    loaded_signal = Signal(int, object, list, int)  # (seq, cache_key, formatted_rows, cache_gen)

    def __init__(
        self,
        seq: int,
        chain_key: str,
        query: str,
        role: str,
        region_id: int,
        cache_gen: int,
        fallback_components: list[dict[str, Any]],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._seq = int(seq)
        self._chain_key = str(chain_key or "")
        self._query = str(query or "")
        self._role = str(role or "product")
        self._region_id = int(region_id)
        self._cache_gen = int(cache_gen)
        self._fallback_components = list(fallback_components)

    def run(self) -> None:
        try:
            raw_rows: list[dict[str, Any]] | None = None
            try:
                chain_svc = _chain_service()
                fn = getattr(chain_svc, "search_chain_catalog", None)
                if callable(fn) and self._chain_key:
                    try:
                        raw_rows = list(
                            fn(
                                self._chain_key,
                                query=self._query,
                                role=self._role,
                                region_id=self._region_id,
                            )
                            or []
                        )
                    except TypeError:
                        raw_rows = list(fn(self._chain_key, query=self._query, role=self._role) or [])
            except Exception:
                log.debug("search_chain_catalog 后台调用失败，退回内存过滤", exc_info=True)
                raw_rows = None

            if raw_rows is not None:
                formatted = [_format_catalog_row(item) for item in raw_rows]
            else:
                q_low = self._query.lower()
                filtered = [
                    c
                    for c in self._fallback_components
                    if (self._role in ("all", "") or str(c.get("role") or "") == self._role)
                    and (not q_low or q_low in str(c.get("name") or "").lower() or q_low == str(c.get("typeId") or ""))
                ]
                formatted = [_format_catalog_row(item) for item in filtered]

            cache_key = (self._chain_key, self._query, self._role, self._region_id)
            self.loaded_signal.emit(self._seq, cache_key, formatted, self._cache_gen)
        finally:
            try:
                from services.database_manager import get_db

                get_db().close_thread_connections()
            except Exception:
                pass


# ═══════════════════════════════════════════════════════════
#  桥
# ═══════════════════════════════════════════════════════════


class MarketPulseBridge(QObject):
    """市场大盘页的 QML 后端。

    三个信号按「哪一块变了」分开，QML 的绑定只重算受影响的部分：

      * `dataChanged`       卡片 / 主图 / 广度 / 成员表 / 异动榜 / 数据状态行；
      * `refreshStateChanged`  `busy` + `statusText`（重算指数的进度与结果）；
      * `detailChanged`      右侧抽屉（传导链）。
    """

    dataChanged = Signal()
    refreshStateChanged = Signal()
    detailChanged = Signal()
    guideChanged = Signal()
    #: 只给 chartHeight 用：拖高度不该让整页数据绑定（卡片/成员表/异动）跟着重算
    chartChanged = Signal()
    #: Batch 2: 视图切换、LP 状态、AI 解读请求
    viewChanged = Signal()
    lpChanged = Signal()
    watchlistChanged = Signal()
    barometerChanged = Signal()
    busyChanged = Signal()
    aiAskRequested = Signal(str, str)
    klineRefLinesChanged = Signal()
    detailRefLinesChanged = Signal()
    favoriteLpCorpsChanged = Signal()
    lpFavOnlyChanged = Signal()
    aiAlertsChanged = Signal()
    _syncEventArrived = Signal(object, int)

    def __init__(self, shell: object | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._shell = shell
        if shell is not None:
            try:
                shell._market_pulse_bridge = self  # type: ignore[attr-defined]
            except Exception:
                pass
        self._sync_subscribed = False
        self._kline_ref_lines: list[dict[str, Any]] = []
        self._detail_ref_lines: list[dict[str, Any]] = []
        self._lp_sort_by: str = "isk_per_lp"
        self._favorite_lp_corps: list[str] = self._load_favorite_lp_corps()
        self._lp_fav_only: bool = False
        self._ai_alert_triggers: list[dict[str, Any]] = []
        self._ai_alert_summary: str = ""
        try:
            from PySide6.QtCore import Qt

            from services import data_sync_service

            self._syncEventArrived.connect(self._apply_sync_event, Qt.ConnectionType.QueuedConnection)
            sub_fn = getattr(data_sync_service, "subscribe_sync_event", None)
            if callable(sub_fn):
                sub_fn(self._on_sync_event)
                self._sync_subscribed = True
        except Exception:
            pass

        self._cards: list[dict] = []
        self._series: list[dict] = []
        self._ma7: list[dict] = []
        self._x_labels: list[str] = []
        self._members_by_key: dict[str, list[dict]] = {}
        self._selected_key = ""
        self._show_ma7 = False
        self._breadth: dict = {}
        self._turnover: list[dict] = []
        self._members: list[dict] = []
        self._members_note = ""
        self._qualified: list[dict] = []
        self._market: list[dict] = []
        self._movers_note = ""
        self._status_rows: list[dict] = []
        self._status_hint = ""
        self._diagnosis: list[dict] = []
        #: 首次使用引导：说明「这一页能回答什么问题」。
        #: **落盘**（用户口径：「这个初始提示每次开启都会显示」）—— 点过「知道了」就不再弹。
        self._guide_visible = not bool(_read_settings().get("guide_dismissed"))

        #: Batch 2 视图与产业链/晴雨表/LP/预警/高流动性异动状态
        self._active_view = "chains"
        self._chart_mode = "overview"
        self._show_scissors_overlay = False
        self._dynamic_chains_raw: list[dict] = []
        self._dynamic_chains: list[dict] = []
        self._selected_chain_key = ""
        self._chain_chart_series: list[dict] = []
        self._chain_x_labels: list[str] = []
        self._chain_volume_bars: list[float] = []
        self._chain_daily_bars: list[float] = []
        self._chain_components: list[dict] = []
        self._chain_top_movers: list[dict] = []
        self._chain_catalog_rows: list[dict] = []
        self._chain_catalog_query = ""
        self._chain_catalog_role = "product"
        self._kline_data: dict[str, Any] = {
            "type_id": 0,
            "name": "",
            "priceText": _DASH,
            "chg1dText": _DASH,
            "dates": [],
            "candles": [],
            "intraday": [],
            "refLines": [],
        }
        self._barometer_days = DEFAULT_BAROMETER_DAYS
        self._sp_remap_mode = "optimal"
        self._sp_implant_bonus = 5
        self._sp_biology_level = 5
        self._sp_tier = "50m_80m"
        self._sp_monthly_plex = 500.0
        self._tax_accounting = 5
        self._tax_broker = 5
        self._barometer: dict[str, Any] = dict(_EMPTY_BAROMETER)
        self._lp_rates: dict[str, Any] = {"synced": False, "updated_at": "", "rows": []}
        self._lp_factions: list[Any] = []
        self._lp_corps: list[dict[str, Any]] = []
        self._lp_full_rows: list[dict[str, Any]] = []
        self._lp_full_factions: list[str] = []
        self._lp_full_corps: list[dict[str, Any]] = []
        self._lp_updated_at: str = ""
        self._lp_synced: bool = False
        self._raw_barometer_cache: dict[str, Any] = {}
        self._cache_generation: int = 0
        self._kline_cache: dict[tuple[int, int, int], dict[str, Any]] = {}
        self._catalog_search_cache: dict[tuple[str, str, str, int], list[dict[str, Any]]] = {}
        self._catalog_search_seq: int = 0
        self._catalog_worker: _CatalogSearchWorker | None = None
        self._brain_chart_series_raw: dict[str, list[float]] = {
            "tube": [],
            "monthly_gross": [],
            "monthly_net": [],
        }
        self._brain_chart_mode: str = "tube"  # "tube" | "monthly_gross" | "monthly_net"
        self._sp_char_count: int = 1
        self._sp_holdings: dict[str, Any] = self._load_sp_holdings_disk()
        self._lp_selected_faction = ""
        self._lp_selected_corp_id = 0
        self._lp_min_daily_isk = 0.0
        self._lp_price_mode = "sell"
        self._lp_search_query = ""
        self._lp_offer_type = "all"
        self._lp_sync_busy = False
        self._lp_auto_tried = False
        self._auto_chain_refreshed = False
        self._lp_worker: LpSyncWorker | None = None
        self._everef_busy = False
        self._everef_worker: EverefSyncWorker | None = None
        self._chain_busy = False
        self._chain_worker: ChainRefreshWorker | None = None
        self._filtered_movers: dict[str, list[dict]] = {
            "gainers": [],
            "losers": [],
            "spread_expanders": [],
            "pullback_materials": [],
            "volume_spikes": [],
            "net_spread_ops": [],
        }
        self._affected_alerts: list[dict] = []
        self._plan_cost_impacts: list[dict[str, Any]] = []
        self._macro_sectors: list[dict] = []
        self._watched_ids: list[int] | None = None

        #: 量价/广度那三行（`refresh` 之前 QML 就会绑定它们，必须先有初值 ——
        #: 绑定里读不存在的属性是**静默失败**，只会让那一格空着）
        self._turnover_text = "成交额 —"
        self._adv_decl_text = "涨跌家数 —"
        self._divergence_text = ""
        self._divergence_token = ""

        self._status_text = "正在读取本地数据…"
        self._busy = False
        self._worker: QThread | None = None
        #: 整页数据是否正在后台读（`refresh()` 的并发闸门）
        self._loading = False
        #: 上次读完的时间（`time.monotonic()`）——`_REFRESH_TTL_S` 内的切页直接复用
        self._loaded_at = 0.0
        self._load_worker: PulseLoadWorker | None = None
        #: 折线图时间粒度（下标进 `RANGE_OPTIONS`）+ 原始 180 天点位。
        #: 粒度也落盘：上次看的是近 30 天，下次打开还是近 30 天
        self._range_index = _clamp_range_index(_read_settings().get("range_index"))
        self._range_days = RANGE_OPTIONS[self._range_index]
        self._series_raw: list[dict] = []
        #: 当前显示窗口的完整日期（与 _series 的点一一对应；明细条要报「哪一天」）
        self._series_dates: list[str] = []
        self._base_note = ""

        # 持久化缓存 = **默认数据源**（用户口径 2026-10-17：「数据不要求实时性，只是看大盘趋势」）：
        # 24h 内直接显示上次结果、**不再**后台自动重算；缺失/超期才由页面 onCompleted 的
        # `refresh()` 拉一次（`_loaded_at` 保证同一页面不重复触发；「刷新指数」按钮走 force）。
        cached = _load_cached_payload(self._region_id())
        if cached:
            self._apply_payload(cached, fetched_at=cached.get("_fetched_at"), persist=False)

        self._detail_open = False
        self._detail_title = ""
        self._detail_type_id = 0
        self._detail_status = ""
        self._detail_rows: list[dict] = []
        self._advice: dict = dict(_EMPTY_ADVICE)

        #: 抽屉顶部的物品走势（点成员/异动行时读 price_history，单 type ≤180 行）
        self._item_raw: list[tuple[Any, ...]] = []
        self._item_history: list[dict] = []
        self._item_volume: list[dict] = []
        self._item_labels: list[str] = []
        self._item_note = ""
        self._item_name = ""
        self._item_price_band: list[dict] = []
        self._item_volume_bars: list[float] = []
        self._item_ref_lines: list[dict] = []
        self._item_candles: list[dict] = []
        self._item_range_index = _clamp_item_range_index(_read_settings().get("item_range_index"))

        #: 主图高度（px）：0 = 还没拖过，由页面按视口算默认值
        self._chart_height = _clamp_chart_height(_read_settings().get("chart_height"))

    # ── 指数卡 / 主图 ────────────────────────────────────────

    cards = Property(list, lambda self: self._cards, notify=dataChanged)
    xLabels = Property(list, lambda self: self._x_labels, notify=dataChanged)
    series = Property(list, lambda self: self._series, notify=dataChanged)
    ma7Series = Property(list, lambda self: self._ma7, notify=dataChanged)
    #: 真正喂给 FLineChart 的那组线：开了「7 日均线」就给平滑序列。
    #: 两者**不同时画**：同一指数的原线与均线同色，五条叠成十条只会糊成一团。
    displaySeries = Property(list, lambda self: self._ma7 if self._show_ma7 else self._series, notify=dataChanged)
    showMa7 = Property(bool, lambda self: self._show_ma7, notify=dataChanged)
    selectedKey = Property(str, lambda self: self._selected_key, notify=dataChanged)

    #: 折线图时间粒度：`rangeLabels` 给 QML 画按钮，`rangeIndex` 是当前选项
    rangeLabels = Property(list, lambda self: list(RANGE_LABELS), notify=dataChanged)
    rangeIndex = Property(int, lambda self: self._range_index, notify=dataChanged)
    #: 图上要写出来的基期说明（「基期 2026-03-04 = 100 · 当前显示最近 180 个交易日」）
    baseNote = Property(str, lambda self: self._base_note, notify=dataChanged)
    #: 主图高度（px）：0 = 没拖过，页面按视口算默认；拖动松手后落盘，下次打开沿用
    chartHeight = Property(int, lambda self: self._chart_height, notify=chartChanged)

    @Slot(str)
    def selectIndex(self, key: str) -> None:
        """点指数卡：选中它（成员表跟着切）；再点一次取消。"""
        key = str(key)
        self._selected_key = "" if key == self._selected_key else key
        for card in self._cards:
            card["selected"] = card["key"] == self._selected_key
        self._sync_members()
        self._sync_divergence()
        self.dataChanged.emit()

    @Slot(bool)
    def setShowMa7(self, checked: bool) -> None:
        """7 日均线开关（序列由桥给，见 `displaySeries`）。"""
        if bool(checked) != self._show_ma7:
            self._show_ma7 = bool(checked)
            self.dataChanged.emit()

    # ── 量价 / 广度 ─────────────────────────────────────────

    turnoverText = Property(str, lambda self: self._turnover_text, notify=dataChanged)
    advDeclText = Property(str, lambda self: self._adv_decl_text, notify=dataChanged)
    divergenceText = Property(str, lambda self: self._divergence_text, notify=dataChanged)
    divergenceToken = Property(str, lambda self: self._divergence_token, notify=dataChanged)

    # ── 篮子成员表 ──────────────────────────────────────────

    members = Property(list, lambda self: self._members, notify=dataChanged)
    membersNote = Property(str, lambda self: self._members_note, notify=dataChanged)

    # ── 异动榜（两区）──────────────────────────────────────

    qualifiedMovers = Property(list, lambda self: self._qualified, notify=dataChanged)
    marketMovers = Property(list, lambda self: self._market, notify=dataChanged)
    moversNote = Property(str, lambda self: self._movers_note, notify=dataChanged)

    # ── 数据状态行 ──────────────────────────────────────────

    statusRows = Property(list, lambda self: self._status_rows, notify=dataChanged)
    statusHint = Property(str, lambda self: self._status_hint, notify=dataChanged)

    # ── 市场诊断与首次引导 ──────────────────────────────────

    #: `[{text, token}]` —— 规则从指数/广度推出来的结论（**不是预测**，也不构成投资建议）
    diagnosis = Property(list, lambda self: self._diagnosis, notify=dataChanged)

    #: 这一页能回答什么、怎么用（3 步）。关掉只影响本次会话
    guideVisible = Property(bool, lambda self: self._guide_visible, notify=guideChanged)
    guideText = Property(str, lambda self: _GUIDE_TEXT, notify=guideChanged)

    # ── 刷新状态 ────────────────────────────────────────────

    busy = Property(bool, lambda self: self._busy, notify=refreshStateChanged)
    statusText = Property(str, lambda self: self._status_text, notify=refreshStateChanged)

    # ── 右侧抽屉（BOM 传导链）──────────────────────────────

    detailOpen = Property(bool, lambda self: self._detail_open, notify=detailChanged)
    detailTitle = Property(str, lambda self: self._detail_title, notify=detailChanged)
    detailTypeId = Property(int, lambda self: self._detail_type_id, notify=detailChanged)
    detailStatus = Property(str, lambda self: self._detail_status, notify=detailChanged)
    detailRows = Property(list, lambda self: self._detail_rows, notify=detailChanged)

    #: 挂单/卖单建议（点异动行时装配；空 dict = 还没点或读失败）：
    #: `{verdict, title, token, buyAdvice, sellAdvice, reasons, caliber, metrics}`
    advice = Property(dict, lambda self: self._advice, notify=detailChanged)

    #: 抽屉顶部的物品走势（点成员/异动行时装配）：成交均价与成交量是两条独立序列
    #: （FLineChart 只有一根 y 轴，价格与成交量量级差几个数量级，叠在一起就看不见了）
    itemHistory = Property(list, lambda self: self._item_history, notify=detailChanged)
    itemVolume = Property(list, lambda self: self._item_volume, notify=detailChanged)
    itemHistoryLabels = Property(list, lambda self: self._item_labels, notify=detailChanged)
    itemHistoryNote = Property(str, lambda self: self._item_note, notify=detailChanged)
    itemHistoryRangeLabels = Property(list, lambda self: list(ITEM_RANGE_LABELS), notify=detailChanged)
    itemHistoryRangeIndex = Property(int, lambda self: self._item_range_index, notify=detailChanged)
    itemPriceBand = Property(list, lambda self: self._item_price_band, notify=detailChanged)
    itemVolumeBars = Property(list, lambda self: self._item_volume_bars, notify=detailChanged)
    itemRefLines = Property(list, lambda self: self._item_ref_lines, notify=detailChanged)
    itemCandles = Property(list, lambda self: self._item_candles, notify=detailChanged)

    # ── Batch 2: 产业链大盘 / LP 与脑浆 / AI 解读 ────────────

    activeView = Property(str, lambda self: self._active_view, notify=viewChanged)
    chartMode = Property(str, lambda self: self._chart_mode, notify=chartChanged)
    showScissorsOverlay = Property(bool, lambda self: self._show_scissors_overlay, notify=chartChanged)
    dynamicChains = Property(list, lambda self: self._dynamic_chains, notify=dataChanged)
    selectedChainKey = Property(str, lambda self: self._selected_chain_key, notify=dataChanged)
    chainChartSeries = Property(list, lambda self: self._chain_chart_series, notify=dataChanged)
    chainXLabels = Property(list, lambda self: self._chain_x_labels, notify=dataChanged)
    chainVolumeBars = Property(list, lambda self: self._chain_volume_bars, notify=dataChanged)
    chainDailyBars = Property(list, lambda self: self._chain_daily_bars, notify=dataChanged)
    chainComponents = Property(list, lambda self: self._chain_components, notify=dataChanged)
    chainTopMovers = Property(list, lambda self: self._chain_top_movers, notify=dataChanged)
    chainCatalogRows = Property(list, lambda self: self._chain_catalog_rows, notify=dataChanged)
    chainCatalogQuery = Property(str, lambda self: self._chain_catalog_query, notify=dataChanged)
    chainCatalogRole = Property(str, lambda self: self._chain_catalog_role, notify=dataChanged)
    klineData = Property(dict, lambda self: self._kline_data, notify=chartChanged)
    chainBusy = Property(bool, lambda self: self._chain_busy, notify=refreshStateChanged)
    everefBusy = Property(bool, lambda self: self._everef_busy, notify=busyChanged)
    taxAccountingLevel = Property(int, lambda self: self._tax_accounting, notify=barometerChanged)
    taxBrokerLevel = Property(int, lambda self: self._tax_broker, notify=barometerChanged)
    effectiveSalesTaxText = Property(
        str, lambda self: f"{_calc_sales_tax_pct(self._tax_accounting):.3f}%", notify=barometerChanged
    )
    barometerDays = Property(int, lambda self: self._barometer_days, notify=barometerChanged)
    spRemapMode = Property(str, lambda self: self._sp_remap_mode, notify=barometerChanged)
    spImplantBonus = Property(int, lambda self: self._sp_implant_bonus, notify=barometerChanged)
    spBiologyLevel = Property(int, lambda self: self._sp_biology_level, notify=barometerChanged)
    spTier = Property(str, lambda self: self._sp_tier, notify=barometerChanged)
    spMonthlyPlex = Property(float, lambda self: self._sp_monthly_plex, notify=barometerChanged)
    barometer = Property(dict, lambda self: self._barometer, notify=barometerChanged)
    lpRates = Property(dict, lambda self: self._lp_rates, notify=lpChanged)
    lpSyncBusy = Property(bool, lambda self: self._lp_sync_busy, notify=lpChanged)
    lpFactions = Property(list, lambda self: self._lp_factions, notify=lpChanged)
    lpCorps = Property("QVariantList", lambda self: list(self._lp_corps), notify=lpChanged)  # type: ignore[arg-type]
    lpRows = Property(list, lambda self: list(self._lp_rates.get("rows") or []), notify=lpChanged)
    lpSelectedFaction = Property(str, lambda self: self._lp_selected_faction, notify=lpChanged)
    lpSelectedCorpId = Property(int, lambda self: self._lp_selected_corp_id, notify=lpChanged)
    lpMinDailyIsk = Property(float, lambda self: self._lp_min_daily_isk, notify=lpChanged)
    lpPriceMode = Property(str, lambda self: self._lp_price_mode, notify=lpChanged)
    lpSearchQuery = Property(str, lambda self: self._lp_search_query, notify=lpChanged)
    lpOfferType = Property(str, lambda self: self._lp_offer_type, notify=lpChanged)
    filteredMovers = Property(dict, lambda self: self._filtered_movers, notify=dataChanged)
    affectedAlerts = Property(list, lambda self: self._affected_alerts, notify=dataChanged)
    planCostImpacts = Property("QVariantList", lambda self: list(self._plan_cost_impacts), notify=dataChanged)  # type: ignore[arg-type]
    macroSectors = Property(list, lambda self: self._macro_sectors, notify=dataChanged)
    klineRefLines = Property("QVariantList", lambda self: list(self._kline_ref_lines), notify=klineRefLinesChanged)  # type: ignore[arg-type]
    detailRefLines = Property("QVariantList", lambda self: list(self._detail_ref_lines), notify=detailRefLinesChanged)  # type: ignore[arg-type]
    lpSortBy = Property(str, lambda self: self._lp_sort_by, notify=lpChanged)
    favoriteLpCorps = Property(
        "QVariantList", lambda self: list(self._favorite_lp_corps), notify=favoriteLpCorpsChanged
    )  # type: ignore[arg-type]
    lpFavOnly = Property(bool, lambda self: bool(self._lp_fav_only), notify=lpFavOnlyChanged)
    aiAlertCount = Property(int, lambda self: len(self._ai_alert_triggers), notify=aiAlertsChanged)
    aiAlertSummary = Property(str, lambda self: str(self._ai_alert_summary), notify=aiAlertsChanged)
    aiAlertTriggers = Property("QVariantList", lambda self: list(self._ai_alert_triggers), notify=aiAlertsChanged)  # type: ignore[arg-type]

    @Property("QVariantList", notify=watchlistChanged)  # type: ignore[arg-type]
    def watchedIds(self) -> list[int]:
        if self._watched_ids is None:
            self._refresh_watched_ids(emit=False)
        return list(self._watched_ids or [])

    def _refresh_watched_ids(self, *, emit: bool = True) -> None:
        ids: list[int] = []
        try:
            wm = _watchlist_service()
            get_fn = getattr(wm, "get_watchlist", None)
            if callable(get_fn):
                rows = list(get_fn() or [])
                for row in rows:
                    if isinstance(row, dict):
                        tid = int(_as_float(row.get("type_id") or row.get("typeId")) or 0)
                    else:
                        tid = int(_as_float(getattr(row, "type_id", None)) or 0)
                    if tid > 0:
                        ids.append(tid)
        except Exception:
            log.debug("读取关注列表 ID 失败", exc_info=True)
        self._watched_ids = ids
        if emit:
            self.watchlistChanged.emit()

    @Property("QVariantMap", notify=chartChanged)  # type: ignore[arg-type]
    def focusItemHeader(self) -> dict[str, Any]:
        kd = self._kline_data or {}
        tid = int(_as_float(kd.get("type_id") or kd.get("typeId")) or 0)
        comp = next((c for c in self._chain_components if int(c.get("typeId") or 0) == tid), None)
        if comp is None:
            comp = next((c for c in self._chain_catalog_rows if int(c.get("typeId") or 0) == tid), None)
        candles = list(kd.get("candles") or [])
        chg7_val: float | None = None
        if len(candles) >= 8:
            c_now = _as_float(candles[-1].get("close"))
            c_prev = _as_float(candles[-8].get("close"))
            if c_now is not None and c_prev is not None and c_prev > 0:
                chg7_val = (c_now / c_prev - 1.0) * 100.0
        turnover_val = _as_float(candles[-1].get("turnover")) if candles else None
        return {
            "typeId": tid,
            "name": str(kd.get("name") or (comp.get("name") if comp else "") or ""),
            "priceText": str(kd.get("priceText") or (comp.get("priceText") if comp else _DASH) or _DASH),
            "chg1Text": str(kd.get("chg1dText") or (comp.get("chg1dText") if comp else _DASH) or _DASH),
            "chg1Token": str(kd.get("chg1dToken") or (comp.get("chg1dToken") if comp else "TEXT_SECONDARY")),
            "chg7Text": str(comp.get("chg7dText")) if comp else _pct(chg7_val),
            "chg7Token": str(comp.get("chg7dToken")) if comp else _chg_token(chg7_val),
            "turnoverText": str(comp.get("dailyIskText")) if comp else _isk_compact(turnover_val),
        }

    @Slot(bool)
    def setShowScissorsOverlay(self, show: bool) -> None:
        val = bool(show)
        if val != self._show_scissors_overlay:
            self._show_scissors_overlay = val
            self.chartChanged.emit()

    @Slot(str)
    def setActiveView(self, view: str) -> None:
        """切换顶层视图：'chains' | 'lp_brain' | 'mer'（兼容任意扩展页 key）。"""
        target = str(view or "").strip()
        if target not in ("chains", "lp_brain", "lp_store", "macro", "mer", "ai_brief") or target == self._active_view:
            return
        self._active_view = target
        self.viewChanged.emit()
        if (
            target in ("lp_brain", "lp_store")
            and not self._lp_rates.get("synced")
            and not self._lp_sync_busy
            and not self._lp_auto_tried
        ):
            self._lp_auto_tried = True
            self.syncLpStore()

    @Slot(str)
    def setChartMode(self, mode: str) -> None:
        """切换主图模式：'overview' | 'kline'（'daily_bars' / 'spread' 作为 'overview' 别名保留）。"""
        raw = str(mode or "").strip()
        if raw == "spread":
            self._show_scissors_overlay = True
            target = "overview"
        elif raw == "daily_bars":
            target = "overview"
        elif raw in ("overview", "kline"):
            target = raw
        else:
            return
        changed = target != self._chart_mode
        self._chart_mode = target
        if target == "kline" and not (self._kline_data.get("candles") or []):
            first_prod = next(
                (c for c in self._chain_components if c.get("role") == "product" and int(c.get("typeId") or 0) > 0),
                self._chain_components[0] if self._chain_components else None,
            )
            if first_prod and int(first_prod.get("typeId") or 0) > 0:
                self.selectKlineItem(int(first_prod["typeId"]))
                return
        if changed or raw == "spread":
            self.chartChanged.emit()

    def _reload_barometer_sync(self) -> None:
        sales_tax_pct = _calc_sales_tax_pct(self._tax_accounting)
        # 优先纯内存重算（零 SQLite 查库，<1ms，彻底消除点击属性/脑插/生物学卡死）
        if self._raw_barometer_cache:
            try:
                chain_svc = _chain_service()
                recompute_fn = getattr(chain_svc, "recompute_economic_barometer_in_memory", None)
                if callable(recompute_fn):
                    recomputed = recompute_fn(
                        self._raw_barometer_cache,
                        days=self._barometer_days,
                        remap_mode=self._sp_remap_mode,
                        implant_bonus=self._sp_implant_bonus,
                        biology_level=self._sp_biology_level,
                        sp_tier=self._sp_tier,
                        sales_tax_pct=sales_tax_pct,
                        monthly_plex=self._sp_monthly_plex,
                    )
                    if isinstance(recomputed, dict) and recomputed:
                        self._apply_barometer(recomputed, update_cache=False)
                        self.barometerChanged.emit()
                        return
            except Exception:
                log.debug("纯内存重算经济晴雨表回退到查库", exc_info=True)

        raw: dict[str, Any] = {}
        try:
            chain_svc = _chain_service()
            fn = getattr(chain_svc, "get_economic_barometer", None)
            if callable(fn):
                try:
                    raw = dict(
                        fn(
                            region_id=self._region_id(),
                            days=max(365, self._barometer_days),
                            remap_mode=self._sp_remap_mode,
                            implant_bonus=self._sp_implant_bonus,
                            biology_level=self._sp_biology_level,
                            sp_tier=self._sp_tier,
                            sales_tax_pct=sales_tax_pct,
                            monthly_plex=self._sp_monthly_plex,
                        )
                        or {}
                    )
                except TypeError:
                    try:
                        raw = dict(fn(region_id=self._region_id(), days=self._barometer_days) or {})
                    except TypeError:
                        raw = dict(fn(region_id=self._region_id()) or {})
        except Exception:
            log.exception("刷新经济晴雨表失败 days=%s", self._barometer_days)
            raw = {}
        self._apply_barometer(raw, update_cache=True)
        self.barometerChanged.emit()

    @Slot(int, int)
    def setTaxSkills(self, accounting: int, broker: int) -> None:
        """设置角色税率技能等级（会计学 / 经纪人关系学）并刷新晴雨表与 LP 兑换率。"""
        self._tax_accounting = max(0, min(5, int(accounting)))
        self._tax_broker = max(0, min(5, int(broker)))
        self._reload_barometer_sync()
        self.filterLpStoreV2(
            self._lp_selected_faction,
            self._lp_selected_corp_id,
            self._lp_min_daily_isk,
            self._lp_price_mode,
            self._lp_search_query,
            self._lp_offer_type,
        )

    @Slot(int)
    def setBarometerDays(self, days: int) -> None:
        """切换 PLEX / 脑浆晴雨表时间窗口：90 / 180 / 365 天。"""
        target = int(days or DEFAULT_BAROMETER_DAYS)
        if target not in BAROMETER_DAY_OPTIONS:
            target = DEFAULT_BAROMETER_DAYS
        if target == self._barometer_days and self._barometer.get("days") == target:
            return
        self._barometer_days = target
        self._reload_barometer_sync()

    @Slot(str, int, int, str)
    def setSpProfile(self, remap_mode: str, implant_bonus: int, biology_level: int, sp_tier: str) -> None:
        """切换技能训练与注入器档位画像并重算 SP 获取成本表。"""
        self._sp_remap_mode = str(remap_mode or "optimal")
        self._sp_implant_bonus = max(0, min(5, int(implant_bonus)))
        self._sp_biology_level = max(0, min(5, int(biology_level)))
        self._sp_tier = str(sp_tier or "50m_80m")
        self._reload_barometer_sync()

    @Slot(float)
    def setSpMonthlyPlex(self, plex_count: float) -> None:
        """设置自定义月卡 PLEX 折算数量（50..1000）并纯内存重算晴雨表（<1ms）。"""
        val = max(50.0, min(1000.0, float(plex_count or 500.0)))
        if abs(val - self._sp_monthly_plex) < 1e-6:
            return
        self._sp_monthly_plex = val
        self._reload_barometer_sync()

    def _sp_holdings_path(self) -> str:
        return os.path.join(data_dir(), "sp_holdings_cost.json")

    def _load_sp_holdings_disk(self) -> dict[str, Any]:
        raw = _read_json(self._sp_holdings_path())
        return {
            "plexQty": int(_as_float(raw.get("plexQty")) or 0),
            "plexCost": float(_as_float(raw.get("plexCost")) or 0.0),
            "extQty": int(_as_float(raw.get("extQty")) or 0),
            "extCost": float(_as_float(raw.get("extCost")) or 0.0),
            "injQty": int(_as_float(raw.get("injQty")) or 0),
            "injCost": float(_as_float(raw.get("injCost")) or 0.0),
        }

    @Property("QVariantMap", notify=barometerChanged)
    def spHoldings(self) -> dict[str, Any]:
        h = dict(self._sp_holdings)
        plex_p = _as_float(self._raw_barometer_cache.get("plex_price")) or 0.0
        ext_p = _as_float(self._raw_barometer_cache.get("extractor_price")) or 0.0
        inj_p = _as_float(self._raw_barometer_cache.get("injector_price")) or 0.0
        tax_rate = _calc_sales_tax_pct(self._tax_accounting) / 100.0

        def _calc_row(label: str, qty: int, cost: float, mkt: float) -> dict[str, Any]:
            pnl_unit = (mkt * (1.0 - tax_rate) - cost) if (mkt > 0 and cost > 0) else 0.0
            pnl_total = pnl_unit * qty if qty > 0 else 0.0
            pnl_pct = (pnl_unit / cost * 100.0) if (mkt > 0 and cost > 0) else None
            return {
                "label": label,
                "qty": qty,
                "cost": cost,
                "costText": _isk_compact(cost) if cost > 0 else _DASH,
                "mktText": _isk_compact(mkt) if mkt > 0 else _DASH,
                "pnlTotal": pnl_total,
                "pnlTotalText": (_isk_compact(pnl_total) if pnl_total >= 0 else ("-" + _isk_compact(abs(pnl_total))))
                if (qty > 0 and cost > 0 and mkt > 0)
                else _DASH,
                "pnlPctText": _pct(pnl_pct) if pnl_pct is not None else _DASH,
                "pnlToken": _chg_token(pnl_pct),
            }

        rows = [
            _calc_row("PLEX", h["plexQty"], h["plexCost"], plex_p),
            _calc_row("技能提取器", h["extQty"], h["extCost"], ext_p),
            _calc_row("大型技能注入器", h["injQty"], h["injCost"], inj_p),
        ]
        has_active_holding = any(
            (int(r.get("qty") or 0) > 0 and float(r.get("cost") or 0.0) > 0.0 and r.get("mktText") != _DASH)
            for r in rows
        )
        total_pnl = sum(r["pnlTotal"] for r in rows)
        h["rows"] = rows
        h["totalPnlText"] = (
            (
                "0 ISK"
                if total_pnl == 0
                else (_isk_compact(total_pnl) if total_pnl > 0 else ("-" + _isk_compact(abs(total_pnl))))
            )
            if (has_active_holding or total_pnl != 0)
            else _DASH
        )
        h["totalPnlToken"] = "ACCENT_GREEN" if total_pnl > 0 else ("ACCENT_RED" if total_pnl < 0 else "TEXT_SECONDARY")
        return h

    @Property(str, notify=barometerChanged)
    def brainChartMode(self) -> str:
        return self._brain_chart_mode

    @Property(int, notify=barometerChanged)
    def spCharCount(self) -> int:
        return self._sp_char_count

    def _rebuild_brain_chart_series(self) -> None:
        """仅基于已缓存的拔脑序列重建图表曲线（切模式/切角色数不重跑 _reload_barometer_sync）。"""
        brain_bars = self._brain_chart_series_raw.get("tube") or []
        mg_raw = self._brain_chart_series_raw.get("monthly_gross") or []
        mn_raw = self._brain_chart_series_raw.get("monthly_net") or []
        mult = max(1, int(self._sp_char_count))
        if self._brain_chart_mode == "monthly_net" and mn_raw:
            vals = [round((float(v) * mult) / 1e6, 2) for v in mn_raw]
            lbl = f"{mult}号月净利 (扣月卡, M ISK)" if mult > 1 else "单号月净利 (扣月卡, M ISK)"
            tok = "ACCENT_CYAN"
        elif self._brain_chart_mode == "monthly_gross" and mg_raw:
            vals = [round((float(v) * mult) / 1e6, 2) for v in mg_raw]
            lbl = f"{mult}号月拔脑毛利 (M ISK)" if mult > 1 else "单号月拔脑毛利 (M ISK)"
            tok = "ACCENT_YELLOW"
        else:
            vals = [round(float(v) / 1e6, 2) for v in brain_bars]
            lbl = "单管扣税净利 (M ISK)"
            tok = "ACCENT_GREEN"
        brain_profit_series = (
            [
                {
                    "label": lbl,
                    "color": _contrast_color(tok),
                    "points": [{"x": i, "y": y} for i, y in enumerate(vals)],
                }
            ]
            if vals
            else []
        )
        updated = dict(self._barometer)
        updated["brainProfitSeries"] = brain_profit_series
        self._barometer = updated
        self.barometerChanged.emit()

    @Slot(str)
    def setBrainChartMode(self, mode: str) -> None:
        m = str(mode or "tube").strip()
        if m not in ("tube", "monthly_gross", "monthly_net"):
            m = "tube"
        if m != self._brain_chart_mode:
            self._brain_chart_mode = m
            if self._raw_barometer_cache or any(self._brain_chart_series_raw.values()):
                self._rebuild_brain_chart_series()
            else:
                self._reload_barometer_sync()

    @Slot(int)
    def setSpCharCount(self, count: int) -> None:
        n = max(1, min(50, int(count or 1)))
        if n != self._sp_char_count:
            self._sp_char_count = n
            if self._raw_barometer_cache or any(self._brain_chart_series_raw.values()):
                self._rebuild_brain_chart_series()
            else:
                self._reload_barometer_sync()

    @Slot(int, float, int, float, int, float)
    def setSpHoldings(
        self,
        plex_qty: int,
        plex_cost: float,
        ext_qty: int,
        ext_cost: float,
        inj_qty: int,
        inj_cost: float,
    ) -> None:
        """保存用户自定义的 PLEX / 脑抽 / 脑浆持仓量与买入均价并纯内存重算浮盈。"""
        self._sp_holdings = {
            "plexQty": max(0, int(plex_qty or 0)),
            "plexCost": max(0.0, float(plex_cost or 0.0)),
            "extQty": max(0, int(ext_qty or 0)),
            "extCost": max(0.0, float(ext_cost or 0.0)),
            "injQty": max(0, int(inj_qty or 0)),
            "injCost": max(0.0, float(inj_cost or 0.0)),
        }
        try:
            _atomic_write_json(self._sp_holdings_path(), self._sp_holdings)
        except Exception:
            pass
        self.barometerChanged.emit()

    @Slot()
    def loadSpHoldingsFromAssets(self) -> None:
        """从本地机库库存自动读取 PLEX(44992) / 脑抽(40519) / 大脑浆(40520) 持有数量。"""
        try:
            from services import inventory_manager

            hangars = inventory_manager.get_hangars() or []
            counts = {44992: 0, 40519: 0, 40520: 0}
            for hg in hangars:
                hid = int(hg.get("id") or 0)
                if hid <= 0:
                    continue
                for row in inventory_manager.get_inventory_rows(hid) or []:
                    tid = int(row.get("type_id") or 0)
                    if tid in counts:
                        counts[tid] += int(row.get("quantity") or 0)
            self._sp_holdings["plexQty"] = counts[44992]
            self._sp_holdings["extQty"] = counts[40519]
            self._sp_holdings["injQty"] = counts[40520]
            try:
                _atomic_write_json(self._sp_holdings_path(), self._sp_holdings)
            except Exception:
                pass
            self.barometerChanged.emit()
        except Exception:
            log.debug("从机库读取 PLEX/脑浆持仓失败", exc_info=True)

    def _current_cache_gen(self) -> int:
        try:
            from services.data_sync_service import get_cache_generation

            return int(get_cache_generation()) + int(self._cache_generation)
        except Exception:
            return int(self._cache_generation)

    @Slot(int)
    def selectKlineItem(self, typeId: int) -> None:
        """加载单个物品 K 线/分时数据并切换 chartMode='kline'（带 64 条 LRU 缓存与版本号校验）。"""
        tid = int(typeId or 0)
        if tid <= 0:
            return
        cache_key = (tid, int(self._region_id()), int(self._range_days or 180))
        kline_gen = self._current_cache_gen()
        cached_entry = self._kline_cache.get(cache_key)
        if isinstance(cached_entry, dict) and cached_entry.get("_gen") == kline_gen:
            # LRU touch
            self._kline_cache.pop(cache_key, None)
            self._kline_cache[cache_key] = cached_entry
            raw = dict(cached_entry.get("raw") or {})
        else:
            raw = {}
            try:
                chain_svc = _chain_service()
                fn = getattr(chain_svc, "get_item_kline", None)
                if callable(fn):
                    try:
                        raw = dict(fn(tid, region_id=self._region_id(), days=self._range_days or 180) or {})
                    except TypeError:
                        raw = dict(fn(tid, region_id=self._region_id()) or {})
            except Exception:
                log.exception("读取物品 K 线失败 type_id=%s", tid)
                raw = {}
            if len(self._kline_cache) >= 64 and cache_key not in self._kline_cache:
                oldest = next(iter(self._kline_cache))
                self._kline_cache.pop(oldest, None)
            self._kline_cache[cache_key] = {"_gen": kline_gen, "raw": dict(raw)}
        candles = list(raw.get("candles") or [])
        dates = [_short_date(str(d)) for d in (raw.get("dates") or [c.get("date", "") for c in candles])]
        price_val = raw.get("price")
        if price_val is None and candles:
            price_val = candles[-1].get("close")
        chg1_val = raw.get("chg_1d") if "chg_1d" in raw else raw.get("chg1d")
        if chg1_val is None and candles:
            chg1_val = candles[-1].get("chg_pct")
        self._kline_data = {
            "type_id": tid,
            "name": str(raw.get("name") or tid),
            "priceText": _num(price_val),
            "chg1dText": _pct(chg1_val),
            "chg1dToken": _chg_token(chg1_val),
            "dates": dates,
            "candles": candles,
            "intraday": list(raw.get("intraday") or []),
            "refLines": list(raw.get("ref_lines") or raw.get("refLines") or []),
        }
        self._kline_ref_lines = self._load_industrial_anchors(tid)
        self.klineRefLinesChanged.emit()
        self._chart_mode = "kline"
        self.chartChanged.emit()

    @Slot(str)
    def selectChain(self, key: str) -> None:
        """选中某条产业链卡（主图与卡片立即切换，目录未命中缓存时后台异步加载）。"""
        target = str(key or "")
        if not target:
            return
        self._selected_chain_key = target
        for card in self._dynamic_chains:
            card["selected"] = card.get("key") == target
        self._sync_selected_chain()
        self._run_catalog_search("", "product", emit=False, async_on_miss=True)
        self.dataChanged.emit()

    @Slot(str, str)
    def searchChainCatalog(self, query: str, role: str = "product") -> None:
        """搜索当前产业链的完整物品目录（优先调后端 search_chain_catalog，带 64 条 LRU 缓存与版本号校验）。"""
        self._run_catalog_search(query, role, emit=True, async_on_miss=False)

    def _store_catalog_cache(
        self, cache_key: tuple[str, str, str, int], formatted: list[dict[str, Any]], gen: int
    ) -> None:
        if len(self._catalog_search_cache) >= 64 and cache_key not in self._catalog_search_cache:
            oldest = next(iter(self._catalog_search_cache))
            self._catalog_search_cache.pop(oldest, None)
        self._catalog_search_cache[cache_key] = (gen, list(formatted))  # type: ignore[assignment]

    def _on_catalog_search_done(self, seq: int, cache_key: object, formatted: list[dict[str, Any]], gen: int) -> None:
        if isinstance(cache_key, tuple) and len(cache_key) == 4:
            self._store_catalog_cache(cache_key, formatted, int(gen))
        if int(seq) != self._catalog_search_seq:
            return
        self._chain_catalog_rows = list(formatted)
        self.dataChanged.emit()

    def _run_catalog_search(
        self,
        query: str,
        role: str = "product",
        *,
        emit: bool = True,
        async_on_miss: bool = False,
    ) -> None:
        q = str(query or "").strip()
        r = str(role or "product").strip() or "product"
        self._chain_catalog_query = q
        self._chain_catalog_role = r
        self._catalog_search_seq += 1
        seq = self._catalog_search_seq
        gen = self._current_cache_gen()
        region_id = int(self._region_id())
        chain_key = str(self._selected_chain_key or "")
        cache_key = (chain_key, q, r, region_id)
        cached_val = self._catalog_search_cache.get(cache_key)
        if isinstance(cached_val, tuple) and len(cached_val) == 2 and cached_val[0] == gen:
            self._catalog_search_cache.pop(cache_key, None)
            self._catalog_search_cache[cache_key] = cached_val
            self._chain_catalog_rows = list(cached_val[1])
            if emit:
                self.dataChanged.emit()
            return

        if async_on_miss and QGuiApplication.instance() is not None:
            worker = _CatalogSearchWorker(
                seq=seq,
                chain_key=chain_key,
                query=q,
                role=r,
                region_id=region_id,
                cache_gen=gen,
                fallback_components=list(self._chain_components),
                parent=self,
            )
            workers = getattr(self, "_catalog_workers", None)
            if workers is None:
                workers = []
                self._catalog_workers = workers
            workers.append(worker)

            def _cleanup_catalog_worker(w=worker) -> None:
                try:
                    workers.remove(w)
                except ValueError:
                    pass
                if getattr(self, "_catalog_worker", None) is w:
                    self._catalog_worker = None
                w.deleteLater()

            worker.loaded_signal.connect(self._on_catalog_search_done)
            worker.finished.connect(_cleanup_catalog_worker)
            self._catalog_worker = worker
            worker.start()
            return

        raw_rows: list[dict[str, Any]] | None = None
        try:
            chain_svc = _chain_service()
            fn = getattr(chain_svc, "search_chain_catalog", None)
            if callable(fn) and chain_key:
                try:
                    raw_rows = list(
                        fn(
                            chain_key,
                            query=q,
                            role=r,
                            region_id=region_id,
                        )
                        or []
                    )
                except TypeError:
                    raw_rows = list(fn(chain_key, query=q, role=r) or [])
        except Exception:
            log.debug("search_chain_catalog 调用失败，退回内存过滤", exc_info=True)
            raw_rows = None
        if raw_rows is not None:
            formatted = [_format_catalog_row(item) for item in raw_rows]
        else:
            q_low = q.lower()
            filtered = [
                c
                for c in self._chain_components
                if (r in ("all", "") or str(c.get("role") or "") == r)
                and (not q_low or q_low in str(c.get("name") or "").lower() or q_low == str(c.get("typeId") or ""))
            ]
            formatted = [_format_catalog_row(item) for item in filtered]
        self._store_catalog_cache(cache_key, formatted, self._current_cache_gen())
        self._chain_catalog_rows = formatted
        if emit:
            self.dataChanged.emit()

    @Slot(str, int, float, str, str)
    def filterLpStore(self, faction: str, corp_id: int, min_daily_isk: float, price_mode: str, query: str) -> None:
        """按势力 / 公司 / 最低日成交额 / 价格口径 / 关键词筛选 LP 商店兑换率。"""
        self.filterLpStoreV2(faction, corp_id, min_daily_isk, price_mode, query, self._lp_offer_type)

    @Slot(str, int, float, str, str, str)
    def filterLpStoreV2(
        self,
        faction: str,
        corp_id: int,
        min_daily_isk: float,
        price_mode: str,
        query: str,
        offer_type: str = "all",
    ) -> None:
        """按势力 / 公司 / 最低日成交额 / 价格口径 / 关键词 / 兑换类型筛选 LP 商店兑换率。"""
        self._lp_selected_faction = str(faction or "").strip()
        try:
            self._lp_selected_corp_id = max(0, int(corp_id or 0))
        except (TypeError, ValueError):
            self._lp_selected_corp_id = 0
        try:
            self._lp_min_daily_isk = max(0.0, float(min_daily_isk or 0.0))
        except (TypeError, ValueError):
            self._lp_min_daily_isk = 0.0
        self._lp_price_mode = str(price_mode or "sell").strip() or "sell"
        self._lp_search_query = str(query or "").strip()
        self._lp_offer_type = str(offer_type or "all").strip() or "all"
        sales_tax_pct = _calc_sales_tax_pct(self._tax_accounting)
        if self._lp_full_rows:
            self._apply_lp_memory_filter(sales_tax_pct=sales_tax_pct)
            self.lpChanged.emit()
            return

        raw: dict[str, Any] = {}
        try:
            lp_svc = _lp_store_service()
            fn = getattr(lp_svc, "get_lp_exchange_rates", None)
            if callable(fn):
                try:
                    raw = dict(
                        fn(
                            region_id=self._region_id(),
                            limit=0,
                            sales_tax_pct=sales_tax_pct,
                        )
                        or {}
                    )
                except TypeError:
                    raw = dict(fn(region_id=self._region_id()) or {})
        except Exception:
            log.exception("筛选 LP 商店兑换率失败")
            raw = {}
        self._apply_lp_rates(raw, is_full_load=True)
        self.lpChanged.emit()

    @Slot()
    def syncLpStore(self) -> None:
        """后台线程同步公开 LP 表。"""
        if self._lp_sync_busy:
            return
        self._lp_sync_busy = True
        self._status_text = "正在同步公开 LP 商店数据…"
        self.lpChanged.emit()
        self.refreshStateChanged.emit()

        from ui_qml.workers.trade_workers import spawn

        worker = LpSyncWorker(self._region_id())
        self._lp_worker = worker
        worker.finished_signal.connect(self._on_lp_synced)
        worker.failed_signal.connect(self._on_lp_failed)
        spawn(worker)

    @Slot(object)
    def _on_lp_synced(self, rates: object) -> None:
        self._lp_sync_busy = False
        self._lp_worker = None
        has_active_filter = bool(
            self._lp_selected_faction
            or self._lp_selected_corp_id
            or self._lp_min_daily_isk > 0
            or self._lp_price_mode != "sell"
            or self._lp_search_query
            or self._lp_offer_type != "all"
        )
        if has_active_filter:
            self.filterLpStoreV2(
                self._lp_selected_faction,
                self._lp_selected_corp_id,
                self._lp_min_daily_isk,
                self._lp_price_mode,
                self._lp_search_query,
                self._lp_offer_type,
            )
        else:
            self._apply_lp_rates(dict(rates or {}) if isinstance(rates, dict) else {})
        self._status_text = f"LP 数据已同步（{len(self._lp_rates.get('rows') or [])} 条）"
        self.lpChanged.emit()
        self.refreshStateChanged.emit()

    @Slot(str)
    def _on_lp_failed(self, message: str) -> None:
        self._lp_sync_busy = False
        self._lp_worker = None
        self._status_text = f"同步 LP 数据失败：{message}"
        self.lpChanged.emit()
        self.refreshStateChanged.emit()

    @Slot()
    @Slot(int)
    def syncEverefHistory(self, days: int = 90) -> None:
        """后台线程从 EVE Ref 快速补齐历史行情，完成后刷新产业链。"""
        if self._everef_busy:
            return
        target_days = max(1, int(days or 90))
        self._everef_busy = True
        self._status_text = f"正在从 EVE Ref 补齐最近 {target_days} 天历史…"
        self.busyChanged.emit()
        self.refreshStateChanged.emit()

        from ui_qml.workers.trade_workers import spawn

        worker = EverefSyncWorker(self._region_id(), days=target_days)
        self._everef_worker = worker
        worker.finished_signal.connect(lambda result, d=target_days: self._on_everef_synced(result, d))
        worker.failed_signal.connect(self._on_everef_failed)
        spawn(worker)

    @Slot(object)
    def _on_everef_synced(self, result: object, days: int = 90) -> None:
        self._everef_busy = False
        self._everef_worker = None
        if isinstance(result, dict):
            written = int(_as_float(result.get("written") or result.get("rows_written") or result.get("inserted")) or 0)
        else:
            written = int(_as_float(result) or 0)
        self._status_text = f"EVE Ref 补齐 {days} 天历史（写入 {written} 条）"
        self.busyChanged.emit()
        self.refreshStateChanged.emit()
        self.refreshChains()

    @Slot(str)
    def _on_everef_failed(self, message: str) -> None:
        self._everef_busy = False
        self._everef_worker = None
        self._status_text = f"EVE Ref 历史补齐失败：{message}"
        self.busyChanged.emit()
        self.refreshStateChanged.emit()

    @Slot(str)
    def askAiChain(self, key: str) -> None:
        """请求 AI 解读某条产业链。"""
        card = next((c for c in self._dynamic_chains if c.get("key") == key), None)
        if not card:
            self.aiAskRequested.emit(f"请解读当前 EVE 市场 {key} 产业链走势与利润空间", "{}")
            return
        card_raw = card.get("raw") if isinstance(card.get("raw"), dict) else {}
        chain_movers = (
            card.get("topMovers")
            or card.get("top_movers")
            or card_raw.get("top_movers")
            or card_raw.get("topMovers")
            or (self._chain_top_movers if key == self._selected_chain_key else [])
        )
        ctx = json.dumps(
            {
                "kind": "chain",
                "key": key,
                "label": card.get("label"),
                "spread7d": card.get("spread7dText"),
                "topMovers": list(chain_movers)[:5],
            },
            ensure_ascii=False,
        )
        prompt = (
            f"请分析【{card.get('label', key)}】产业链近期原料与成品的剪刀差（7日 {card.get('spread7dText', _DASH)}），"
            "结合当前拉动 Top 5 给出排产/备料/出货建议。"
        )
        self.aiAskRequested.emit(prompt, ctx)

    @Slot(int, int, str)
    def askAiRange(self, fromIdx: int, toIdx: int, summaryJson: str) -> None:
        """请求 AI 解读拖拽框选的区间行情。"""
        try:
            summary = json.loads(summaryJson) if summaryJson else {}
        except Exception:
            summary = {}
        label = summary.get("label") or self._selected_chain_key or "当前序列"
        from_l = summary.get("fromLabel", str(fromIdx))
        to_l = summary.get("toLabel", str(toIdx))
        pct = summary.get("pctChg")
        dd = summary.get("maxDrawdown")
        pct_txt = f"{pct:+.2f}%" if isinstance(pct, (int, float)) else _DASH
        dd_txt = f"{dd:+.2f}%" if isinstance(dd, (int, float)) else _DASH
        prompt = (
            f"请解读【{label}】在区间 {from_l} → {to_l} 的行情变化"
            f"（涨跌 {pct_txt}，最大回撤 {dd_txt}），可能原因及后续操作建议。"
        )
        self.aiAskRequested.emit(prompt, str(summaryJson or "{}"))

    @Slot(int, str)
    def askAiMover(self, typeId: int, name: str) -> None:
        """请求 AI 解读单个物品异动与挂单策略。"""
        ctx = json.dumps({"kind": "item", "typeId": int(typeId), "name": str(name)}, ensure_ascii=False)
        prompt = f"请分析 EVE 物品【{name}】（type_id={typeId}）近期价格波动、流动性与挂单/制造建议。"
        self.aiAskRequested.emit(prompt, ctx)

    @Slot(int, str)
    def openItemById(self, typeId: int, name: str) -> None:
        """直接按 typeId + 名称打开右侧详情抽屉（供 Top 5 / 预警 / filteredMovers 调用）。"""
        if int(typeId) > 0:
            self._open_detail(int(typeId), str(name or typeId))

    # ═══════════════════════════════════════════════════════
    #  取数
    # ═══════════════════════════════════════════════════════

    @Slot()
    def refresh(self, force: bool = False) -> None:
        """重新读一遍页面数据（**全部是本地库的读**，不碰网络）—— 在后台线程里跑。

        为什么必须离开主线程：实测真实库（116 万行 `price_history`）卡片 3.1s +
        曲线与篮子成员 7.0s + 异动 0.8s，同步跑会让「切到市场监控」卡住主窗口近 11 秒。
        用户口径：「重算指数不应该阻塞主窗口，应该自己在后台算就行」。

        另外做一层 TTL（:data:`_REFRESH_TTL_S`）：切页来回一次不该重跑十几秒的重算 ——
        窗口内的切页直接复用上次结果。手动「刷新指数」重算完成时会 `force=True` 绕开它。
        """
        if self._loading:
            return  # 已经在读，别叠第二个 worker
        if not force and self._loaded_at and (time.monotonic() - self._loaded_at) < _REFRESH_TTL_S:
            return

        self._loading = True
        self._status_text = "正在读取本地数据…"
        self.refreshStateChanged.emit()

        from ui_qml.workers.trade_workers import spawn

        worker = PulseLoadWorker(self._region_id(), barometer_days=self._barometer_days)
        self._load_worker = worker
        worker.loaded_signal.connect(self._on_loaded)
        worker.failed_signal.connect(self._on_load_failed)
        spawn(worker)

    @Slot(object)
    def _on_loaded(self, payload: object) -> None:
        """后台读完了：把结果装上并通知 QML（主线程）。"""
        self._apply_payload(payload)
        self._refresh_watched_ids()
        self.refreshAiAlerts()
        if not self._dynamic_chains and not self._chain_busy and not self._auto_chain_refreshed:
            self._auto_chain_refreshed = True
            self.refreshChains()

    def _apply_payload(self, payload: object, *, fetched_at: float | None = None, persist: bool = True) -> None:
        """装配整页 payload。

        `fetched_at` 是数据时间（缓存路径传缓存时间戳，实时路径不传 = 现在）；
        `persist=False` 用于「直接把磁盘缓存铺上」——不必把刚读出来的缓存再写回去。
        """
        data = dict(payload or {}) if isinstance(payload, dict) else {}
        self._apply_indices(list(data.get("cards") or []), list(data.get("series") or []))
        self._apply_movers(list(data.get("movers") or []))
        self._apply_breadth(dict(data.get("breadth") or {}), list(data.get("turnover") or []))
        self._apply_status(list(data.get("status") or []))
        # Batch 2 视图装配
        self._apply_chains(list(data.get("dynamic_chains") or []))
        self._apply_barometer(dict(data.get("barometer") or {}))
        self._apply_lp_rates(dict(data.get("lp_rates") or {}))
        self._apply_filtered_movers(dict(data.get("filtered_movers") or {}))
        self._apply_affected_alerts(list(data.get("affected_alerts") or []))
        self._apply_plan_cost_impacts(list(data.get("plan_cost_impacts") or []))
        raw_macro = data.get("macro_sectors") or []
        if isinstance(raw_macro, dict):
            raw_macro = raw_macro.get("sectors", []) or []
        self._macro_sectors = [_format_macro_sector(s) for s in list(raw_macro) if isinstance(s, dict)]
        counts = (
            f"指数 {len(self._cards)} 个 · 异动 {len(self._qualified)} 条合格成分 / "
            f"{len(self._market)} 条全市场 · 成交额窗口 {len(self._turnover)} 天"
        )
        data_time = _format_data_time(fetched_at if fetched_at is not None else time.time())
        # 缓存路径如实标「本地缓存」，让用户知道不是实时数据（用户明确要求显示数据时间）
        suffix = "" if persist else "（本地缓存，点「刷新指数」更新）"
        self._status_text = f"数据时间 {data_time}{suffix} · {counts}"
        self._loaded_at = time.monotonic()
        self._loading = False
        self._load_worker = None
        # 落盘一份（默认数据源）；只在**真实读到了东西**时写，避免把空态当缓存。
        # `_anchor`（最新成交日）随缓存一起存：下一次打开若已跨交易日就判缓存过期，
        # 走增量刷新而不是继续显示旧图。
        if persist and (self._cards or self._series_raw):
            to_save = dict(data)
            anchor_day = _latest_data_day(self._region_id())
            if anchor_day is not None:
                to_save["_anchor"] = anchor_day
            _save_cached_payload(to_save, self._region_id())
        self.dataChanged.emit()
        self.barometerChanged.emit()
        self.lpChanged.emit()
        self.refreshStateChanged.emit()

    def _apply_chains(self, raw_chains: list[dict]) -> None:
        self._dynamic_chains_raw = list(raw_chains or [])
        cards: list[dict] = []
        for idx, raw in enumerate(self._dynamic_chains_raw):
            key = str(raw.get("key") or f"chain_{idx}")
            label = str(raw.get("name") or raw.get("label") or _CHAIN_FALLBACK_LABELS.get(key) or key)
            raw_sub = str(raw.get("subtitle") or "")
            if not raw_sub or any(tok in raw_sub for tok in ("Ships (", "T2 Ships &", "Faction Ships &")):
                subtitle = _CHAIN_FALLBACK_SUBTITLES.get(key, raw_sub)
            else:
                subtitle = raw_sub
            base_token = _SERIES_TOKENS[idx % len(_SERIES_TOKENS)]
            color_hex = _contrast_color(str(raw.get("color") or base_token))
            spread_7d = _as_float(raw.get("spread_7d") if "spread_7d" in raw else raw.get("spread7d"))
            member_count = int(
                _as_float(raw.get("member_count") if "member_count" in raw else raw.get("memberCount")) or 0
            )
            prod_chg_7 = raw.get("product_chg_7d") if "product_chg_7d" in raw else raw.get("output_chg7")
            cost_chg_7 = raw.get("cost_chg_7d") if "cost_chg_7d" in raw else raw.get("input_chg7")
            daily_turn = _as_float(
                raw.get("daily_isk_turnover") if "daily_isk_turnover" in raw else raw.get("turnover")
            )
            profit_summary = _format_chain_profit_summary(prod_chg_7, cost_chg_7, spread_7d)
            cards.append(
                {
                    "key": key,
                    "label": label,
                    "subtitle": subtitle,
                    "color": color_hex,
                    "memberCount": member_count,
                    "spread7d": spread_7d,
                    "spread7dText": _pct(spread_7d),
                    "spread7dToken": _chg_token(spread_7d),
                    "spreadPosColor": _spread_fill_hex(_contrast_color("ACCENT_GREEN")),
                    "spreadNegColor": _spread_fill_hex(_contrast_color("ACCENT_RED")),
                    "outputChg7Text": _pct(prod_chg_7),
                    "inputChg7Text": _pct(cost_chg_7),
                    "chainProfitSummary": profit_summary,
                    "profitSummary": profit_summary,
                    "turnoverText": _isk_compact(daily_turn) if daily_turn else "",
                    "valueText": str(raw.get("value_text") or _pct(spread_7d)),
                    "selected": False,
                    "raw": raw,
                }
            )
        self._dynamic_chains = cards
        if self._selected_chain_key not in {c["key"] for c in cards}:
            self._selected_chain_key = cards[0]["key"] if cards else ""
        for c in self._dynamic_chains:
            c["selected"] = c["key"] == self._selected_chain_key
        self._sync_selected_chain()
        self.searchChainCatalog("", "product")

    def _sync_selected_chain(self) -> None:
        card = next((c for c in self._dynamic_chains if c["key"] == self._selected_chain_key), None)
        if not card:
            self._chain_chart_series = []
            self._chain_x_labels = []
            self._chain_volume_bars = []
            self._chain_daily_bars = []
            self._chain_components = []
            self._chain_top_movers = []
            return
        raw = card.get("raw") or {}
        days = self._range_days
        raw_series = list(raw.get("series") or [])
        if not raw_series:
            raw_dates = list(raw.get("dates") or [])
            prod_seq = list(raw.get("product_series") or [])
            cost_seq = list(raw.get("cost_series") or [])
            if raw_dates and prod_seq:
                prod_pts = [
                    {"date": d, "y": float(v)} for d, v in zip(raw_dates, prod_seq, strict=False) if v is not None
                ]
                raw_series.append({"label": "成品指数", "color": "ACCENT_CYAN", "points": prod_pts})
            if raw_dates and cost_seq:
                cost_pts = [
                    {"date": d, "y": float(v)} for d, v in zip(raw_dates, cost_seq, strict=False) if v is not None
                ]
                raw_series.append({"label": "原料成本", "color": "ACCENT_ORANGE", "points": cost_pts})
        series_out: list[dict] = []
        x_labels: list[str] = []
        longest = 0
        for s_idx, s in enumerate(raw_series):
            pts = list(s.get("points") or [])
            if days and len(pts) > days:
                pts = pts[-days:]
            norm_pts = [
                {"x": i, "y": float(_as_float(p.get("y") if "y" in p else p.get("value")) or 0.0)}
                for i, p in enumerate(pts)
            ]
            tok = str(s.get("color") or s.get("token") or _SERIES_TOKENS[s_idx % len(_SERIES_TOKENS)])
            series_out.append(
                {
                    "label": str(s.get("label") or f"序列 {s_idx + 1}"),
                    "color": _contrast_color(tok),
                    "points": norm_pts,
                    "note": str(s.get("note") or ""),
                }
            )
            if len(pts) > longest:
                longest = len(pts)
                x_labels = [_short_date(str(p.get("date") or p.get("label") or "")) for p in pts]
        vol_bars = list(raw.get("volume_bars") or raw.get("volumeBars") or raw.get("turnover_series") or [])
        if days and len(vol_bars) > days:
            vol_bars = vol_bars[-days:]
        daily_raw = list(raw.get("daily_bars") or raw.get("dailyBars") or raw.get("daily_chg_series") or [])
        if daily_raw:
            if days and len(daily_raw) > days:
                daily_raw = daily_raw[-days:]
            daily_bars = [float(_as_float(v) or 0.0) for v in daily_raw]
        elif series_out and series_out[0]["points"]:
            pts0 = series_out[0]["points"]
            daily_bars = [0.0]
            for i in range(1, len(pts0)):
                prev = float(pts0[i - 1]["y"])
                curr = float(pts0[i]["y"])
                daily_bars.append(((curr / prev - 1.0) * 100.0) if prev else 0.0)
        else:
            daily_bars = []
        self._chain_chart_series = series_out
        self._chain_x_labels = x_labels
        self._chain_volume_bars = [float(_as_float(v) or 0.0) for v in vol_bars]
        self._chain_daily_bars = daily_bars
        comps_raw = list(raw.get("components") or raw.get("members") or raw.get("top_movers") or [])
        self._chain_components = [_format_catalog_row(c) for c in comps_raw[:30]]
        movers_raw = list(raw.get("top_movers") or raw.get("topMovers") or [])
        self._chain_top_movers = [
            {
                "typeId": int(_as_float(m.get("typeId") or m.get("type_id")) or 0),
                "name": str(m.get("name") or ""),
                "role": str(m.get("role") or "product"),
                "roleLabel": "原料" if str(m.get("role") or "") == "material" else "成品",
                "roleToken": "ACCENT_YELLOW" if str(m.get("role") or "") == "material" else "ACCENT_CYAN",
                "chgText": _pct(
                    m.get("chg_7d") if "chg_7d" in m else (m.get("chg") if "chg" in m else m.get("chg_pct"))
                ),
                "chgToken": _chg_token(
                    m.get("chg_7d") if "chg_7d" in m else (m.get("chg") if "chg" in m else m.get("chg_pct"))
                ),
                "contribText": _pp_text(_as_float(m.get("contribution") if "contribution" in m else m.get("contrib"))),
                "contribToken": _chg_token(m.get("contribution") if "contribution" in m else m.get("contrib")),
            }
            for m in movers_raw[:5]
        ]

    def _apply_barometer(self, raw: dict[str, Any], *, update_cache: bool = True) -> None:
        if update_cache and isinstance(raw, dict) and raw.get("_raw_series"):
            self._raw_barometer_cache = dict(raw)
            # 若后台按 365 天加载，按当前选定天数/画像立刻内存裁剪
            try:
                recompute_fn = getattr(_chain_service(), "recompute_economic_barometer_in_memory", None)
                if callable(recompute_fn):
                    sliced = recompute_fn(
                        self._raw_barometer_cache,
                        days=self._barometer_days,
                        remap_mode=self._sp_remap_mode,
                        implant_bonus=self._sp_implant_bonus,
                        biology_level=self._sp_biology_level,
                        sp_tier=self._sp_tier,
                        sales_tax_pct=_calc_sales_tax_pct(self._tax_accounting),
                        monthly_plex=self._sp_monthly_plex,
                    )
                    if isinstance(sliced, dict) and sliced:
                        raw = sliced
            except Exception:
                pass
        if not raw:
            self._barometer = dict(_EMPTY_BAROMETER)
            return
        spread_series: list[dict] = []
        raw_series = list(raw.get("series") or [])
        if raw_series:
            for idx, s in enumerate(raw_series):
                pts = [
                    {"x": i, "y": float(_as_float(p.get("y") if "y" in p else p.get("value")) or 0.0)}
                    for i, p in enumerate(s.get("points") or [])
                ]
                tok = str(s.get("color") or s.get("token") or _SERIES_TOKENS[idx % len(_SERIES_TOKENS)])
                spread_series.append(
                    {
                        "label": str(s.get("label") or f"指标 {idx + 1}"),
                        "color": _contrast_color(tok),
                        "points": pts,
                        "note": str(s.get("note") or ""),
                    }
                )
        else:
            plex_seq = list(raw.get("plex_series") or [])
            if plex_seq:
                spread_series.append(
                    {
                        "label": "PLEX 均价",
                        "color": _contrast_color("PRIMARY"),
                        "points": [{"x": i, "y": float(v)} for i, v in enumerate(plex_seq) if v is not None],
                        "note": "",
                    }
                )
        plex_p = _as_float(raw.get("plex_price") if "plex_price" in raw else raw.get("plexPrice"))
        ext_p = _as_float(raw.get("extractor_price") if "extractor_price" in raw else raw.get("extractorPrice"))
        inj_p = _as_float(raw.get("injector_price") if "injector_price" in raw else raw.get("injectorPrice"))
        plex_chg1 = raw.get("plex_chg1") if "plex_chg1" in raw else raw.get("plexChg1")
        plex_chg7 = (
            raw.get("plex_chg_7d")
            if "plex_chg_7d" in raw
            else (raw.get("plex_chg7") if "plex_chg7" in raw else raw.get("plexChg7"))
        )
        inj_chg7 = (
            raw.get("injector_chg_7d")
            if "injector_chg_7d" in raw
            else (raw.get("injector_chg7") if "injector_chg7" in raw else raw.get("injectorChg7"))
        )
        ext_chg7 = (
            raw.get("extractor_chg_7d")
            if "extractor_chg_7d" in raw
            else (raw.get("extractor_chg7") if "extractor_chg7" in raw else raw.get("extractorChg7"))
        )
        net_yield = _as_float(
            raw.get("brain_net_profit")
            if "brain_net_profit" in raw
            else (raw.get("net_yield") if "net_yield" in raw else raw.get("netYield"))
        )

        # 500 PLEX 月卡成本（兼容 Track A `omega_monthly_isk` 与旧 `omega_monthly_cost`）
        omega_val = _as_float(
            raw.get("omega_monthly_isk")
            if "omega_monthly_isk" in raw
            else (raw.get("omega_monthly_cost") if "omega_monthly_cost" in raw else raw.get("omegaMonthlyCost"))
        )
        if omega_val is None and plex_p is not None and plex_p > 0:
            omega_val = plex_p * float(self._sp_monthly_plex or 500.0)
        omega_text = str(raw.get("omegaMonthlyText") or "").strip()
        if not omega_text:
            omega_text = f"{_isk_compact(omega_val)} ISK" if omega_val is not None else _DASH

        # 技能农场月净盈亏（兼容 Track A `skill_farm_monthly_net` 与旧 `skill_farm_net`）
        farm_val = _as_float(
            raw.get("skill_farm_monthly_net")
            if "skill_farm_monthly_net" in raw
            else (raw.get("skill_farm_net") if "skill_farm_net" in raw else raw.get("skillFarmNet"))
        )
        if farm_val is None and net_yield is not None and omega_val is not None:
            farm_val = net_yield * 3.89 - omega_val
        farm_text = str(raw.get("skillFarmNetText") or "").strip()
        if not farm_text:
            if farm_val is not None:
                sign = "+" if farm_val > 0 else ""
                farm_text = f"{sign}{_isk_compact(farm_val)} ISK"
            else:
                farm_text = _DASH
        farm_token = str(raw.get("skillFarmNetToken") or "").strip() or _chg_token(farm_val)

        # SP 训练画像
        raw_profile = raw.get("training_profile") or raw.get("trainingProfile") or {}
        if isinstance(raw_profile, dict) and raw_profile:
            imp_raw = _as_float(
                raw_profile.get("implant_bonus") if "implant_bonus" in raw_profile else raw_profile.get("implantBonus")
            )
            bio_raw = _as_float(
                raw_profile.get("biology_level") if "biology_level" in raw_profile else raw_profile.get("biologyLevel")
            )
            default_prof = _calc_training_profile_defaults(
                remap_mode=str(raw_profile.get("remap_mode") or raw_profile.get("remapMode") or self._sp_remap_mode),
                implant_bonus=int(imp_raw) if imp_raw is not None else self._sp_implant_bonus,
                biology_level=int(bio_raw) if bio_raw is not None else self._sp_biology_level,
                sp_tier=str(raw_profile.get("sp_tier") or raw_profile.get("spTier") or self._sp_tier),
                monthly_plex=self._sp_monthly_plex,
            )
            sp_h = _as_float(raw_profile.get("sp_per_hour") or raw_profile.get("spPerHour"))
            m_sp = _as_float(raw_profile.get("monthly_sp") or raw_profile.get("monthlySp"))
            m_ext = _as_float(raw_profile.get("monthly_extractions") or raw_profile.get("monthlyExtractions"))
            m_plex = _as_float(
                raw_profile.get("monthly_plex") if "monthly_plex" in raw_profile else raw_profile.get("monthlyPlex")
            )
            training_profile = {
                "remapMode": default_prof["remapMode"],
                "implantBonus": default_prof["implantBonus"],
                "biologyLevel": default_prof["biologyLevel"],
                "spTier": default_prof["spTier"],
                "monthlyPlex": float(m_plex) if m_plex is not None and m_plex > 0 else float(self._sp_monthly_plex),
                "spPerHourText": str(
                    raw_profile.get("spPerHourText")
                    or (f"{sp_h:,.0f} SP/h" if sp_h is not None else default_prof["spPerHourText"])
                ),
                "monthlySpText": str(
                    raw_profile.get("monthlySpText")
                    or (f"{m_sp:,.0f} SP" if m_sp is not None else default_prof["monthlySpText"])
                ),
                "monthlyExtractionsText": str(
                    raw_profile.get("monthlyExtractionsText")
                    or (f"{m_ext:.2f} 管/月" if m_ext is not None else default_prof["monthlyExtractionsText"])
                ),
            }
        else:
            training_profile = _calc_training_profile_defaults(
                remap_mode=self._sp_remap_mode,
                implant_bonus=self._sp_implant_bonus,
                biology_level=self._sp_biology_level,
                sp_tier=self._sp_tier,
                monthly_plex=self._sp_monthly_plex,
            )

        # SP 获取成本与加速器对照表（统一归一化成 camelCase）
        raw_sp_table = list(raw.get("sp_cost_table") or raw.get("spCostTable") or [])
        sp_table = [_format_sp_cost_row(r) for r in raw_sp_table if isinstance(r, dict)]
        if not sp_table:
            if omega_val is not None and omega_val > 0:
                sp_table.append(
                    _format_sp_cost_row(
                        {
                            "method": "Omega 月卡挂机（基础速率）",
                            "spText": "1,944,000",
                            "priceText": f"{_isk_compact(omega_val)} ISK",
                            "costPer100kText": _isk_compact(omega_val / 19.44),
                            "note": "500 PLEX / 30 天（2,700 SP/h 基准）",
                        }
                    )
                )
            if inj_p is not None and inj_p > 0:
                sp_table.append(
                    _format_sp_cost_row(
                        {
                            "method": "大型技能注入器（50M–80M）",
                            "spText": "300,000",
                            "priceText": f"{_isk_compact(inj_p)} ISK",
                            "costPer100kText": _isk_compact(inj_p / 3.0),
                            "note": "高技能角色递减档位参考",
                            "isUserTier": self._sp_tier == "50m_80m",
                        }
                    )
                )
                sp_table.append(
                    _format_sp_cost_row(
                        {
                            "method": "大型技能注入器（<5M 新号）",
                            "spText": "500,000",
                            "priceText": f"{_isk_compact(inj_p)} ISK",
                            "costPer100kText": _isk_compact(inj_p / 5.0),
                            "note": "满额 50 万 SP",
                            "isUserTier": self._sp_tier == "lt_5m",
                        }
                    )
                )

        brain_bars = [
            float(_as_float(v) or 0.0) for v in (raw.get("brain_profit_bars") or raw.get("brainProfitBars") or [])
        ]
        mg_raw = [float(_as_float(v) or 0.0) for v in (raw.get("brain_monthly_gross_series") or [])]
        mn_raw = [float(_as_float(v) or 0.0) for v in (raw.get("brain_monthly_net_series") or [])]
        self._brain_chart_series_raw = {
            "tube": brain_bars,
            "monthly_gross": mg_raw,
            "monthly_net": mn_raw,
        }
        mult = max(1, int(self._sp_char_count))
        if self._brain_chart_mode == "monthly_net" and mn_raw:
            vals = [round((float(_as_float(v) or 0.0) * mult) / 1e6, 2) for v in mn_raw]
            lbl = f"{mult}号月净利 (扣月卡, M ISK)" if mult > 1 else "单号月净利 (扣月卡, M ISK)"
            tok = "ACCENT_CYAN"
        elif self._brain_chart_mode == "monthly_gross" and mg_raw:
            vals = [round((float(_as_float(v) or 0.0) * mult) / 1e6, 2) for v in mg_raw]
            lbl = f"{mult}号月拔脑毛利 (M ISK)" if mult > 1 else "单号月拔脑毛利 (M ISK)"
            tok = "ACCENT_YELLOW"
        else:
            vals = [round(v / 1e6, 2) for v in brain_bars]
            lbl = "单管扣税净利 (M ISK)"
            tok = "ACCENT_GREEN"
        brain_profit_series = (
            [
                {
                    "label": lbl,
                    "color": _contrast_color(tok),
                    "points": [{"x": i, "y": y} for i, y in enumerate(vals)],
                }
            ]
            if vals
            else []
        )

        single_slot_gross = _as_float(
            raw.get("single_slot_monthly_gross")
            if "single_slot_monthly_gross" in raw
            else raw.get("singleSlotMonthlyGross")
        )
        breakeven_plex = _as_float(
            raw.get("breakeven_plex_isk") if "breakeven_plex_isk" in raw else raw.get("breakevenPlexIsk")
        )
        price_basis_text = str(raw.get("price_basis_text") or raw.get("priceBasisText") or "").strip()
        if not price_basis_text:
            price_basis_text = "Jita 成交均价 / 500 PLEX 月卡" if plex_p is not None else _DASH

        x_labels_raw = raw.get("x_labels") or raw.get("xLabels") or raw.get("dates") or []
        self._barometer = {
            "plexPriceText": _num(plex_p),
            "plexChg1Text": _pct(plex_chg1),
            "plexChg1Token": _chg_token(plex_chg1),
            "plexChg7Text": _pct(plex_chg7),
            "plexChg7Token": _chg_token(plex_chg7),
            "omegaMonthlyText": omega_text,
            "injectorPriceText": _num(inj_p),
            "injectorChg7Text": _pct(inj_chg7),
            "injectorChg7Token": _chg_token(inj_chg7),
            "extractorPriceText": _num(ext_p),
            "extractorChg7Text": _pct(ext_chg7),
            "extractorChg7Token": _chg_token(ext_chg7),
            "netYieldText": _isk_compact(net_yield) if net_yield is not None else _DASH,
            "netYieldToken": _chg_token(net_yield),
            "skillFarmNetText": farm_text,
            "skillFarmNetToken": farm_token,
            "singleSlotMonthlyGrossText": (
                f"{_isk_compact(single_slot_gross)} ISK" if single_slot_gross is not None else _DASH
            ),
            "breakevenPlexText": f"{_num(breakeven_plex)} ISK" if breakeven_plex is not None else _DASH,
            "priceBasisText": price_basis_text,
            "spCostTable": sp_table,
            "plexPct90dText": (f"{float(raw['plex_pct_90d']):.0f}%" if raw.get("plex_pct_90d") is not None else _DASH),
            "plexPct365dText": (
                f"{float(raw['plex_pct_365d']):.0f}%" if raw.get("plex_pct_365d") is not None else _DASH
            ),
            "plexRange365dText": (
                f"{_isk_compact(raw.get('plex_low_365d'))} ~ {_isk_compact(raw.get('plex_high_365d'))}"
                if (raw.get("plex_low_365d") and raw.get("plex_high_365d"))
                else _DASH
            ),
            "trainingProfile": training_profile,
            "spreadSeries": spread_series,
            "brainProfitBars": brain_bars,
            "brainProfitSeries": brain_profit_series,
            "plexCandles": list(raw.get("plex_candles") or raw.get("plexCandles") or []),
            "xLabels": [_short_date(str(d)) for d in x_labels_raw],
            "days": int(_as_float(raw.get("days")) or self._barometer_days),
            "note": str(raw.get("note") or f"PLEX / 脑浆提取与月卡成本 · 近 {self._barometer_days} 天"),
        }

    def _format_lp_row(self, r: dict[str, Any], *, price_mode: str, tax_rate: float) -> dict[str, Any] | None:
        faction_name = str(r.get("faction") or r.get("faction_name") or r.get("factionName") or "")
        corp_id = int(_as_float(r.get("corp_id") or r.get("corpId")) or 0)
        corp_name = str(r.get("corp_name") or r.get("corpName") or "")
        item_name = str(r.get("name") or r.get("item_name") or r.get("itemName") or "")
        sell_val = _as_float(r.get("sell_price") if "sell_price" in r else r.get("sellPrice"))
        buy_val = _as_float(r.get("buy_price") if "buy_price" in r else r.get("buyPrice"))
        price_val = (
            buy_val
            if (price_mode == "buy" and buy_val is not None and buy_val > 0)
            else (
                sell_val
                if (sell_val is not None and sell_val > 0)
                else _as_float(r.get("price") if "price" in r else r.get("unit_price"))
            )
        )
        req_val = _as_float(
            r.get("req_items_cost")
            if "req_items_cost" in r
            else (r.get("req_cost") if "req_cost" in r else (r.get("reqCost") or r.get("required_items_cost")))
        )
        daily_isk_val = _as_float(
            r.get("daily_isk_30d")
            if "daily_isk_30d" in r
            else (r.get("daily_isk") if "daily_isk" in r else r.get("dailyIsk"))
        )
        vol_val = _as_float(
            r.get("daily_vol_30d")
            if "daily_vol_30d" in r
            else (r.get("daily_volume") if "daily_volume" in r else r.get("volume"))
        )
        build_cost_val = _as_float(r.get("build_cost") if "build_cost" in r else r.get("buildCost"))
        lp_cost_val = _as_float(r.get("lp_cost") if "lp_cost" in r else r.get("lpCost")) or 0.0
        isk_cost_val = _as_float(r.get("isk_cost") if "isk_cost" in r else r.get("iskCost")) or 0.0
        qty_val = _as_float(r.get("quantity")) or 1.0

        raw_offer_type = str(r.get("offer_type") or r.get("offerType") or "").strip().lower()
        is_bpc = raw_offer_type == "bpc" or bool(r.get("is_bpc"))
        offer_type = "bpc" if is_bpc else "item"
        offer_type_label = "蓝图造船" if is_bpc else "直接兑换"
        product_name = str(r.get("product_name") or r.get("productName") or item_name)
        product_qty_val = _as_float(r.get("product_qty") if "product_qty" in r else r.get("productQty")) or 1.0
        rev_mult = (product_qty_val * qty_val) if is_bpc else qty_val

        def _calc_isk_per_lp(unit_price: float | None, fee_rate: float | None = None) -> float | None:
            if unit_price is None or unit_price <= 0 or lp_cost_val <= 0:
                return None
            rate = tax_rate if fee_rate is None else fee_rate
            gross_rev = unit_price * rev_mult
            net_rev = gross_rev * (1.0 - rate)
            net_profit = net_rev - isk_cost_val - (req_val or 0.0) - (build_cost_val or 0.0)
            return round(net_profit / lp_cost_val, 2)

        broker_lvl = max(0, min(5, int(getattr(self, "_tax_broker", 5))))
        broker_rate = 0.0
        try:
            from core.eve_formulas import calc_broker_rate
            from core.skill_keys import BROKER_RELATIONS

            broker_rate = max(0.0, float(calc_broker_rate({BROKER_RELATIONS: broker_lvl}, market_data={}))) / 100.0
        except Exception:
            broker_rate = max(0.0, 0.03 - 0.003 * broker_lvl)

        # 按当前 price_mode 与税率动态重算净 ISK/LP（支持纯内存切买/卖价和税率）
        sell_isk_per_lp_val = _calc_isk_per_lp(sell_val)
        buy_isk_per_lp_val = _calc_isk_per_lp(buy_val)
        instant_isk_per_lp_val = _as_float(
            r.get("instant_isk_per_lp") if "instant_isk_per_lp" in r else r.get("instantIskPerLp")
        )
        if instant_isk_per_lp_val is None:
            instant_isk_per_lp_val = _calc_isk_per_lp(buy_val, fee_rate=tax_rate)
        order_isk_per_lp_val = _as_float(
            r.get("order_isk_per_lp") if "order_isk_per_lp" in r else r.get("orderIskPerLp")
        )
        if order_isk_per_lp_val is None:
            order_isk_per_lp_val = _calc_isk_per_lp(sell_val, fee_rate=tax_rate + broker_rate)
        isk_per_lp_val = _as_float(r.get("isk_per_lp") if "isk_per_lp" in r else r.get("iskPerLp"))
        if "sell_price" in r and price_val is not None and price_val > 0 and lp_cost_val > 0:
            recomputed = (
                buy_isk_per_lp_val
                if (price_mode == "buy" and buy_isk_per_lp_val is not None)
                else _calc_isk_per_lp(price_val)
            )
            if recomputed is not None:
                isk_per_lp_val = recomputed

        liquidity_score_val = _as_float(r.get("liquidity_score") if "liquidity_score" in r else r.get("liquidityScore"))
        if liquidity_score_val is None:
            base_rate = max(
                0.0, float(order_isk_per_lp_val if order_isk_per_lp_val is not None else (isk_per_lp_val or 0.0))
            )
            liquidity_score_val = base_rate * math.log10(max(1.0, float(daily_isk_val or 0.0)))

        isk_per_lp_text = _num(isk_per_lp_val)
        sell_isk_per_lp_text = _num(sell_isk_per_lp_val if sell_isk_per_lp_val is not None else isk_per_lp_val)
        buy_isk_per_lp_text = _num(buy_isk_per_lp_val if buy_isk_per_lp_val is not None else isk_per_lp_val)
        instant_isk_per_lp_text = _num(instant_isk_per_lp_val)
        order_isk_per_lp_text = _num(order_isk_per_lp_val)
        liquidity_score_text = _num(liquidity_score_val)
        req_text = _isk_compact(req_val) if req_val is not None else _DASH
        price_text = _isk_compact(price_val) if price_val is not None else _DASH
        return {
            "faction": faction_name,
            "factionName": faction_name,
            "corpId": corp_id,
            "corpName": corp_name,
            "isFavoriteCorp": corp_name in getattr(self, "_favorite_lp_corps", ()),
            "name": item_name,
            "itemName": item_name,
            "productName": product_name,
            "productQty": product_qty_val,
            "offerType": offer_type,
            "offerTypeLabel": offer_type_label,
            "buildCost": build_cost_val if build_cost_val is not None else 0.0,
            "buildCostText": _isk_compact(build_cost_val) if build_cost_val is not None else _DASH,
            "typeId": int(_as_float(r.get("type_id") or r.get("typeId")) or 0),
            "iskPerLp": isk_per_lp_val if isk_per_lp_val is not None else -999999999.0,
            "iskPerLpText": isk_per_lp_text,
            "sellIskPerLpText": sell_isk_per_lp_text,
            "buyIskPerLpText": buy_isk_per_lp_text,
            "instantIskPerLpText": instant_isk_per_lp_text,
            "orderIskPerLpText": order_isk_per_lp_text,
            "liquidityScore": float(liquidity_score_val or 0.0),
            "liquidityScoreText": liquidity_score_text,
            "lpCost": lp_cost_val,
            "lpCostText": _int_text(lp_cost_val),
            "iskCost": isk_cost_val,
            "iskCostText": _isk_compact(isk_cost_val),
            "reqCost": req_val if req_val is not None else 0.0,
            "reqCostText": req_text,
            "materialCostText": req_text,
            "price": price_val if price_val is not None else 0.0,
            "priceText": price_text,
            "marketPriceText": price_text,
            "sellPriceText": _isk_compact(sell_val) if sell_val is not None else price_text,
            "buyPriceText": _isk_compact(buy_val) if buy_val is not None else price_text,
            "dailyIsk": daily_isk_val if daily_isk_val is not None else 0.0,
            "dailyIskText": _isk_compact(daily_isk_val) if daily_isk_val is not None else _DASH,
            "volume": vol_val if vol_val is not None else 0.0,
            "volumeText": _int_text(vol_val),
        }

    def _apply_lp_memory_filter(self, *, sales_tax_pct: float | None = None) -> None:
        tax_pct = _calc_sales_tax_pct(self._tax_accounting) if sales_tax_pct is None else float(sales_tax_pct)
        tax_rate = max(0.0, tax_pct) / 100.0
        fac_filter = self._lp_selected_faction
        corp_filter = self._lp_selected_corp_id
        min_daily = self._lp_min_daily_isk
        offer_filter = self._lp_offer_type
        q_low = self._lp_search_query.lower()
        fav_set = set(self._favorite_lp_corps) if self._lp_fav_only else set()

        matched: list[dict[str, Any]] = []
        for r in self._lp_full_rows:
            if not isinstance(r, dict):
                continue
            cid = int(_as_float(r.get("corp_id") or r.get("corpId")) or 0)
            if corp_filter > 0 and cid != corp_filter:
                continue
            cname = str(r.get("corp_name") or r.get("corpName") or "")
            if self._lp_fav_only and cname not in fav_set:
                continue
            fname = str(r.get("faction") or r.get("faction_name") or r.get("factionName") or "")
            if fac_filter and fname != fac_filter:
                continue
            raw_ot = str(r.get("offer_type") or r.get("offerType") or "item").strip().lower()
            ot = "bpc" if (raw_ot == "bpc" or bool(r.get("is_bpc"))) else "item"
            if offer_filter in ("item", "bpc") and ot != offer_filter:
                continue
            d_isk = _as_float(r.get("daily_isk_30d") if "daily_isk_30d" in r else r.get("daily_isk")) or 0.0
            if min_daily > 0 and d_isk < min_daily:
                continue
            if q_low:
                hay = (
                    str(r.get("name") or r.get("item_name") or "").lower()
                    + " "
                    + str(r.get("en_name") or "").lower()
                    + " "
                    + cname.lower()
                    + " "
                    + fname.lower()
                    + " "
                    + str(r.get("product_name") or r.get("productName") or "").lower()
                )
                if q_low not in hay:
                    continue
            row_fmt = self._format_lp_row(r, price_mode=self._lp_price_mode, tax_rate=tax_rate)
            if row_fmt is not None:
                matched.append(row_fmt)

        if self._lp_sort_by == "liquidity":
            matched.sort(key=lambda x: (-float(x["liquidityScore"]), -float(x["iskPerLp"]), int(x["typeId"])))
        else:
            matched.sort(key=lambda x: (-float(x["iskPerLp"]), -float(x["dailyIsk"]), int(x["typeId"])))
        self._lp_rates = {
            "synced": self._lp_synced,
            "updated_at": self._lp_updated_at,
            "rows": matched[:200],
            "total_matched": len(matched),
        }

    def _apply_lp_rates(self, raw: dict[str, Any], *, is_full_load: bool = True) -> None:
        if not isinstance(raw, dict):
            raw = {}
        rows = [r for r in list(raw.get("rows") or []) if isinstance(r, dict)]
        if is_full_load:
            self._lp_full_rows = rows
            self._lp_updated_at = str(raw.get("updated_at") or raw.get("updatedAt") or "")
            self._lp_synced = bool(raw.get("synced", bool(rows)))

        # 始终优先使用全量 factions / corps 元数据，绝不因当前筛选结果为空或窄化而丢失其他军团
        raw_factions = raw.get("factions")
        if isinstance(raw_factions, list) and raw_factions:
            parsed_f = [
                str(f.get("faction") if isinstance(f, dict) else f)
                for f in raw_factions
                if (f.get("faction") if isinstance(f, dict) else f)
            ]
            if parsed_f:
                self._lp_full_factions = parsed_f
                self._lp_factions = list(parsed_f)
        elif is_full_load and rows:
            f_seen: list[str] = []
            for r in rows:
                fn = str(r.get("faction") or r.get("faction_name") or r.get("factionName") or "")
                if fn and fn not in f_seen:
                    f_seen.append(fn)
            if f_seen:
                self._lp_full_factions = f_seen
                self._lp_factions = list(f_seen)

        raw_corps = raw.get("corps")
        if isinstance(raw_corps, list) and raw_corps:
            parsed_corps: list[dict[str, Any]] = []
            for c in raw_corps:
                if not isinstance(c, dict):
                    continue
                cid = int(_as_float(c.get("corp_id") or c.get("corpId")) or 0)
                if cid <= 0:
                    continue
                parsed_corps.append(
                    {
                        "corpId": cid,
                        "corpName": str(c.get("corp_name") or c.get("corpName") or cid),
                        "faction": str(c.get("faction") or c.get("faction_name") or c.get("factionName") or ""),
                    }
                )
            if parsed_corps:
                sorted_corps = sorted(parsed_corps, key=lambda c: (c["faction"], c["corpName"], c["corpId"]))
                self._lp_full_corps = sorted_corps
                self._lp_corps = list(sorted_corps)
        elif is_full_load and rows and not self._lp_full_corps:
            corps_map: dict[int, dict[str, Any]] = {}
            for r in rows:
                cid = int(_as_float(r.get("corp_id") or r.get("corpId")) or 0)
                cname = str(r.get("corp_name") or r.get("corpName") or "")
                fname = str(r.get("faction") or r.get("faction_name") or r.get("factionName") or "")
                if cid > 0 and cid not in corps_map:
                    corps_map[cid] = {"corpId": cid, "corpName": cname or str(cid), "faction": fname}
            if corps_map:
                sorted_corps = sorted(corps_map.values(), key=lambda c: (c["faction"], c["corpName"], c["corpId"]))
                self._lp_full_corps = sorted_corps
                self._lp_corps = list(sorted_corps)

        self._apply_lp_memory_filter()

    def _apply_filtered_movers(self, raw: dict[str, Any]) -> None:
        def _fmt_list(items: list[dict]) -> list[dict]:
            out: list[dict] = []
            for m in (items or [])[:_MOVER_DISPLAY_CAP]:
                if not isinstance(m, dict):
                    continue
                chg_v = m.get("chg") if "chg" in m else m.get("chg_pct")
                daily_isk = (
                    m.get("daily_isk")
                    if "daily_isk" in m
                    else (m.get("dailyIsk") if "dailyIsk" in m else m.get("turnover"))
                )
                spread_v = (
                    m.get("net_spread_pct")
                    if "net_spread_pct" in m
                    else (m.get("spread_pct") if "spread_pct" in m else m.get("spreadPct"))
                )
                vol_ratio_v = m.get("volume_ratio") if "volume_ratio" in m else m.get("ratio")
                price_v = m.get("price")
                out.append(
                    {
                        "typeId": int(_as_float(m.get("typeId") or m.get("type_id")) or 0),
                        "name": str(m.get("name") or ""),
                        "priceText": _num(price_v),
                        "priceVal": float(_as_float(price_v) or 0.0),
                        "chgText": _chg_display_text(chg_v),
                        "chgVal": float(_as_float(chg_v) or 0.0),
                        "chgToken": _chg_token(chg_v),
                        "dailyIskText": str(m.get("dailyIskText") or _isk_compact(daily_isk)),
                        "dailyIskVal": float(_as_float(daily_isk) or 0.0),
                        "volumeText": _int_text(m.get("volume")),
                        "ratioText": _ratio(vol_ratio_v),
                        "volRatio": float(_as_float(vol_ratio_v) or 0.0),
                        "spreadText": _pct(spread_v),
                        "spreadVal": float(_as_float(spread_v) or 0.0),
                        "signalNote": str(m.get("signalNote") or m.get("signal_note") or m.get("note") or ""),
                    }
                )
            return out

        self._filtered_movers = {
            "gainers": _fmt_list(list(raw.get("gainers") or [])),
            "losers": _fmt_list(list(raw.get("losers") or [])),
            "spread_expanders": _fmt_list(list(raw.get("spread_expanders") or raw.get("spreadExpanders") or [])),
            "pullback_materials": _fmt_list(list(raw.get("pullback_materials") or raw.get("pullbackMaterials") or [])),
            "volume_spikes": _fmt_list(list(raw.get("volume_spikes") or raw.get("volumeSpikes") or [])),
            "net_spread_ops": _fmt_list(list(raw.get("net_spread_ops") or raw.get("netSpreadOps") or [])),
        }

    def _apply_affected_alerts(self, raw: list[dict]) -> None:
        out: list[dict] = []
        for a in (raw or [])[:_MOVER_DISPLAY_CAP]:
            raw_source = str(a.get("source") or "")
            source_label = _ALERT_SOURCE_LABELS.get(raw_source, "") or str(
                a.get("plan_name") or raw_source or "产线/机库"
            )
            chg_v = a.get("chg_pct") if "chg_pct" in a else (a.get("chg") if "chg" in a else a.get("chg_7d"))
            chg_num = _as_float(chg_v)
            chg_text = _DASH if chg_num is None else f"{chg_num:+.1f}%"
            impact_val = _as_float(a.get("impact_isk") if "impact_isk" in a else a.get("impact"))
            if impact_val is not None:
                sign = "+" if impact_val > 0 else ""
                impact_text = f"{sign}{_isk_compact(impact_val)} ISK"
            else:
                impact_text = str(a.get("impact") or a.get("note") or _DASH)
            out.append(
                {
                    "typeId": int(_as_float(a.get("typeId") or a.get("type_id")) or 0),
                    "name": str(a.get("name") or ""),
                    "source": raw_source,
                    "sourceLabel": source_label,
                    "sourceText": source_label,
                    "chgText": chg_text,
                    "chgToken": _chg_token(chg_v),
                    "impactText": impact_text,
                    "impactToken": _chg_token(impact_val if impact_val is not None else chg_v),
                }
            )
        self._affected_alerts = out

    def _apply_plan_cost_impacts(self, raw: list[dict]) -> None:
        def _signed_isk(val: float | None) -> str:
            if val is None:
                return _DASH
            sign = "+" if val > 0 else ""
            return f"{sign}{_isk_compact(val)} ISK"

        out: list[dict[str, Any]] = []
        for p in (raw or [])[:_MOVER_DISPLAY_CAP]:
            if not isinstance(p, dict):
                continue
            runs_val = _as_float(p.get("runs"))
            bom_delta = _as_float(p.get("bom_delta_isk") if "bom_delta_isk" in p else p.get("bomDeltaIsk"))
            bom_delta_pct = _as_float(p.get("bom_delta_pct") if "bom_delta_pct" in p else p.get("bomDeltaPct"))
            prod_delta = _as_float(p.get("product_delta_isk") if "product_delta_isk" in p else p.get("productDeltaIsk"))
            net_impact = _as_float(p.get("net_impact_isk") if "net_impact_isk" in p else p.get("netImpactIsk"))
            top_chg = _as_float(
                p.get("top_driver_chg_7d")
                if "top_driver_chg_7d" in p
                else (p.get("top_driver_chg_pct") if "top_driver_chg_pct" in p else p.get("topDriverChgPct"))
            )
            top_delta = _as_float(
                p.get("top_driver_delta_isk") if "top_driver_delta_isk" in p else p.get("topDriverDeltaIsk")
            )
            # 成本上涨是利空（红），成本下降是利好（绿）
            bom_token = (
                "TEXT_SECONDARY"
                if bom_delta is None or bom_delta == 0
                else ("ACCENT_RED" if bom_delta > 0 else "ACCENT_GREEN")
            )
            out.append(
                {
                    "planName": str(
                        p.get("product_name") or p.get("plan_name") or p.get("planName") or p.get("name") or _DASH
                    ),
                    "productTypeId": int(_as_float(p.get("product_type_id") or p.get("productTypeId")) or 0),
                    "runsText": str(p.get("runsText") or (f"{int(runs_val):,} 批" if runs_val is not None else _DASH)),
                    "bomDeltaText": str(p.get("bomDeltaText") or _signed_isk(bom_delta)),
                    "bomDeltaToken": str(p.get("bomDeltaToken") or bom_token),
                    "bomDeltaPctText": str(
                        p.get("bomDeltaPctText") or (_DASH if bom_delta_pct is None else f"{bom_delta_pct:+.1f}%")
                    ),
                    "productDeltaText": str(p.get("productDeltaText") or _signed_isk(prod_delta)),
                    "productDeltaToken": str(p.get("productDeltaToken") or _chg_token(prod_delta)),
                    "netImpactText": str(p.get("netImpactText") or _signed_isk(net_impact)),
                    "netImpactToken": str(p.get("netImpactToken") or _chg_token(net_impact)),
                    "topDriverName": str(p.get("top_driver_name") or p.get("topDriverName") or _DASH),
                    "topDriverTypeId": int(_as_float(p.get("top_driver_type_id") or p.get("topDriverTypeId")) or 0),
                    "topDriverChgText": str(
                        p.get("topDriverChgText") or (_DASH if top_chg is None else f"{top_chg:+.1f}%")
                    ),
                    "topDriverChgToken": str(p.get("topDriverChgToken") or _chg_token(top_chg)),
                    "topDriverDeltaText": str(p.get("topDriverDeltaText") or _signed_isk(top_delta)),
                }
            )
        self._plan_cost_impacts = out

    @Slot(str)
    def _on_load_failed(self, message: str) -> None:
        """整页读取失败（后端没落地/库坏了）：留空态 + 如实写状态，不装成功。"""
        self._loading = False
        self._load_worker = None
        self._status_text = f"读取本地数据失败：{message}"
        self.refreshStateChanged.emit()

    def _region_id(self) -> int:
        """本页用的区域 —— 计划 §6 决定指数**先只做 Jita**（其余中心快照只有 5–9 天）。

        取后端自己的 `JITA_RID`；服务还没落地（并行开发期）就退回
        `core.constants.TRADE_HUB_IDS["Jita"]` —— 两者本来就是同一个 region_id。
        """
        try:
            return int(_index_service().JITA_RID)
        except Exception:
            # 吞的是 ModuleNotFoundError（服务未落地）/ AttributeError（契约漂了）
            log.exception("读取大盘区域 id 失败，退回 Jita")
            return int(TRADE_HUB_IDS["Jita"])

    def _safe(self, what: str, load: Callable[[], Any], default: Any) -> Any:
        """跑一次后端读取；失败就退化成 `default` 并记日志。

        这里吞的是**读本地库/后端服务**这一类失败：`sqlite3.Error`（market.db 被写锁住、
        表还没建）、服务侧的 `ValueError`（样本天数不够算不出指数）以及后端尚未落地的
        `ModuleNotFoundError`/`AttributeError`。这些都不该让整页打不开 ——
        失败的那一块退化成空/`—`，其余照常显示，原因进日志。
        """
        try:
            return load()
        except Exception:
            log.exception("%s 失败", what)
            return default

    def _apply_indices(self, cards_raw: list[dict], series_raw: list[dict]) -> None:
        self._cards = [_card_view(raw) for raw in cards_raw]
        # 序列原始点位留一份（180 天），时间粒度筛选只**切点**，不重读库
        self._series_raw = list(series_raw or [])
        self._members_by_key = _members_by_key(series_raw)
        # 卡片副标题（构成 N 个成分 + 权重口径）与「怎么看」提示：成员数只有这里知道
        for card in self._cards:
            members = self._members_by_key.get(card["key"]) or []
            card["subtitle"], card["toolTipText"] = _card_meta(card["key"], len(members))
        self._rebuild_series()
        # 图例带上「现值 · 30 日涨跌」：五条线只看名字看不出各自在什么水平
        by_key = {card["key"]: card for card in self._cards}
        for line in self._series:
            card = by_key.get(line["key"]) or {}
            chg = _as_float(card.get("chg30"))
            line["note"] = card.get("valueText", _DASH) + ("" if chg is None else f" · 30日 {_pct(chg)}")
        # 选中的指数已经不在卡片里（数据/成分变了）→ 清掉，免得成员表停在旧篮子上
        if self._selected_key and self._selected_key not in {card["key"] for card in self._cards}:
            self._selected_key = ""
        for card in self._cards:
            card["selected"] = card["key"] == self._selected_key
        self._sync_members()

    def _rebuild_series(self) -> None:
        """按当前**时间粒度**切点并重建图例线（不发请求、不读库 —— 用户切粒度要瞬时）。

        用户口径：「如果我想看近 7 日或者近 30 天的，这个时间粒度没有筛选」。
        后端给的序列固定是 180 天，这里只按日期裁掉左边的点。
        """
        sliced: list[dict] = []
        days = self._range_days
        for item in self._series_raw or []:
            points = list(item.get("points") or [])
            if days and len(points) > days:
                points = points[-days:]
            sliced.append({**item, "points": points})
        self._series, self._ma7, self._x_labels = _series_views(sliced)
        # 明细条要「点哪一天就报哪一天」：MM-DD 标签不够，另存一份完整日期（与 x 序号对齐）
        self._series_dates = _longest_dates(sliced)
        # 基期说明：图上必须自己写出「100 从哪天开始」（用户问过），再补当前粒度
        base = min((card["baseDate"] for card in self._cards if card.get("baseDate") not in ("", _DASH)), default="")
        if base:
            self._base_note = f"基期 {base} = 100 · 当前显示最近 {days} 个交易日"
        else:
            self._base_note = f"当前显示最近 {days} 个交易日（还没有基期）"

    def _apply_movers(self, raw: list[dict]) -> None:
        labels = {card["key"]: card["label"] for card in self._cards}
        views = [_mover_view(row, labels) for row in raw]
        # 「合格成分」是可信的那一区（白名单准入 + 流动性门槛），「全市场」把噪音也放进来
        self._qualified = [row for row in views if row["qualified"]][:_MOVER_DISPLAY_CAP]
        self._market = [row for row in views if not row["qualified"]][:_MOVER_DISPLAY_CAP]
        if not views:
            self._movers_note = "没有异动数据 —— 先在顶栏「更新价格」补齐成交均价历史"
        else:
            self._movers_note = (
                f"窗口 {_MOVER_DAYS} 天 · 每区显示前 {_MOVER_DISPLAY_CAP} 条（共 {len(views)} 条）"
                " · 已过滤：日均成交 <5 件、近期成交 <2 天、价格双峰（这些没有参考价值）"
            )

    def _apply_breadth(self, breadth: dict, turnover: list[dict]) -> None:
        self._breadth = breadth
        self._turnover = turnover
        self._turnover_text = _turnover_text(self._turnover, self._breadth)
        self._adv_decl_text = _adv_decl_text(self._breadth)
        self._sync_divergence()
        # 诊断条要同时看指数与广度，放在两者都算完之后
        self._diagnosis = _diagnosis(self._cards, self._breadth, self._adv_decl_text)

    def _apply_status(self, raw: list[dict]) -> None:
        self._status_rows = [_status_view(row) for row in raw]
        self._status_hint = _status_hint(raw, self._region_id())

    def _sync_members(self) -> None:
        """成员表按**选中**的指数取；没选中就默认第一条（否则一进页面是一张空表）。"""
        key = self._selected_key or (self._cards[0]["key"] if self._cards else "")
        raw = self._members_by_key.get(key, [])
        self._members = [_member_view(row) for row in raw[:_MEMBER_CAP]]
        label = next((card["label"] for card in self._cards if card["key"] == key), key)
        if not raw:
            self._members_note = f"{label}：暂无成分数据（先在顶栏「更新价格」补齐成交均价历史）"
        elif len(raw) > _MEMBER_CAP:
            self._members_note = f"{label}：按权重显示前 {_MEMBER_CAP} 个，共 {len(raw)} 个成分"
        else:
            self._members_note = f"{label}：{len(raw)} 个成分"

    def _index_chg_pct(self) -> float | None:
        """量价背离要用的「指数涨跌」：选中那张卡用它的今日涨跌，没选就取五条线的均值。"""
        if self._selected_key:
            for card in self._cards:
                if card["key"] == self._selected_key:
                    return _as_float(card.get("chg1"))
        values = [float(card["chg1"]) for card in self._cards if card.get("chg1") is not None]
        return sum(values) / len(values) if values else None

    def _sync_divergence(self) -> None:
        self._divergence_text, self._divergence_token = _divergence(self._index_chg_pct(), self._turnover)

    # ═══════════════════════════════════════════════════════
    #  物品行 → 传导链抽屉 / 行右键菜单
    # ═══════════════════════════════════════════════════════

    def _row_of(self, section: str, row: int) -> dict | None:
        """「哪个区 + 第几行」→ 行数据；越界或没有行返回 `None`。

        三张表共用一份：篮子成员表（`member`）与异动榜两区（`qualified` / `market`）。
        区名不是 `member` / `qualified` 时按全市场处理 —— 与 `openMover` 的既有口径一致
        （它原先只认 `qualified`，其余一律当全市场）。
        """
        if section == "member":
            rows = self._members
        elif section == "qualified":
            rows = self._qualified
        else:
            rows = self._market
        if not 0 <= row < len(rows):
            return None
        return rows[row]

    @Slot(str, int)
    def openMover(self, section: str, row: int) -> None:
        """点异动行：右侧抽屉显示该物品的建议与 BOM 传导链（`section` 是 `qualified` / `market`）。"""
        mover = self._row_of(section, row)
        if mover is None:
            return
        self._open_detail(int(mover["typeId"]), str(mover["name"]))

    @Slot(int)
    def openMember(self, index: int) -> None:
        """点**篮子成员行**：开同一个右侧抽屉。

        用户口径：「大盘页每行物品都能点出挂单建议」—— 成员表原先点了没反应，
        而它恰恰是「这条线是谁在拉/在拖」的入口，看到某个成分异动就想点开看它的
        上游材料与挂单建议。
        """
        member = self._row_of("member", index)
        if member is None:
            return
        self._open_detail(int(member["typeId"]), str(member["name"]))

    def _open_detail(self, type_id: int, name: str) -> None:
        """抽屉的唯一装配路径（成员行 / 异动行共用）。

        先把抽屉开出来并立刻 `detailChanged`（读得慢也知道点到了），再读传导链与建议。
        """
        self._detail_open = True
        self._detail_title = str(name)
        self._detail_type_id = int(type_id or 0)
        self._detail_status = "正在读本地数据…"
        self._detail_rows = []
        self._detail_ref_lines = []
        self._advice = dict(_EMPTY_ADVICE)
        self.detailRefLinesChanged.emit()
        self.detailChanged.emit()

        raw = self._safe(
            "读取 BOM 传导链",
            lambda: list(
                _chain_service().get_transmission_chain(type_id, depth=_CHAIN_DEPTH, region_id=self._region_id())
            ),
            [],
        )
        self._detail_rows = [_chain_view(row_) for row_ in raw]
        self._detail_status = _detail_note(raw)
        self._advice = self._load_advice(type_id)
        self._detail_ref_lines = self._load_industrial_anchors(type_id)
        self.detailRefLinesChanged.emit()
        # 走势图与传导链共用同一个抽屉：点开任意物品行都要能看「它自己」的价格曲线
        self._load_item_history(type_id, name)
        self.detailChanged.emit()

    # ── 行右键菜单 ──────────────────────────────────────────

    @Slot(str, int)
    def copyName(self, section: str, row: int) -> None:
        """右键「复制名称」：把这一行的物品名写进剪贴板。"""
        data = self._row_of(section, row)
        if data is None:
            return
        name = str(data.get("name") or "")
        if not name:
            # 不拿空串覆盖剪贴板（同 `manufacturable_items_bridge.copyBlueprintName` 的口径）
            self._set_action_status("这一行没有名称可复制")
            return
        QGuiApplication.clipboard().setText(name)
        self._set_action_status(f"已复制名称: {name}")

    def _insert_watchlist_item(self, type_id: int, name: str) -> None:
        tid = int(type_id or 0)
        label = str(name or tid)
        if tid <= 0:
            return
        try:
            wm = _watchlist_service()
            add_fn = getattr(wm, "add_item", None) or getattr(wm, "add_to_watchlist", None)
            if not callable(add_fn):
                raise RuntimeError("watchlist_manager 缺少添加关注接口")
            try:
                new_id = int(add_fn(tid, region_id=self._region_id()) or 0)
            except TypeError:
                new_id = int(add_fn(tid) or 0)
        except Exception as ex:
            # 吞的是 user.db 写失败（被写锁住 / 表还没建）与 market_prices 读失败：
            # 右键动作必须让用户知道成没成，不能静默失败
            log.exception("加入关注列表失败 type_id=%s", tid)
            self._set_action_status(f"加入关注列表失败：{ex}")
            return
        if new_id > 0:
            self._refresh_watched_ids(emit=False)
            if self._watched_ids is not None and tid not in self._watched_ids:
                self._watched_ids.append(tid)
            self.watchlistChanged.emit()
            self._set_action_status(f"已加入关注列表：{label}")
        else:
            self._set_action_status(f"加入关注列表失败：「{label}」没有写进关注表")

    @Slot(int, str)
    def addToWatchlistById(self, type_id: int, name: str = "") -> None:
        """按 type_id 与可选名称加入关注列表，并同步 watchedIds。"""
        self._insert_watchlist_item(int(type_id or 0), str(name or type_id or ""))

    @Slot(int)
    @Slot(str, int)
    def addToWatchlist(self, section_or_type_id: str | int, row: int | None = None) -> None:
        """加入关注列表：支持 `(typeId)` 或右键 `(section, row)` 两种调用签名。

        物品已经关注过时服务返回已存在的行 id（同样是成功），所以只有 id ≤ 0 才算失败。
        """
        if row is None:
            type_id = int(section_or_type_id or 0)
            name = str(type_id)
            if type_id <= 0:
                return
        else:
            data = self._row_of(str(section_or_type_id), int(row))
            if data is None:
                return
            type_id = int(data.get("typeId") or 0)
            name = str(data.get("name") or type_id)
        self._insert_watchlist_item(type_id, name)

    @Slot(str, int)
    def addToPlan(self, section: str, row: int) -> None:
        """右键「加入制造列表」：先确认这一行**是产物**，再落一条计划。

        成员表里的矿物（如三钛合金）不是产物 —— 服务侧没有它的制造蓝图，
        插进制造列表只会得到一条永远开不了工的计划。所以先查蓝图仓储，
        没有蓝图就把原因写进状态栏；落库失败（`insert_plan` 抛错）同样如实回报。
        """
        data = self._row_of(section, row)
        if data is None:
            return
        type_id = int(data.get("typeId") or 0)
        name = str(data.get("name") or type_id)
        try:
            blueprint = _blueprint_repo().get_blueprint_for_product(type_id)
        except Exception as ex:
            # 吞的是蓝图库读失败（blueprint.db 打不开 / 表还没建）—— 报原因，不当作成功
            log.exception("查询制造蓝图失败 type_id=%s", type_id)
            self._set_action_status(f"加入制造列表失败：{ex}")
            return
        if blueprint is None:
            self._set_action_status(f"「{name}」不是制造产物（没有制造蓝图），不能加入制造列表")
            return
        try:
            _add_to_plan(type_id, name)
        except Exception as ex:
            log.exception("加入制造列表失败 type_id=%s", type_id)
            self._set_action_status(f"加入制造列表失败：{ex}")
            return
        self._set_action_status(f"已加入制造列表：{name}（默认 1 批 × 1 并行，参数可在制造页调整）")

    @Slot(int, str, result=bool)
    def toggleWatchlistById(self, type_id: int, name: str = "") -> bool:
        """一键切换关注状态（已关注则取消关注，未关注则加入关注，同步 watchedIds）。"""
        tid = int(type_id or 0)
        label = str(name or tid)
        if tid <= 0:
            return False
        try:
            wm = _watchlist_service()
            rows = list(wm.get_watchlist() or []) if hasattr(wm, "get_watchlist") else []
            existing = [
                r
                for r in rows
                if int(r.get("type_id") or 0) == tid
                and int(r.get("region_id") or self._region_id()) == self._region_id()
            ]
            if not existing:
                existing = [r for r in rows if int(r.get("type_id") or 0) == tid]
            if existing:
                remove_fn = getattr(wm, "remove_from_watchlist", None) or getattr(wm, "remove_item", None)
                if not callable(remove_fn):
                    raise RuntimeError("watchlist_manager 缺少移除关注接口")
                for row in existing:
                    rid = int(row.get("id") or 0)
                    if rid > 0:
                        remove_fn(rid)
                self._refresh_watched_ids(emit=False)
                if self._watched_ids is not None:
                    self._watched_ids = [x for x in self._watched_ids if x != tid]
                self.watchlistChanged.emit()
                self._set_action_status(f"已取消关注：{label}")
                return True
            self._insert_watchlist_item(tid, label)
            return True
        except Exception as ex:
            log.exception("切换关注状态失败 type_id=%s", tid)
            self._set_action_status(f"切换关注状态失败：{ex}")
            return False

    @Slot(int, str, result=bool)
    def addToPlanById(self, type_id: int, name: str = "") -> bool:
        """一键将该物品加入制造计划列表（复用现有蓝图校验与 _add_to_plan 逻辑）。"""
        tid = int(type_id or 0)
        label = str(name or tid)
        if tid <= 0:
            return False
        try:
            blueprint = _blueprint_repo().get_blueprint_for_product(tid)
        except Exception as ex:
            log.exception("查询制造蓝图失败 type_id=%s", tid)
            self._set_action_status(f"加入制造列表失败：{ex}")
            return False
        if blueprint is None:
            self._set_action_status(f"「{label}」不是制造产物（没有制造蓝图），不能加入制造列表")
            return False
        try:
            _add_to_plan(tid, label)
        except Exception as ex:
            log.exception("加入制造列表失败 type_id=%s", tid)
            self._set_action_status(f"加入制造列表失败：{ex}")
            return False
        self._set_action_status(f"已加入制造列表：{label}（默认 1 批 × 1 并行，参数可在制造页调整）")
        return True

    def _set_action_status(self, text: str) -> None:
        """把行操作的结果写进页面状态栏（`statusText`）—— 成功与失败都要说清。"""
        self._status_text = str(text)
        self.refreshStateChanged.emit()

    def _load_advice(self, type_id: int) -> dict:
        """取该物品的挂单/卖单建议（带大盘方向修正）。

        `trend_30d` 用 **CPI 的近 30 天涨跌** —— 它就是「成品端在涨还是跌」，与诊断条同源；
        没有 CPI 数据就给 `None`（服务侧会跳过那句大盘话术）。
        """
        trend: float | None = None
        for card in self._cards:
            if card["key"] == "cpi":
                trend = _as_float(card.get("chg30"))
        raw = self._safe(
            "读取交易建议",
            lambda: dict(_advice_service().get_trade_advice(type_id, self._region_id(), trend_30d=trend)),
            {},
        )
        return _advice_view(raw or {})

    @Slot()
    def closeDetail(self) -> None:
        """关抽屉。"""
        if not self._detail_open:
            return
        self._detail_open = False
        self._detail_type_id = 0
        self._detail_rows = []
        self._detail_status = ""
        self._advice = dict(_EMPTY_ADVICE)
        self.detailChanged.emit()

    # ═══════════════════════════════════════════════════════
    #  「刷新指数」（后台线程）
    # ═══════════════════════════════════════════════════════

    @Slot()
    def on_shown(self) -> None:
        """外壳把本页切到前台时的钩子（`ui_qml/monitor_page.py` 的转发器会调两个桥）。

        只重读一遍本地数据（`refresh`）—— 切回来该看到新的，且都是本地库的快照读，
        不同步做重活。

        ⚠️ **不**在这里自动跑 `refreshIndex()`：那要聚合几十万行 `price_history`，
        每次切页都来一遍是浪费（用户手上有「刷新指数」按钮，空态文案也指着它）；
        更要紧的是测试/首次运行时它会对 market.db 产生真实写入副作用。
        首次打开若指数物化表是空的，页面会显示「点右上『刷新指数』」。
        """
        self.refresh()

    @Slot()
    def dismissGuide(self) -> None:
        """关掉首次使用引导，并**落盘**（用户口径：「这个初始提示每次开启都会显示」）。

        与「置顶」那种只对本次会话有效的开关不同：引导是「学会一次就够」的东西，
        下次启动不该再弹。落盘位置与「可制造物品」窗口的设置同目录（`paths.data_dir()`）。
        """
        if not self._guide_visible:
            return
        self._guide_visible = False
        self.guideChanged.emit()
        try:
            payload = _read_settings()
            payload["guide_dismissed"] = True
            _write_settings(payload)
        except Exception:
            # 吞的是「写设置文件」这类失败（磁盘只读/路径不可用）—— 引导下次还会弹，
            # 但不该因此影响页面使用
            log.exception("保存大盘页设置失败（引导下次仍会显示）")

    @Slot(int)
    def setRangeIndex(self, index: int) -> None:
        """切折线图的时间粒度（近 7/30/90/180 天）—— 只切已加载的点，不重读库。"""
        if not 0 <= index < len(RANGE_OPTIONS) or index == self._range_index:
            return
        self._range_index = int(index)
        self._range_days = RANGE_OPTIONS[self._range_index]
        # 粒度也落盘（下次打开还是这个粒度）；失败只记日志，不影响切换
        try:
            settings = _read_settings()
            settings["range_index"] = self._range_index
            _write_settings(settings)
        except Exception:
            log.exception("保存折线粒度失败")
        self._rebuild_series()
        self._sync_selected_chain()
        # 图例的「现值 · 30 日涨跌」在重建后要重新贴上
        by_key = {card["key"]: card for card in self._cards}
        for line in self._series:
            card = by_key.get(line["key"]) or {}
            chg = _as_float(card.get("chg30"))
            line["note"] = card.get("valueText", _DASH) + ("" if chg is None else f" · 30日 {_pct(chg)}")
        self.dataChanged.emit()

    @Slot(int, result=dict)
    def pointDetail(self, index: int) -> dict:
        """主图上钉住第 index 天 → 明细条的数据（日期 + 各指数的点位与 1/7/30 日涨跌）。

        口径：点位是**指数自身**（基期=100）的值；涨跌按同一序列的前第 N 个点算百分比。
        开了「7 日均线」也只报原始点位 —— 均线是平滑结果，拿它当「那一天的真实值」会骗人。
        """
        idx = int(index)
        if idx < 0 or not self._series:
            return {}
        date = self._series_dates[idx] if idx < len(self._series_dates) else ""
        rows: list[dict] = []
        for line in self._series:
            points = line.get("points") or []
            if idx >= len(points):
                continue
            value = _as_float(points[idx].get("y"))
            chg1 = _change_at(points, idx, 1)
            chg7 = _change_at(points, idx, 7)
            chg30 = _change_at(points, idx, 30)
            rows.append(
                {
                    "key": str(line.get("key") or ""),
                    "label": str(line.get("label") or line.get("key") or ""),
                    "token": str(line.get("token") or ""),
                    "valueText": _num(value),
                    "chg1Text": _pct(chg1),
                    "chg1Token": _chg_token(chg1),
                    "chg7Text": _pct(chg7),
                    "chg7Token": _chg_token(chg7),
                    "chg30Text": _pct(chg30),
                    "chg30Token": _chg_token(chg30),
                }
            )
        return {"date": date, "shortDate": _short_date(date), "rows": rows}

    @Slot(int, int, result=dict)
    def rangeStats(self, fromIndex: int, toIndex: int) -> dict:
        """主图上框选一段 → 区间统计（起止日期 + 各指数的涨跌 / 最高 / 最低 / 波动幅度）。

        口径（与 `pointDetail` 同一套序列）：
          * 数据用**当前显示窗口**的 `_series`，日期取与点一一对应的 `_series_dates`；
          * 区间统计用**原始点位**，不是 7 日均线 —— 均线是平滑结果，拿它算最高/最低
            会把波动抹平（与 `pointDetail` 只报原始点位同一条理由）；
          * `days` 是区间内的**交易日个数**（`to − from + 1`），不是日历天；
          * 涨跌 = (末点 / 首点 − 1) × 100，首点为 0 或区间内不足 2 点 → `—`；
          * 波动幅度 = (最高 − 最低) / 最低，最低为 0 → `—`。

        下标先夹到 `[0, len-1]` 并保证 `from <= to`（越界/反向不报错，按最近的有效端点算）；
        完全没有序列（没加载/空态）才返回 `{"ok": False, "rows": []}`。
        """
        if not self._series or not self._series_dates:
            return {"ok": False, "rows": []}
        last = len(self._series_dates) - 1
        start = max(0, min(last, fromIndex))
        end = max(0, min(last, toIndex))
        if start > end:
            start, end = end, start
        rows: list[dict] = []
        for line in self._series:
            points = list(line.get("points") or [])[start : end + 1]
            values = [value for value in (_as_float(point.get("y")) for point in points) if value is not None]
            high = max(values) if values else None
            low = min(values) if values else None
            # 末点对首点：`back` 取整段长度；不足 2 点时 `_change_at` 自己返回 None
            chg = _change_at(points, len(points) - 1, len(points) - 1)
            # 波动幅度看最高/最低的相对差：首末涨跌为 0 的一段也可能上下大幅震荡
            spread = None if high is None or low is None or low == 0 else (high - low) / low
            rows.append(
                {
                    "key": str(line.get("key") or ""),
                    "label": str(line.get("label") or line.get("key") or ""),
                    "token": str(line.get("token") or ""),
                    "chgText": _pct(chg),
                    "chgToken": _chg_token(chg),
                    "highText": _num(high),
                    "lowText": _num(low),
                    "rangeText": _share(spread),
                }
            )
        return {
            "ok": True,
            "fromDate": str(self._series_dates[start]),
            "toDate": str(self._series_dates[end]),
            "days": end - start + 1,
            "rows": rows,
        }

    @Slot(int)
    def setChartHeight(self, height: int) -> None:
        """记住主图高度（拖动松手时调一次；拖动过程中别写盘）。"""
        value = _clamp_chart_height(height)
        if value == self._chart_height:
            return
        self._chart_height = value
        try:
            settings = _read_settings()
            settings["chart_height"] = value
            _write_settings(settings)
        except Exception:
            # 吞的是「写设置文件」失败（磁盘只读/路径不可用）：下次打开回默认高度，不该影响用图
            log.exception("保存图表高度失败（下次打开恢复默认高度）")
        self.chartChanged.emit()

    @Slot(int)
    def setItemHistoryRange(self, index: int) -> None:
        """切抽屉里物品走势的时间粒度（只切已读到的点，不重读库）。"""
        idx = max(0, min(len(ITEM_RANGE_DAYS) - 1, int(index)))
        if idx == self._item_range_index:
            return
        self._item_range_index = idx
        try:
            settings = _read_settings()
            settings["item_range_index"] = idx
            _write_settings(settings)
        except Exception:
            log.exception("保存物品走势粒度失败")
        self._rebuild_item_history()
        self.detailChanged.emit()

    def _load_item_history(self, type_id: int, name: str) -> None:
        """读一次该物品的 price_history（单 type ≤180 行，毫秒级，不必开线程）。"""
        self._item_name = str(name)
        self._item_raw = []
        try:
            from services.database_manager import get_db

            with get_db().connect("mkt") as conn:
                if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='price_history'").fetchone():
                    rows = conn.execute(
                        "SELECT date, average, highest, lowest, volume FROM price_history "
                        "WHERE type_id = ? AND region_id = ? ORDER BY date ASC",
                        (int(type_id), self._region_id()),
                    ).fetchall()
                    self._item_raw = [
                        (str(d), float(avg or 0.0), float(vol or 0.0), float(hi or avg or 0.0), float(lo or avg or 0.0))
                        for d, avg, hi, lo, vol in rows
                    ]
        except Exception:
            log.debug("读取物品高低价历史失败，退回 read_history", exc_info=True)
        if not self._item_raw:
            try:
                from services.price_history import read_history

                raw = list(read_history(int(type_id), self._region_id()) or [])
                self._item_raw = [
                    (str(d), float(avg or 0.0), float(vol or 0.0), float(avg or 0.0), float(avg or 0.0))
                    for d, avg, vol in raw
                ]
            except Exception:
                log.exception("读取物品成交历史失败：%s", name)
                self._item_raw = []
        self._rebuild_item_history()

    def _rebuild_item_history(self) -> None:
        """按当前粒度切物品走势的点（与主图 _rebuild_series 同构）。"""
        days = ITEM_RANGE_DAYS[self._item_range_index]
        rows = self._item_raw[-days:] if days > 0 else list(self._item_raw)
        prices: list[dict] = []
        volumes: list[dict] = []
        band: list[dict] = []
        vol_bars: list[float] = []
        candles: list[dict] = []
        labels: list[str] = []
        prev_close: float | None = None
        for i, row in enumerate(rows):
            day = str(row[0])
            avg = float(row[1])
            vol = float(row[2])
            hi = float(row[3]) if len(row) > 3 else avg
            lo = float(row[4]) if len(row) > 4 else avg
            op = prev_close if (prev_close is not None and prev_close > 0) else avg
            chg_pct = ((avg / prev_close - 1.0) * 100.0) if (prev_close is not None and prev_close > 0) else 0.0
            prev_close = avg
            prices.append({"x": i, "y": avg})
            volumes.append({"x": i, "y": vol})
            band.append({"hi": hi, "lo": lo})
            vol_bars.append(vol)
            candles.append(
                {
                    "date": day,
                    "open": op,
                    "close": avg,
                    "high": max(hi, op, avg),
                    "low": min(lo, op, avg),
                    "volume": vol,
                    "turnover": avg * vol,
                    "chg_pct": chg_pct,
                }
            )
            labels.append(_short_date(day))
        self._item_history = [{"label": "成交均价", "token": "PRIMARY", "points": prices, "note": ""}] if prices else []
        self._item_volume = (
            [{"label": "成交量", "token": "ACCENT_CYAN", "points": volumes, "note": ""}] if volumes else []
        )
        self._item_price_band = band
        self._item_volume_bars = vol_bars
        self._item_candles = candles
        self._item_labels = labels
        ref_lines: list[dict] = []
        buy_p = _as_float(self._advice.get("buyPrice"))
        sell_p = _as_float(self._advice.get("sellPrice"))
        if buy_p is not None and buy_p > 0:
            ref_lines.append({"value": buy_p, "label": f"买一 {_num(buy_p)}", "color": _contrast_color("ACCENT_GREEN")})
        if sell_p is not None and sell_p > 0:
            ref_lines.append({"value": sell_p, "label": f"卖一 {_num(sell_p)}", "color": _contrast_color("ACCENT_RED")})
        self._item_ref_lines = ref_lines
        if rows:
            self._item_note = f"{self._item_name} · 成交均价（含高低带/成交量）· 最近 {len(rows)} 个交易日"
        else:
            self._item_note = f"{self._item_name}：本地没有成交历史（先在顶栏「更新价格」）"

    @Slot()
    def refreshChains(self) -> None:
        """快速刷新产业链物化缓存（只跑 `refresh_chain_daily`，不触碰 74 万行 MER 5 指数重算）。"""
        if self._chain_busy:
            return
        self._chain_busy = True
        self._status_text = "正在刷新产业链物化缓存…"
        self.refreshStateChanged.emit()

        from ui_qml.workers.trade_workers import spawn

        worker = ChainRefreshWorker(self._region_id(), barometer_days=self._barometer_days)
        self._chain_worker = worker
        worker.chains_ready_signal.connect(self._on_chains_ready)
        worker.barometer_ready_signal.connect(self._on_barometer_ready)
        worker.finished_signal.connect(self._on_chains_refreshed)
        worker.failed_signal.connect(self._on_chains_failed)
        spawn(worker)

    @Slot(object)
    def _on_barometer_ready(self, baro: object) -> None:
        if isinstance(baro, dict) and baro:
            self._apply_barometer(baro)
            self.dataChanged.emit()

    @Slot()
    def _on_chains_refreshed(self) -> None:
        self._chain_busy = False
        self._chain_worker = None
        self._status_text = "就绪"
        self.refreshStateChanged.emit()

    @Slot(str)
    def _on_chains_failed(self, message: str) -> None:
        self._chain_busy = False
        self._chain_worker = None
        self._status_text = f"刷新产业链失败：{message}"
        self.refreshStateChanged.emit()

    @Slot()
    def refreshIndex(self) -> None:
        """顶部「刷新指数」（宏观 MER 视图）：重算 `market_index_daily` 物化表（QThread，不卡 UI）。"""
        if self._busy:
            return
        self._busy = True
        self._status_text = "正在重算宏观 MER 5 大指数…"
        self.refreshStateChanged.emit()

        from ui_qml.workers.trade_workers import spawn

        worker = IndexRefreshWorker(self._region_id())
        self._worker = worker
        worker.chains_ready_signal.connect(self._on_chains_ready)
        worker.finished_signal.connect(self._on_index_refreshed)
        worker.failed_signal.connect(self._on_index_failed)
        spawn(worker)

    @Slot(object)
    def _on_chains_ready(self, chains: object) -> None:
        """`IndexRefreshWorker` / `ChainRefreshWorker` 算完产业链日线后立即刷新 UI。"""
        if isinstance(chains, list) and chains:
            self._apply_chains(chains)
            self.dataChanged.emit()

    def _on_index_refreshed(self, written: int) -> None:
        self._busy = False
        # 重算完成 → 强制重读一次（绕开 `_REFRESH_TTL_S`：物化表刚变，缓存必须作废）
        self.refresh(force=True)
        self._status_text = f"指数已重算（写入 {written} 行日指数）· 就绪"
        self.refreshStateChanged.emit()

    def _on_index_failed(self, message: str) -> None:
        self._busy = False
        self._status_text = f"重算指数失败：{message}"
        self.refreshStateChanged.emit()

    # ── Track 2 新增：同步总线 / 工业锚点 / Multibuy / LP 增强 / 0-Token AI 预警 ──

    def _active_hangar_id(self) -> int | None:
        try:
            ai_bridge = getattr(self._shell, "_ai_bridge", None)
            if ai_bridge is not None:
                hid = int(getattr(ai_bridge, "_hangar_id", 0) or 0)
                if hid > 0:
                    return hid
            from services import inventory_manager

            hangars = list(inventory_manager.get_hangars() or [])
            if hangars and isinstance(hangars[0], dict):
                hid = int(hangars[0].get("id") or 0)
                return hid if hid > 0 else None
        except Exception:
            pass
        return None

    def _on_sync_event(self, domains: Any = None, generation: int = 0) -> None:
        """响应 data_sync_service 的同步完成事件（可能来自后台线程，仅发射 Queued 信号回主线程）。"""
        try:
            self._syncEventArrived.emit(domains, int(generation or 0))
        except RuntimeError:
            pass

    @Slot(object, int)
    def _apply_sync_event(self, domains: Any = None, generation: int = 0) -> None:
        """在 Qt 主线程安全失效内存缓存并刷新页面与 0-Token 预警。"""
        _ = domains
        gen = int(generation or 0)
        self._cache_generation = max(self._cache_generation + 1, gen)
        self._kline_cache.clear()
        self._catalog_search_cache.clear()
        self.refresh(True)
        self.refreshAiAlerts()

    def _load_industrial_anchors(self, type_id: int) -> list[dict[str, Any]]:
        tid = int(type_id or 0)
        if tid <= 0:
            return []
        try:
            chain_svc = _chain_service()
            fn = getattr(chain_svc, "get_item_industrial_anchors", None)
            if not callable(fn):
                return []
            hangar_id = self._active_hangar_id()
            try:
                res = fn(tid, region_id=self._region_id(), hangar_id=hangar_id)
            except TypeError:
                res = fn(tid, self._region_id(), hangar_id)
            if isinstance(res, list):
                return [x for x in res if isinstance(x, dict)]
            if isinstance(res, dict):
                lines = res.get("ref_lines") or res.get("refLines") or []
                return [x for x in lines if isinstance(x, dict)]
        except Exception:
            log.debug("读取工业成本/持仓锚点失败 type_id=%s", tid, exc_info=True)
        return []

    def _resolve_item_name(self, type_id: int) -> str:
        tid = int(type_id or 0)
        if tid <= 0:
            return ""
        for collection in (
            self._lp_full_rows,
            self._chain_catalog_rows,
            self._chain_components,
            self._qualified,
            self._market,
            self._members,
        ):
            for row in collection or []:
                if not isinstance(row, dict):
                    continue
                rtid = int(_as_float(row.get("typeId") or row.get("type_id")) or 0)
                if rtid == tid:
                    name = str(row.get("name") or row.get("itemName") or row.get("item_name") or "").strip()
                    if name:
                        return name
        try:
            from core.container import get_container

            db = get_container().db
            getter = getattr(db, "get_item_name", None)
            if callable(getter):
                name = str(getter(tid) or "").strip()
                if name:
                    return name
        except Exception:
            pass
        return str(tid)

    @Slot(int, int, result=str)
    def copyMultibuyById(self, type_id: int, qty: int = 1) -> str:
        """按 type_id 生成 EVE 多重购买文本（`<名称> <数量>`）并写入剪贴板。"""
        tid = int(type_id or 0)
        if tid <= 0:
            return ""
        safe_qty = max(1, int(qty or 1))
        name = self._resolve_item_name(tid)
        text = f"{name} {safe_qty}"
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(text)
        self._set_action_status(f"已复制 Multibuy：{text}")
        return text

    @Slot(str, result=str)
    def copyMultibuyText(self, text: str) -> str:
        """将多行 EVE 多重购买文本写入剪贴板并提示用户。"""
        clean = str(text or "").strip()
        if not clean:
            self._set_action_status("没有可复制的 Multibuy 内容")
            return ""
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(clean)
        line_count = len([ln for ln in clean.splitlines() if ln.strip()])
        self._set_action_status(f"已复制 Multibuy（{line_count} 行）")
        return clean

    @Slot(int, int, result="QVariantMap")
    def getLpBpcBreakdown(self, bpc_type_id: int, runs: int = 1) -> dict[str, Any]:
        """调用 bom_cost_engine.get_bpc_material_gaps 获取 LP BPC 造船材料与机库缺口明细。"""
        tid = int(bpc_type_id or 0)
        safe_runs = max(1, int(runs or 1))
        if tid <= 0:
            return {"ok": False, "items": [], "note": "无效蓝图 ID"}
        try:
            from services import bom_cost_engine

            fn = getattr(bom_cost_engine, "get_bpc_material_gaps", None)
            if not callable(fn):
                return {"ok": False, "items": [], "note": "后端尚未提供 get_bpc_material_gaps"}
            hangar_id = self._active_hangar_id()
            try:
                res = fn(tid, hangar_id=hangar_id, region_id=self._region_id(), runs=safe_runs)
            except TypeError:
                res = fn(tid, hangar_id, self._region_id(), safe_runs)
            if isinstance(res, dict):
                return res
            return {"ok": True, "items": list(res or [])}
        except Exception as exc:
            log.debug("读取 LP BPC 材料缺口失败 type_id=%s", tid, exc_info=True)
            return {"ok": False, "items": [], "note": f"读取失败：{exc}"}

    @staticmethod
    def _favorite_lp_corps_path() -> str:
        return os.path.join(data_dir(), "lp_favorite_corps.json")

    def _load_favorite_lp_corps(self) -> list[str]:
        raw = _read_json(self._favorite_lp_corps_path())
        items = raw.get("corps") if isinstance(raw, dict) else []
        if not isinstance(items, list):
            return []
        return [str(x).strip() for x in items if str(x or "").strip()]

    def _save_favorite_lp_corps(self) -> None:
        try:
            _atomic_write_json(self._favorite_lp_corps_path(), {"corps": list(self._favorite_lp_corps)})
        except Exception:
            log.debug("保存收藏 LP 军团列表失败", exc_info=True)

    @Slot(str)
    def toggleFavoriteLpCorp(self, corp_name: str) -> None:
        """收藏或取消收藏指定 LP 军团并落盘。"""
        name = str(corp_name or "").strip()
        if not name:
            return
        if name in self._favorite_lp_corps:
            self._favorite_lp_corps = [c for c in self._favorite_lp_corps if c != name]
        else:
            self._favorite_lp_corps = [*self._favorite_lp_corps, name]
        self._save_favorite_lp_corps()
        self.favoriteLpCorpsChanged.emit()
        self._apply_lp_memory_filter()
        self.lpChanged.emit()

    @Slot(bool)
    def setLpFavOnly(self, enabled: bool) -> None:
        """切换「仅显示收藏军团」开关。"""
        flag = bool(enabled)
        if flag == self._lp_fav_only:
            return
        self._lp_fav_only = flag
        self.lpFavOnlyChanged.emit()
        self._apply_lp_memory_filter()
        self.lpChanged.emit()

    @Slot(str)
    def setLpSortBy(self, sort_by: str) -> None:
        """切换 LP 排序模式（'isk_per_lp' | 'liquidity'）。"""
        mode = "liquidity" if str(sort_by or "").strip().lower() == "liquidity" else "isk_per_lp"
        if mode == self._lp_sort_by:
            return
        self._lp_sort_by = mode
        self._apply_lp_memory_filter()
        self.lpChanged.emit()

    @Slot()
    def refreshAiAlerts(self) -> None:
        """0-Token 本地预警检测：调用 market_chain_service.compute_ai_alert_triggers，绝不调用 LLM。"""
        triggers: list[dict[str, Any]] = []
        summary = ""
        try:
            chain_svc = _chain_service()
            fn = getattr(chain_svc, "compute_ai_alert_triggers", None)
            if callable(fn):
                hangar_id = self._active_hangar_id()
                try:
                    res = fn(region_id=self._region_id(), hangar_id=hangar_id)
                except TypeError:
                    res = fn(self._region_id(), hangar_id)
                if isinstance(res, dict):
                    triggers = [x for x in list(res.get("triggers") or res.get("items") or []) if isinstance(x, dict)]
                    summary = str(res.get("summary") or "")
                elif isinstance(res, list):
                    triggers = [x for x in res if isinstance(x, dict)]
        except Exception:
            log.debug("本地 0-Token AI 预警计算失败", exc_info=True)
        if not summary:
            summary = f"{len(triggers)} 条异动/阈值预警" if triggers else "暂无异常预警"
        self._ai_alert_triggers = triggers
        self._ai_alert_summary = summary
        self.aiAlertsChanged.emit()

    @Slot()
    def shutdown(self) -> None:
        """页面/外壳销毁前收尾在跑的线程（宿主先走而线程还在跑 → Qt 直接 abort）。"""
        from ui_qml.workers.lifecycle import drop_worker

        if getattr(self, "_sync_subscribed", False):
            try:
                from services import data_sync_service

                unsub_fn = getattr(data_sync_service, "unsubscribe_sync_event", None)
                if callable(unsub_fn):
                    unsub_fn(self._on_sync_event)
            except Exception:
                pass
            self._sync_subscribed = False
        if self._shell is not None and getattr(self._shell, "_market_pulse_bridge", None) is self:
            try:
                self._shell._market_pulse_bridge = None  # type: ignore[attr-defined]
            except Exception:
                pass

        # 五个 worker 都要收：`_worker`（刷新指数）、`_chain_worker`（刷新产业链）、`_load_worker`（整页读取）、`_lp_worker`（LP 同步）、`_everef_worker`（EVE Ref 历史补齐）
        for attr in ("_worker", "_chain_worker", "_load_worker", "_lp_worker", "_everef_worker", "_catalog_worker"):
            worker = getattr(self, attr, None)
            if worker is not None:
                drop_worker(worker)
                setattr(self, attr, None)
        for cworker in list(getattr(self, "_catalog_workers", None) or ()):
            drop_worker(cworker)
        if hasattr(self, "_catalog_workers"):
            self._catalog_workers.clear()
        self._loading = False
        self._chain_busy = False
        self._lp_sync_busy = False
        self._everef_busy = False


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
