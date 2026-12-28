"""trade_math 纯函数单元测试 — 覆盖税费、改单磨损、卫星星城费率、4 位有效数字边界与流动性均衡度。"""

from __future__ import annotations

import math

import pytest

from services.market.trade_math import (
    SATELLITE_BUY_HUBS,
    calc_breakeven_relists,
    calc_breakeven_sell_price,
    calc_fill_bias,
    calc_fill_ease,
    calc_price_deviation_pct,
    calc_unit_net_profit,
    eve_tick_size,
    next_buy_price,
    next_sell_price,
    npc_broker_rate,
    relist_fee_per_update,
    relist_multiplier,
    round_eve_price,
    sales_tax_rate,
    satellite_hub_for_region,
    upwell_broker_rate,
)


def test_sales_tax_rate_levels() -> None:
    assert math.isclose(sales_tax_rate(0), 0.075, rel_tol=1e-9)
    assert math.isclose(sales_tax_rate(5), 0.03375, rel_tol=1e-9)
    assert math.isclose(sales_tax_rate(-1), 0.075, rel_tol=1e-9)
    assert math.isclose(sales_tax_rate(9), 0.03375, rel_tol=1e-9)


def test_npc_broker_rate_floor_and_standings() -> None:
    assert math.isclose(npc_broker_rate(0, 0.0, 0.0), 0.03, rel_tol=1e-9)
    assert math.isclose(npc_broker_rate(5, 0.0, 0.0), 0.015, rel_tol=1e-9)
    # 满技能 + 10 势力声望 + 10 军团声望 -> 0.015 - 0.003 - 0.002 = 0.01
    assert math.isclose(npc_broker_rate(5, 10.0, 10.0), 0.01, rel_tol=1e-9)
    # 超界声望 clamp 不得低于 1%
    assert math.isclose(npc_broker_rate(5, 20.0, 20.0), 0.01, rel_tol=1e-9)


def test_upwell_broker_rate() -> None:
    assert math.isclose(upwell_broker_rate(0.0), 0.005, rel_tol=1e-9)
    assert math.isclose(upwell_broker_rate(0.01), 0.015, rel_tol=1e-9)
    assert math.isclose(upwell_broker_rate(-0.02), 0.005, rel_tol=1e-9)


def test_relist_multiplier_and_fee() -> None:
    assert math.isclose(relist_multiplier(0), 0.50, rel_tol=1e-9)
    assert math.isclose(relist_multiplier(5), 0.20, rel_tol=1e-9)
    # 低于 100 ISK 时保底 100
    assert relist_fee_per_update(1000.0, 0.01, 5) == 100.0
    # 1e8 * 0.015 * 0.20 = 300,000
    assert math.isclose(relist_fee_per_update(100_000_000.0, 0.015, 5), 300_000.0, rel_tol=1e-9)


def test_eve_tick_and_rounding_boundaries() -> None:
    assert eve_tick_size(0.01) == 0.01
    assert eve_tick_size(99.99) == 0.01
    assert eve_tick_size(100.0) == 0.1
    assert eve_tick_size(999.9) == 0.1
    assert eve_tick_size(1000.0) == 1.0
    assert eve_tick_size(1_234_000.0) == 1000.0

    assert next_buy_price(999.9) == 1000.0
    assert next_sell_price(1000.0) == 999.9
    assert next_sell_price(0.01) == 0.01
    assert next_buy_price(0.01) == 0.02
    assert next_buy_price(1_234_000.0) == 1_235_000.0
    assert next_sell_price(1_234_000.0) == 1_233_000.0
    assert round_eve_price(1_234_567.0) == 1_235_000.0


