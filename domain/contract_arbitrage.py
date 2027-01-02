"""双口径合同套利与防骗综合评估纯计算模块（零 DB / IO）。"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import Any

from .contract_analysis import (
    STATUS_NO_ITEMS,
    STATUS_NO_PRICE,
    STATUS_OK,
    STATUS_PARTIAL_PRICE,
    Contract,
    Item,
    PriceMap,
    _included,
    _value_status,
    blueprint_item_mfg_breakdown,
    buyer_ask_value,
    remaining_seconds,
)


def evaluate_contract_arbitrage(
    contract: Contract,
    items: Sequence[Item],
    buy_price_map: PriceMap,
    sell_price_map: PriceMap,
    recipes: Mapping[int, Mapping[str, Any]] | None = None,
    blueprint_type_ids: Collection[int] = (),
    history_stats_map: Mapping[int, Mapping[str, Any]] | None = None,
    abyssal_type_ids: Collection[int] = (),
    *,
    sales_tax_rate: float = 0.075,
    broker_fee_rate: float = 0.03,
    current_bid_override: float | None = None,
    min_daily_isk: float = 5_000_000.0,
    max_price_deviation_pct: float = 50.0,
    now: datetime | None = None,
) -> dict[str, Any]:
    """双口径合同套利与防骗综合评估（零 DB/IO）。

    同时计算：
    - `effective_cost`：合同实际支出（标价/一口价/核验出价 + `is_included=0` 买方需交付物保守估值）
    - 即卖口径（丢 Jita Buy 扣交易税）与挂卖口径（挂 Jita Sell 扣交易税+中介费）
    - 蓝图 BPO 原图估值与 BPC `runs × 成品制造净利` 套利区间
    - 风险标签（`buyer_gives_items` / `low_liquidity_inflated` / `has_abyssal` / `unverified_bid` 等）
    """
    bp_set = blueprint_type_ids if isinstance(blueprint_type_ids, (set, frozenset)) else set(blueprint_type_ids)
    recipe_map = recipes or {}
    stats_map = history_stats_map or {}
    abyssal_set = abyssal_type_ids if isinstance(abyssal_type_ids, (set, frozenset)) else set(abyssal_type_ids)
    ctype = str(contract.get("type") or "")

    buyout = float(contract.get("buyout") or 0.0)
    raw_price = float(contract.get("price") or 0.0)
    is_auction = ctype == "auction"
    bid_verified = is_auction and current_bid_override is not None
    if is_auction:
        current_bid = float(current_bid_override) if current_bid_override is not None else raw_price
        raw_cost = buyout if buyout > 0 else current_bid
        entry_kind = "buyout" if buyout > 0 else "bid"
    else:
        current_bid = 0.0
        raw_cost = raw_price
        entry_kind = "exchange"

    ask_val, ask_priced, ask_missing = buyer_ask_value(items, sell_price_map, buy_price_map)
    buyer_ask_count = sum(1 for it in items if not _included(it))
    effective_cost = raw_cost + ask_val

    instant_item_value = 0.0
    retail_item_value = 0.0
    bpo_buy_value = 0.0
    bpo_sell_value = 0.0
    bpo_mfg_ref_sum = 0.0
    bpc_mfg_value = 0.0
    bpc_instant_mfg_value = 0.0
    bpc_mfg_material_cost = 0.0
    bpc_mfg_product_sell = 0.0
    bpc_sell_tax_fee = 0.0
    bpo_mfg_material_cost = 0.0
    bpo_mfg_product_sell = 0.0
    bpo_sell_tax_fee = 0.0
    has_bpo = False
    has_bpc = False
    has_non_bp_items = False
    has_abyssal = False
    buy_inverted = False
    priced = 0
    missing = 0
    non_bp_retail_by_type: dict[int, float] = {}

    for it in items:
        if not _included(it):
            continue
        tid = int(it.get("type_id") or 0)
        qty = int(it.get("quantity") or 0)
        is_bp = tid in bp_set or tid in recipe_map
        is_bpc = bool(it.get("is_blueprint_copy")) and is_bp
        if tid in abyssal_set:
            has_abyssal = True
            missing += 1
            continue

        if is_bpc:
            has_bpc = True
            recipe = recipe_map.get(tid)
            if recipe is None:
                missing += 1
                continue
            bd = blueprint_item_mfg_breakdown(
                it,
                recipe,
                buy_price_map,
                sell_price_map,
                sales_tax_rate=sales_tax_rate,
                broker_fee_rate=broker_fee_rate,
            )
            if not bd["has_complete_price"]:
                missing += 1
                continue
            priced += 1
            if bd.get("buy_inverted"):
                buy_inverted = True
            bpc_mfg_value += float(bd["mfg_profit_sell"]) * qty
            bpc_instant_mfg_value += float(bd["mfg_profit_buy"]) * qty
            bpc_mfg_material_cost += float(bd["material_cost"]) * qty
            bpc_mfg_product_sell += float(bd["product_sell_total"]) * qty
            bpc_sell_tax_fee += float(bd.get("sell_tax_fee") or 0.0) * qty
            continue

        if is_bp:
            has_bpo = True
            raw_p_buy = float(buy_price_map.get(tid) or 0.0)
            p_sell = float(sell_price_map.get(tid) or 0.0)
            if raw_p_buy <= 0 and p_sell <= 0:
                missing += 1
                continue
            if p_sell > 0 and raw_p_buy > p_sell * 1.05:
                buy_inverted = True
            p_buy = min(raw_p_buy, p_sell) if (p_sell > 0 and raw_p_buy > 0) else raw_p_buy
            priced += 1
            bpo_buy_value += p_buy * qty
            bpo_sell_value += (p_sell if p_sell > 0 else p_buy) * qty
            recipe = recipe_map.get(tid)
            if recipe is not None:
                bd = blueprint_item_mfg_breakdown(
                    it,
                    recipe,
                    buy_price_map,
                    sell_price_map,
                    sales_tax_rate=sales_tax_rate,
                    broker_fee_rate=broker_fee_rate,
                )
                if bd["has_complete_price"]:
                    if bd.get("buy_inverted"):
                        buy_inverted = True
                    bpo_mfg_ref_sum += float(bd["mfg_profit_sell"]) * qty
                    bpo_mfg_material_cost += float(bd["material_cost"]) * qty
                    bpo_mfg_product_sell += float(bd["product_sell_total"]) * qty
                    bpo_sell_tax_fee += float(bd.get("sell_tax_fee") or 0.0) * qty
            continue

        has_non_bp_items = True
        raw_p_buy = float(buy_price_map.get(tid) or 0.0)
        p_sell = float(sell_price_map.get(tid) or 0.0)
        if raw_p_buy <= 0 and p_sell <= 0:
            missing += 1
            continue
        if p_sell > 0 and raw_p_buy > p_sell * 1.05:
            buy_inverted = True
        p_buy = min(raw_p_buy, p_sell) if (p_sell > 0 and raw_p_buy > 0) else raw_p_buy
        priced += 1
        if p_buy > 0:
            instant_item_value += p_buy * qty
        if p_sell > 0:
            val_s = p_sell * qty
            retail_item_value += val_s
            non_bp_retail_by_type[tid] = non_bp_retail_by_type.get(tid, 0.0) + val_s
        elif p_buy > 0:
            val_b = p_buy * qty
            retail_item_value += val_b
            non_bp_retail_by_type[tid] = non_bp_retail_by_type.get(tid, 0.0) + val_b

    inflated_type_ids: list[int] = []
    has_no_history = False
    if retail_item_value > 0:
        for tid, val in non_bp_retail_by_type.items():
            share = val / retail_item_value
            if share < 0.25:
                continue
            p_buy = float(buy_price_map.get(tid) or 0.0)
            p_sell = float(sell_price_map.get(tid) or 0.0)
            spread_hi = p_buy > 0 and p_sell > p_buy * 2.5
            if tid not in stats_map:
                has_no_history = True
                if spread_hi:
                    inflated_type_ids.append(tid)
                continue
            st = stats_map[tid]
            daily_vol = float(st.get("daily_vol") or 0.0)
            daily_isk = float(st.get("daily_isk") or 0.0)
            avg_price = float(st.get("avg_price") or 0.0)
            low_liq = (daily_vol <= 0.0) or (daily_isk < min_daily_isk)
            dev_hi = avg_price > 0 and p_sell > avg_price * (1.0 + max_price_deviation_pct / 100.0)
            if low_liq or dev_hi or spread_hi:
                inflated_type_ids.append(tid)

    status = _value_status(items, priced, missing)
    if status == STATUS_OK and ask_missing > 0:
        status = STATUS_PARTIAL_PRICE
    tax_sale = max(0.0, min(0.5, float(sales_tax_rate)))
    tax_broker = max(0.0, min(0.5, float(broker_fee_rate)))

    instant_net_value = instant_item_value * (1.0 - tax_sale) + bpo_buy_value * (1.0 - tax_sale) + bpc_instant_mfg_value
    retail_net_value = (
        retail_item_value * (1.0 - tax_sale - tax_broker)
        + bpo_sell_value * (1.0 - tax_sale - tax_broker)
        + bpc_mfg_value
    )

    can_score = status in (STATUS_OK, STATUS_PARTIAL_PRICE)
    instant_profit: float | None = (instant_net_value - effective_cost) if can_score else None
    retail_profit: float | None = (retail_net_value - effective_cost) if can_score else None
    instant_roi_pct: float | None = (
        (instant_profit / effective_cost * 100.0) if (instant_profit is not None and effective_cost > 0) else None
    )
    retail_roi_pct: float | None = (
        (retail_profit / effective_cost * 100.0) if (retail_profit is not None and effective_cost > 0) else None
    )
    bpc_arbitrage_profit: float | None = (bpc_mfg_value - effective_cost) if has_bpc else None

    risk_flags: list[str] = []
    if buyer_ask_count > 0:
        risk_flags.append("buyer_gives_items")
    if inflated_type_ids:
        risk_flags.append("low_liquidity_inflated")
    if has_no_history:
        risk_flags.append("no_history_data")
    if has_abyssal:
        risk_flags.append("has_abyssal")
    if buy_inverted:
        risk_flags.append("buy_inverted")
    if status in (STATUS_PARTIAL_PRICE, STATUS_NO_PRICE, STATUS_NO_ITEMS):
        risk_flags.append(status)
    if is_auction and buyout <= 0 and not bid_verified:
        risk_flags.append("unverified_bid")

    blocking_risks = {"buyer_gives_items", "low_liquidity_inflated", "has_abyssal"}
    has_positive = bool(
        (instant_profit is not None and instant_profit > 0) or (retail_profit is not None and retail_profit > 0)
    )
    arbitrage_safe = status == STATUS_OK and not any(f in blocking_risks for f in risk_flags) and has_positive

    has_bp = has_bpo or has_bpc
    composition = "mixed" if (has_non_bp_items and has_bp) else ("blueprints_only" if has_bp else "items_only")

    non_bp_instant_net = instant_item_value * (1.0 - tax_sale)
    non_bp_retail_net = retail_item_value * (1.0 - tax_sale - tax_broker)
    implied_bp_cost_instant = effective_cost - non_bp_instant_net
    implied_bp_cost_retail = effective_cost - non_bp_retail_net
    bp_value_instant = bpo_buy_value * (1.0 - tax_sale) + bpc_instant_mfg_value
    bp_value_retail = bpo_sell_value * (1.0 - tax_sale - tax_broker) + bpc_mfg_value
    bp_verdict_profit_retail: float | None = (bp_value_retail - implied_bp_cost_retail) if has_bp else None
    bp_verdict_profit_instant: float | None = (bp_value_instant - implied_bp_cost_instant) if has_bp else None
    total_mfg_material_cost = bpc_mfg_material_cost + bpo_mfg_material_cost
    total_mfg_product_sell = bpc_mfg_product_sell + bpo_mfg_product_sell
    bpo_direct_sell_fee = bpo_sell_value * (tax_sale + tax_broker)
    sell_tax_fee = (retail_item_value + bpo_sell_value) * (tax_sale + tax_broker) + bpc_sell_tax_fee
    bpo_mfg_sell_tax_fee = bpo_sell_tax_fee if (has_bpo and not has_bpc) else 0.0
    bp_plus_mfg_cost = effective_cost + total_mfg_material_cost
    mfg_profit_excl_bp: float | None = bpc_mfg_value if has_bpc else (bpo_mfg_ref_sum if has_bpo else None)
    bpo_single_run_ref: float | None = bpo_mfg_ref_sum if (has_bpo and not has_bpc) else None
    mfg_profit: float | None = bp_verdict_profit_retail if has_bpc else None

    return {
        "status": status,
        "buy_inverted": buy_inverted,
        "sell_tax_fee": sell_tax_fee,
        "bpo_direct_sell_fee": bpo_direct_sell_fee,
        "bpo_mfg_sell_tax_fee": bpo_mfg_sell_tax_fee,
        "mfg_profit_excl_bp": mfg_profit_excl_bp,
        "bpo_single_run_ref": bpo_single_run_ref,
        "raw_cost": raw_cost,
        "effective_cost": effective_cost,
        "entry_kind": entry_kind,
        "current_bid": current_bid if is_auction else None,
        "bid_verified": bid_verified,
        "buyer_ask_count": buyer_ask_count,
        "buyer_ask_value": ask_val,
        "buyer_ask_priced": ask_priced,
        "buyer_ask_missing": ask_missing,
        "instant_item_value": instant_item_value,
        "retail_item_value": retail_item_value,
        "instant_net_value": instant_net_value,
        "retail_net_value": retail_net_value,
        "instant_profit": instant_profit,
        "retail_profit": retail_profit,
        "instant_roi_pct": instant_roi_pct,
        "retail_roi_pct": retail_roi_pct,
        "has_bpo": has_bpo,
        "has_bpc": has_bpc,
        "has_blueprint": has_bp,
        "has_non_bp_items": has_non_bp_items,
        "composition": composition,
        "non_bp_instant_net": non_bp_instant_net,
        "non_bp_retail_net": non_bp_retail_net,
        "implied_bp_cost_instant": implied_bp_cost_instant,
        "implied_bp_cost_retail": implied_bp_cost_retail,
        "bp_value_instant": bp_value_instant,
        "bp_value_retail": bp_value_retail,
        "bp_verdict_profit_retail": bp_verdict_profit_retail,
        "bp_verdict_profit_instant": bp_verdict_profit_instant,
        "total_mfg_material_cost": total_mfg_material_cost,
        "total_mfg_product_sell": total_mfg_product_sell,
        "bp_plus_mfg_cost": bp_plus_mfg_cost,
        "mfg_profit": mfg_profit,
        "bpo_buy_value": bpo_buy_value,
        "bpo_sell_value": bpo_sell_value,
        "bpo_market_value": bpo_sell_value,
        "bpo_mfg_ref_profit": bpo_mfg_ref_sum,
        "bpc_mfg_value": bpc_mfg_value,
        "bpc_instant_mfg_value": bpc_instant_mfg_value,
        "bpc_arbitrage_profit": bpc_arbitrage_profit,
        "inflated_type_ids": inflated_type_ids,
        "has_abyssal": has_abyssal,
        "risk_flags": risk_flags,
        "arbitrage_safe": arbitrage_safe,
        "remaining_seconds": remaining_seconds(contract.get("date_expired"), now),
    }
