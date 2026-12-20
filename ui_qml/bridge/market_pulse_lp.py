"""市场大盘 — LP 商店汇率格式化与内存筛选子域。

从 `market_pulse_bridge.py` 拆出，独立维护 LP 收益计算、阵营/军团元数据归一化与纯内存筛选。
"""

from __future__ import annotations

import math
from typing import Any

from core.logger import log
from ui_qml.bridge.market_pulse_formatters import (
    _DASH,
    _as_float,
    _calc_sales_tax_pct,
    _int_text,
    _isk_compact,
    _num,
)

__all__ = [
    "apply_lp_memory_filter_state",
    "apply_lp_rates_state",
    "format_lp_row_data",
]


def format_lp_row_data(
    bridge: Any,
    r: dict[str, Any],
    *,
    price_mode: str,
    tax_rate: float,
) -> dict[str, Any] | None:
    """将单条 LP 兑换原始记录格式化为 QML 视图 dict。"""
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

    broker_lvl = max(0, min(5, int(getattr(bridge, "_tax_broker", 5))))
    try:
        from core.eve_formulas import calc_broker_rate
        from core.skill_keys import BROKER_RELATIONS

        broker_rate = max(0.0, float(calc_broker_rate({BROKER_RELATIONS: broker_lvl}, market_data={}))) / 100.0
    except Exception:
        log.debug("计算 LP 中介费率失败，回退线性公式", exc_info=True)
        broker_rate = max(0.0, 0.03 - 0.003 * broker_lvl)

    sell_isk_per_lp_val = _calc_isk_per_lp(sell_val)
    buy_isk_per_lp_val = _calc_isk_per_lp(buy_val)
    instant_isk_per_lp_val = _as_float(
        r.get("instant_isk_per_lp") if "instant_isk_per_lp" in r else r.get("instantIskPerLp")
    )
    if instant_isk_per_lp_val is None:
        instant_isk_per_lp_val = _calc_isk_per_lp(buy_val, fee_rate=tax_rate)
    order_isk_per_lp_val = _as_float(r.get("order_isk_per_lp") if "order_isk_per_lp" in r else r.get("orderIskPerLp"))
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
        "isFavoriteCorp": corp_name in getattr(bridge, "_favorite_lp_corps", ()),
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


def apply_lp_memory_filter_state(bridge: Any, *, sales_tax_pct: float | None = None) -> None:
    """在内存中按阵营/军团/日成交额/类型/搜索词筛选 LP 列表并写入 `bridge._lp_rates`。"""
    tax_pct = _calc_sales_tax_pct(bridge._tax_accounting) if sales_tax_pct is None else float(sales_tax_pct)
    tax_rate = max(0.0, tax_pct) / 100.0
    fac_filter = bridge._lp_selected_faction
    corp_filter = bridge._lp_selected_corp_id
    min_daily = bridge._lp_min_daily_isk
    offer_filter = bridge._lp_offer_type
    q_low = bridge._lp_search_query.lower()
    fav_set = set(bridge._favorite_lp_corps) if bridge._lp_fav_only else set()

    matched: list[dict[str, Any]] = []
    for r in bridge._lp_full_rows:
        if not isinstance(r, dict):
            continue
        cid = int(_as_float(r.get("corp_id") or r.get("corpId")) or 0)
        if corp_filter > 0 and cid != corp_filter:
            continue
        cname = str(r.get("corp_name") or r.get("corpName") or "")
        if bridge._lp_fav_only and cname not in fav_set:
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
        row_fmt = format_lp_row_data(bridge, r, price_mode=bridge._lp_price_mode, tax_rate=tax_rate)
        if row_fmt is not None:
            matched.append(row_fmt)

    if bridge._lp_sort_by == "liquidity":
        matched.sort(key=lambda x: (-float(x["liquidityScore"]), -float(x["iskPerLp"]), int(x["typeId"])))
    else:
        matched.sort(key=lambda x: (-float(x["iskPerLp"]), -float(x["dailyIsk"]), int(x["typeId"])))
    bridge._lp_rates = {
        "synced": bridge._lp_synced,
        "updated_at": bridge._lp_updated_at,
        "rows": matched[:200],
        "total_matched": len(matched),
    }
    lp_model = getattr(bridge, "_lp_rows_model", None)
    if lp_model is not None:
        lp_model.set_items(matched[:200])


def apply_lp_rates_state(bridge: Any, raw: dict[str, Any], *, is_full_load: bool = True) -> None:
    """将后端返回的 LP 数据写入全量缓存与阵营/军团目录，再执行内存筛选。"""
    if not isinstance(raw, dict):
        raw = {}
    rows = [r for r in list(raw.get("rows") or []) if isinstance(r, dict)]
    if is_full_load:
        bridge._lp_full_rows = rows
        bridge._lp_updated_at = str(raw.get("updated_at") or raw.get("updatedAt") or "")
        bridge._lp_synced = bool(raw.get("synced", bool(rows)))

    raw_factions = raw.get("factions")
    if isinstance(raw_factions, list) and raw_factions:
        parsed_f = [
            str(f.get("faction") if isinstance(f, dict) else f)
            for f in raw_factions
            if (f.get("faction") if isinstance(f, dict) else f)
        ]
        if parsed_f:
            bridge._lp_full_factions = parsed_f
            bridge._lp_factions = list(parsed_f)
    elif is_full_load and rows:
        f_seen: list[str] = []
        for r in rows:
            fn = str(r.get("faction") or r.get("faction_name") or r.get("factionName") or "")
            if fn and fn not in f_seen:
                f_seen.append(fn)
        if f_seen:
            bridge._lp_full_factions = f_seen
            bridge._lp_factions = list(f_seen)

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
            bridge._lp_full_corps = sorted_corps
            bridge._lp_corps = list(sorted_corps)
    elif is_full_load and rows and not bridge._lp_full_corps:
        corps_map: dict[int, dict[str, Any]] = {}
        for r in rows:
            cid = int(_as_float(r.get("corp_id") or r.get("corpId")) or 0)
            cname = str(r.get("corp_name") or r.get("corpName") or "")
            fname = str(r.get("faction") or r.get("faction_name") or r.get("factionName") or "")
            if cid > 0 and cid not in corps_map:
                corps_map[cid] = {"corpId": cid, "corpName": cname or str(cid), "faction": fname}
        if corps_map:
            sorted_corps = sorted(corps_map.values(), key=lambda c: (c["faction"], c["corpName"], c["corpId"]))
            bridge._lp_full_corps = sorted_corps
            bridge._lp_corps = list(sorted_corps)

    apply_lp_memory_filter_state(bridge)
