"""分级买/卖单采购定价、历史卖单主导校正与物品层级分类服务（零 Qt 依赖）。"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from core.constants import TRADE_HUB_IDS
from core.logger import log
from core.sql_utils import in_placeholders
from services.infra.name_resolver import pick_item_name

BULK_BUY_CATEGORIES = frozenset({43})
BULK_BUY_GROUPS = frozenset({18, 422, 423, 427, 428, 429, 712, 754, 966, 967, 974, 1136, 4096})
VALID_ORDER_TYPES = frozenset({"buy", "sell"})


def classify_default_order_type(category_id: int | None, group_id: int | None) -> tuple[str, str]:
    """根据 EVE 物品分类判断默认采购方向。

    Returns:
        `(order_type, tier_label)`：大宗矿物/冰矿/月矿/PI/燃料等返回 `("buy", "大宗原料")`，
        其余非标或建造组件返回 `("sell", "非标/组件")`。
    """
    cid = int(category_id or 0)
    gid = int(group_id or 0)
    from services.infra.ui_text import text as t

    if cid in BULK_BUY_CATEGORIES or gid in BULK_BUY_GROUPS:
        return "buy", t("大宗原料", "Bulk materials")
    return "sell", t("非标/组件", "Non-standard/components")


def evaluate_sell_dominant(
    buy_price: float,
    sell_price: float,
    *,
    avg_price: float | None,
    sell_dominance: float | None,
) -> tuple[bool, str]:
    """判断看似适合挂买单的大宗材料是否实际上由卖单主导成交。

    Returns:
        `(is_sell_dominant, reason)`。
    """
    from services.infra.ui_text import text as t

    if buy_price <= 0 or sell_price <= buy_price:
        return False, ""
    spread_pct = (sell_price - buy_price) / sell_price
    if spread_pct >= 0.05 and sell_dominance is not None and sell_dominance >= 0.78:
        return True, t(
            f"卖单成交占比 {sell_dominance * 100:.0f}%",
            f"Sell orders account for {sell_dominance * 100:.0f}% of trades",
        )
    if spread_pct >= 0.08 and avg_price is not None:
        pos = (avg_price - buy_price) / (sell_price - buy_price)
        if pos >= 0.80:
            return True, t(
                f"7日均价 {avg_price:,.0f} 贴近卖单",
                f"7-day average {avg_price:,.0f} is close to the sell price",
            )
    return False, ""


def _load_market_liquidity(db: Any, type_ids: list[int], region_id: int) -> dict[int, dict[str, Any]]:
    """批量读取当前盘口量与近 10 日成交均价/卖单主导度（兼容精简测试库）。"""
    if not type_ids:
        return {}
    out: dict[int, dict[str, Any]] = {}
    try:
        with db.connect("mkt") as conn:
            tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "market_prices" in tables:
                mp_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(market_prices)").fetchall()}
                if "buy_volume" in mp_cols and "sell_volume" in mp_cols:
                    for i in range(0, len(type_ids), 500):
                        chunk = type_ids[i : i + 500]
                        ph = in_placeholders(len(chunk))
                        rows = conn.execute(
                            f"SELECT type_id, buy_volume, sell_volume FROM market_prices "
                            f"WHERE region_id = ? AND type_id IN ({ph})",
                            (region_id, *chunk),
                        ).fetchall()
                        for tid, bvol, svol in rows:
                            entry = out.setdefault(int(tid), {})
                            entry["buy_volume"] = float(bvol or 0.0)
                            entry["sell_volume"] = float(svol or 0.0)
            if "price_history" in tables:
                ph_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(price_history)").fetchall()}
                if {"type_id", "region_id", "date", "average", "highest", "lowest", "volume"} <= ph_cols:
                    for i in range(0, len(type_ids), 500):
                        chunk = type_ids[i : i + 500]
                        ph = in_placeholders(len(chunk))
                        rows = conn.execute(
                            f"SELECT type_id, AVG(average), SUM(volume) / 10.0, "
                            f"AVG(CASE WHEN highest > lowest THEN (average - lowest) * 1.0 / (highest - lowest) "
                            f"ELSE NULL END) "
                            f"FROM price_history "
                            f"WHERE region_id = ? AND date >= date('now', '-10 days') AND type_id IN ({ph}) "
                            f"GROUP BY type_id",
                            (region_id, *chunk),
                        ).fetchall()
                        for tid, avg_p, daily_v, sell_dom in rows:
                            entry = out.setdefault(int(tid), {})
                            entry["avg_price"] = float(avg_p) if avg_p is not None else None
                            entry["daily_volume"] = float(daily_v or 0.0)
                            entry["sell_dominance"] = float(sell_dom) if sell_dom is not None else None
    except Exception:
        log.debug("读取市场流动性失败，返回已收集结果: region_id=%s", region_id, exc_info=True)
        return out
    return out


def load_item_tiers(db: Any, type_ids: Iterable[int]) -> dict[int, dict[str, Any]]:
    """批量读取物品名称、分类、体积及默认分级采购方向。"""
    ids = sorted({int(t) for t in type_ids if t})
    if not ids:
        return {}
    from services.infra.ui_text import text as t

    out: dict[int, dict[str, Any]] = {}
    with db.connect("ref") as conn:
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(item)").fetchall()}
        has_cat = "category_id" in cols
        has_grp = "group_id" in cols
        has_gname = "zh_group_name" in cols
        has_vol = "volume" in cols
        has_en = "en_name" in cols
        select_expr = (
            f"type_id, zh_name, "
            f"{'en_name' if has_en else 'NULL'}, "
            f"{'category_id' if has_cat else '0'}, "
            f"{'group_id' if has_grp else '0'}, "
            f"{'zh_group_name' if has_gname else 'NULL'}, "
            f"{'volume' if has_vol else '0'}"
        )
        for i in range(0, len(ids), 500):
            chunk = ids[i : i + 500]
            ph = in_placeholders(len(chunk))
            rows = conn.execute(
                f"SELECT {select_expr} FROM item WHERE type_id IN ({ph})",
                chunk,
            ).fetchall()
            for tid, zh_name, en_name, cid, gid, zh_group, vol in rows:
                order_type, tier_label = classify_default_order_type(cid, gid)
                out[int(tid)] = {
                    "type_id": int(tid),
                    "name": pick_item_name(zh_name, en_name) or str(tid),
                    "category_id": int(cid or 0),
                    "group_id": int(gid or 0),
                    "group_name": str(zh_group or ""),
                    "volume": float(vol or 0.0),
                    "default_order_type": order_type,
                    "tier_label": tier_label,
                }
    for tid in ids:
        if tid not in out:
            out[tid] = {
                "type_id": tid,
                "name": str(tid),
                "category_id": 0,
                "group_id": 0,
                "group_name": "",
                "volume": 0.0,
                "default_order_type": "sell",
                "tier_label": t("非标/组件", "Non-standard/components"),
            }
    return out


def resolve_order_type(
    type_id: int,
    default_order_type: str,
    overrides: Mapping[int, str] | None,
    global_mode: str = "tiered",
) -> tuple[str, bool]:
    """按「单品覆写 > 全局强制方向 > 分级默认」解析实际采购方向。

    Returns:
        `(order_type, is_override)`。
    """
    tid = int(type_id)
    if overrides and tid in overrides:
        ov = str(overrides[tid] or "").strip().lower()
        if ov in VALID_ORDER_TYPES:
            return ov, True
    gm = str(global_mode or "tiered").strip().lower()
    if gm in VALID_ORDER_TYPES:
        return gm, False
    dft = str(default_order_type or "sell").strip().lower()
    return (dft if dft in VALID_ORDER_TYPES else "sell"), False


def get_tiered_prices(
    db: Any,
    pricing_svc: Any,
    type_ids: Iterable[int],
    *,
    hub: str = "Jita",
    global_mode: str = "tiered",
    overrides: Mapping[int, str] | None = None,
    mat_mult: float = 1.0,
) -> dict[int, dict[str, Any]]:
    """批量计算物品的分级买/卖单价格明细、历史卖单主导校正与盘口量元数据。

    当目标方向无挂单价（<=0）且另一方向存在有效价格时，自动回退并标记 `fallback=True`；
    当 `global_mode='tiered'` 且未手工覆写时，若历史成交呈卖单主导则自动升级为 `sell`。
    """
    ids = sorted({int(t) for t in type_ids if t})
    if not ids:
        return {}
    region_id = TRADE_HUB_IDS.get(hub, 10000002)
    tiers = load_item_tiers(db, ids)
    buy_map = pricing_svc.get_prices_by_region(ids, region_id, "buy") or {}
    sell_map = pricing_svc.get_prices_by_region(ids, region_id, "sell") or {}
    liq_map = _load_market_liquidity(db, ids, region_id)
    mult = float(mat_mult or 1.0)
    if mult <= 0:
        mult = 1.0

    gm = str(global_mode or "tiered").strip().lower()
    out: dict[int, dict[str, Any]] = {}
    for tid in ids:
        meta = tiers[tid]
        liq = liq_map.get(tid, {})
        buy_price = float(buy_map.get(tid) or 0.0)
        sell_price = float(sell_map.get(tid) or 0.0)
        avg_price = liq.get("avg_price")
        sell_dominance = liq.get("sell_dominance")
        order_type, is_override = resolve_order_type(
            tid,
            meta["default_order_type"],
            overrides,
            global_mode=gm,
        )
        auto_promoted_sell = False
        liquidity_reason = ""
        if gm == "tiered" and not is_override and order_type == "buy":
            promoted, reason = evaluate_sell_dominant(
                buy_price,
                sell_price,
                avg_price=avg_price,
                sell_dominance=sell_dominance,
            )
            if promoted:
                order_type = "sell"
                auto_promoted_sell = True
                liquidity_reason = reason

        fallback = False
        if order_type == "buy":
            if buy_price > 0:
                raw_unit = buy_price
            elif sell_price > 0:
                raw_unit = sell_price
                fallback = True
            else:
                raw_unit = 0.0
        else:
            if sell_price > 0:
                raw_unit = sell_price
            elif buy_price > 0:
                raw_unit = buy_price
                fallback = True
            else:
                raw_unit = 0.0
        out[tid] = {
            "unit_price": raw_unit * mult,
            "raw_unit_price": raw_unit,
            "buy_price": buy_price,
            "sell_price": sell_price,
            "order_type": order_type,
            "default_order_type": meta["default_order_type"],
            "is_override": is_override,
            "fallback": fallback,
            "auto_promoted_sell": auto_promoted_sell,
            "liquidity_reason": liquidity_reason,
            "sell_volume": float(liq.get("sell_volume") or 0.0),
            "buy_volume": float(liq.get("buy_volume") or 0.0),
            "daily_volume": float(liq.get("daily_volume") or 0.0),
            "avg_price": avg_price,
            "sell_dominance": sell_dominance,
            "tier_label": meta["tier_label"],
            "name": meta["name"],
            "group_name": meta["group_name"],
            "volume": meta["volume"],
        }
    return out