def test_profit_breakeven_relists_and_sell_price() -> None:
    tax = sales_tax_rate(5)
    broker = npc_broker_rate(5, 0.0, 0.0)
    upwell = upwell_broker_rate(0.0)

    p_npc = calc_unit_net_profit(100.0, 120.0, sales_tax=tax, buy_broker_rate=broker, sell_broker_rate=broker)
    p_upwell = calc_unit_net_profit(100.0, 120.0, sales_tax=tax, buy_broker_rate=upwell, sell_broker_rate=broker)
    assert p_upwell > p_npc

    relists = calc_breakeven_relists(100.0, 120.0, sales_tax=tax, buy_broker_rate=broker, sell_broker_rate=broker)
    assert relists > 0
    assert calc_breakeven_relists(100.0, 101.0, sales_tax=tax, buy_broker_rate=broker, sell_broker_rate=broker) == 0

    be_price = calc_breakeven_sell_price(1000.0, sales_tax=tax, sell_broker_rate=broker)
    assert be_price >= 1000.0 / (1.0 - tax - broker)


@pytest.mark.parametrize(
    ("avg", "high", "low", "daily_isk", "orders", "expected_tag"),
    [
        (150.0, 200.0, 100.0, 200_000_000.0, 50.0, "balanced"),
        (190.0, 200.0, 100.0, 200_000_000.0, 50.0, "sell_heavy"),
        (110.0, 200.0, 100.0, 200_000_000.0, 50.0, "buy_heavy"),
        (150.0, 200.0, 100.0, 1_000_000.0, 20.0, "illiquid"),
        (150.0, 200.0, 100.0, 200_000_000.0, 2.0, "illiquid"),
    ],
)
def test_fill_bias_tags(
    avg: float, high: float, low: float, daily_isk: float, orders: float, expected_tag: str
) -> None:
    bias, tag = calc_fill_bias(avg, high, low, avg_daily_isk=daily_isk, avg_daily_orders=orders)
    assert 0.0 <= bias <= 1.0
    assert tag == expected_tag


def test_satellite_hub_whitelist() -> None:
    assert set(SATELLITE_BUY_HUBS.keys()) == {10000002, 10000043, 10000032}
    jita_hub = satellite_hub_for_region(10000002)
    assert jita_hub is not None and jita_hub["name"] == "Perimeter"
    assert satellite_hub_for_region(10000030) is None
    assert satellite_hub_for_region(10000042) is None


def test_fill_ease_and_price_deviation() -> None:
    assert calc_fill_ease(0.5, 25.0, 200_000_000.0) == ("fast", "fast")
    assert calc_fill_ease(0.88, 25.0, 200_000_000.0) == ("slow", "fast")
    assert calc_fill_ease(0.12, 25.0, 200_000_000.0) == ("fast", "slow")
    assert calc_fill_ease(0.5, 2.0, 200_000_000.0) == ("slow", "slow")
    assert calc_fill_ease(0.5, 25.0, 1_000_000.0) == ("slow", "slow")
    assert calc_price_deviation_pct(140.0, 100.0) == 40.0
    assert calc_price_deviation_pct(100.0, 0.0) == 0.0


def test_trade_profile_falls_back_to_char_config(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from services.esi import char_config_resolver, character_trade_profile

    monkeypatch.setattr(
        char_config_resolver,
        "load_all_data",
        lambda: {
            "current": "Trader",
            "characters": {
                "Trader": {
                    "skills": {"会计学": 5, "经纪人关系学": 5, "高级经纪人关系学": 4},
                    "market": {"jita": {"faction_standing": 5.0, "corp_standing": 5.0}},
                    "implants": [None, None, None],
                }
            },
        },
    )
    monkeypatch.setattr(character_trade_profile, "list_token_rows", lambda: [])
    monkeypatch.setattr(character_trade_profile, "_station_corp_and_region", lambda _sid: (1000035, 10000002))
    monkeypatch.setattr(character_trade_profile, "_load_trade_skills", lambda _cid: (0, 0, 0, ""))

    prof = asyncio.run(character_trade_profile.resolve_character_trade_profile(region_id=10000002, char_name="Trader"))
    assert prof["accounting_level"] == 5
    assert prof["broker_relations_level"] == 5
    assert prof["advanced_broker_relations_level"] == 4
    assert prof["standings_source"] == "char_config"
    assert prof["sales_tax_rate"] == pytest.approx(sales_tax_rate(5), rel=1e-5)
    assert prof["npc_broker_rate"] == pytest.approx(npc_broker_rate(5, 5.0, 5.0), rel=1e-5)
