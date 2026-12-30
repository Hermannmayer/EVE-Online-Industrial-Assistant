"""合同双口径套利、反向交换防骗、低流动性操纵拦截与蓝图制造区间回归测试。"""

from __future__ import annotations

from domain.contract_analysis import buyer_ask_value
from domain.contract_arbitrage import evaluate_contract_arbitrage


def test_buyer_ask_scam_blocked_and_added_to_effective_cost() -> None:
    """标价 0 ISK 但要求买方交付 PLEX 时，必须计入 effective_cost 并标记 buyer_gives_items。"""
    contract = {"type": "item_exchange", "price": 0.0, "buyout": 0.0}
    items = [
        {"type_id": 34, "quantity": 1000, "is_included": True, "is_blueprint_copy": False},
        {"type_id": 44992, "quantity": 100, "is_included": False, "is_blueprint_copy": False},
    ]
    buy_map = {34: 4.0, 44992: 5_000_000.0}
    sell_map = {34: 5.0, 44992: 5_200_000.0}

    ask_val, priced, missing = buyer_ask_value(items, sell_map, buy_map)
    assert ask_val == 520_000_000.0
    assert priced == 1
    assert missing == 0

    res = evaluate_contract_arbitrage(
        contract,
        items,
        buy_map,
        sell_map,
        sales_tax_rate=0.05,
        broker_fee_rate=0.02,
    )
    assert res["buyer_ask_count"] == 1
    assert res["effective_cost"] == 520_000_000.0
    assert "buyer_gives_items" in res["risk_flags"]
    assert res["arbitrage_safe"] is False
    assert res["instant_profit"] < 0
    assert res["retail_profit"] < 0


def test_low_liquidity_inflated_item_flagged() -> None:
    """占合同 ≥25% 且日成交额极低/卖买价差过大的单品必须标记为疑似操纵。"""
    contract = {"type": "item_exchange", "price": 100_000_000.0, "buyout": 0.0}
    items = [
        {"type_id": 99999, "quantity": 1, "is_included": True, "is_blueprint_copy": False},
    ]
    buy_map = {99999: 10_000_000.0}
    sell_map = {99999: 500_000_000.0}
    stats = {99999: {"daily_vol": 0.1, "daily_isk": 200_000.0, "avg_price": 100_000_000.0}}

    res = evaluate_contract_arbitrage(
        contract,
        items,
        buy_map,
        sell_map,
        history_stats_map=stats,
        min_daily_isk=5_000_000.0,
        max_price_deviation_pct=50.0,
    )
    assert 99999 in res["inflated_type_ids"]
    assert "low_liquidity_inflated" in res["risk_flags"]
    assert res["arbitrage_safe"] is False


def test_dual_basis_instant_vs_retail_tax_calculation() -> None:
    """安全套利合同同时给出即卖净利（仅扣交易税）与挂卖净利（扣交易税+中介费）。"""
    contract = {"type": "item_exchange", "price": 80_000_000.0, "buyout": 0.0}
    items = [{"type_id": 100, "quantity": 10, "is_included": True, "is_blueprint_copy": False}]
    buy_map = {100: 10_000_000.0}
    sell_map = {100: 12_000_000.0}
    stats = {100: {"daily_vol": 50.0, "daily_isk": 500_000_000.0, "avg_price": 11_800_000.0}}

    res = evaluate_contract_arbitrage(
        contract,
        items,
        buy_map,
        sell_map,
        history_stats_map=stats,
        sales_tax_rate=0.04,
        broker_fee_rate=0.02,
    )
    assert abs(res["instant_net_value"] - 96_000_000.0) < 1e-6
    assert abs(res["instant_profit"] - 16_000_000.0) < 1e-6
    assert abs(res["retail_net_value"] - 112_800_000.0) < 1e-6
    assert abs(res["retail_profit"] - 32_800_000.0) < 1e-6
    assert res["arbitrage_safe"] is True
    assert res["risk_flags"] == []


def test_blueprint_bpo_and_bpc_manufacturing_arbitrage_range() -> None:
    """混合合同中 BPO 按市价计、BPC 按 runs × 成品制造净利计，并正确给出套利区间。"""
    contract = {"type": "item_exchange", "price": 10_000_000.0, "buyout": 0.0}
    bp_id = 777
    prod_id = 778
    mat_id = 34
    items = [
        {
            "type_id": bp_id,
            "quantity": 1,
            "is_included": True,
            "is_blueprint_copy": False,
            "material_efficiency": 10,
            "runs": -1,
        },
        {
            "type_id": bp_id,
            "quantity": 1,
            "is_included": True,
            "is_blueprint_copy": True,
            "material_efficiency": 10,
            "runs": 10,
        },
    ]
    recipes = {
        bp_id: {
            "product_type_id": prod_id,
            "output_qty": 1,
            "materials": [(mat_id, 100)],
        }
    }
    buy_map = {bp_id: 20_000_000.0, prod_id: 2_000_000.0, mat_id: 1_000.0}
    sell_map = {bp_id: 25_000_000.0, prod_id: 2_500_000.0, mat_id: 1_000.0}

    res = evaluate_contract_arbitrage(
        contract,
        items,
        buy_map,
        sell_map,
        recipes=recipes,
        blueprint_type_ids={bp_id},
        sales_tax_rate=0.05,
        broker_fee_rate=0.02,
    )
    assert res["has_bpo"] is True
    assert res["has_bpc"] is True
    assert res["bpo_market_value"] == 25_000_000.0
    assert res["bpc_mfg_value"] > res["bpc_instant_mfg_value"] > 0
    assert res["bpc_arbitrage_profit"] == res["bpc_mfg_value"] - 10_000_000.0
    assert res["instant_profit"] > 0
    assert res["retail_profit"] > res["instant_profit"]
