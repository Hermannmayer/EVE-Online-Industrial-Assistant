"""可制造清单缓存闭环、N+1 消除、计划统计缓存与扫描线程池卸载回归测试。"""

from __future__ import annotations

import asyncio
from unittest.mock import MagicMock

from api.routes.query import _items_helpers
from api.routes.query.schemas import ManufacturableRequest, ScoreParams


def test_market_tree_cache_and_invalidation(monkeypatch) -> None:
    """market-tree 二次调用命中缓存，invalidate_manufacturable_caches() 后重算。"""
    _items_helpers.invalidate_manufacturable_caches()
    calls = {"tree": 0}

    class FakeRepo:
        def get_manufacturable_market_tree(self):
            calls["tree"] += 1
            return [{"id": 1, "p": None, "n": "Ships"}]

        def get_all_product_ids(self, _act):
            return [101]

        def get_t1_manufacturable_product_ids(self):
            return {101}

        def get_t2_manufacturable_product_ids(self):
            return set()

        def get_faction_manufacturable_product_ids(self):
            return set()

        def get_product_market_groups(self, _ids):
            return {101: 1}

    fake_container = MagicMock()
    fake_container.blueprint_repo = FakeRepo()
    monkeypatch.setattr(_items_helpers, "get_container", lambda: fake_container)

    from api.routes.query import items as query_items

    monkeypatch.setattr(query_items, "get_container", lambda: fake_container)

    res1 = query_items.get_market_tree(manufacturable_only=True)
    res2 = query_items.get_market_tree(manufacturable_only=True)
    assert res1["count"] == 1
    assert res2["count"] == 1
    assert calls["tree"] == 1

    _items_helpers.invalidate_manufacturable_caches()
    res3 = query_items.get_market_tree(manufacturable_only=True)
    assert res3["count"] == 1
    assert calls["tree"] == 2


def test_manufacturable_no_n_plus_1_and_response_cache(monkeypatch) -> None:
    """默认 tiered 模式下 get_tiered_prices 与 overrides 最多各调 1 次，且二次命中响应缓存。"""
    _items_helpers.invalidate_manufacturable_caches()
    counts = {"tiered": 0, "overrides": 0, "history_regions": []}

    class FakeBpRepo:
        def get_all_product_ids(self, _act):
            return [101, 102]

        def get_t1_manufacturable_product_ids(self):
            return {101, 102}

        def get_t2_manufacturable_product_ids(self):
            return set()

        def get_faction_manufacturable_product_ids(self):
            return set()

    class FakeMarketRepo:
        def get_batch_market_snapshot(self, _ids, _rid):
            return {101: {"bp": 100.0, "sp": 200.0, "bv": 10}, 102: {"bp": 100.0, "sp": 200.0, "bv": 10}}

        def has_any_prices(self):
            return True

    class FakeScoring:
        def calc_manufacturing_score(self, tid, *_args, **_kwargs):
            return {
                "hours_per_run": 1.0,
                "cost_per_unit": 100.0,
                "revenue_per_unit": 200.0,
                "profit_per_run": 100.0,
                "margin_pct": 100.0,
                "isk_per_hour": 100.0,
                "score": 50.0,
                "output_qty": 1.0,
                "materials": [{"type_id": 34, "qty_per_run": 10, "unit_price": 5.0}],
                "breakdown": {"job_cost": 1.0},
            }

    fake_container = MagicMock()
    fake_container.blueprint_repo = FakeBpRepo()
    fake_container.market_repo = FakeMarketRepo()
    fake_container.scoring_service.return_value = FakeScoring()
    monkeypatch.setattr(_items_helpers, "get_container", lambda: fake_container)
    monkeypatch.setattr(
        _items_helpers.market_browser_service,
        "fetch_items",
        lambda *_args, **_kwargs: [
            {"id": 101, "z": "ItemA", "e": "ItemA", "bp": 100.0, "sp": 200.0},
            {"id": 102, "z": "ItemB", "e": "ItemB", "bp": 100.0, "sp": 200.0},
        ],
    )
    monkeypatch.setattr(_items_helpers, "get_stock_and_order_flags", lambda *_a, **_k: {})
    monkeypatch.setattr(_items_helpers, "get_production_state_flags", lambda *_a, **_k: {})

    def fake_history(_ids, region_id, _db=None):
        counts["history_regions"].append(region_id)
        return {101: {"oc": 10, "vol": 50, "stale": False}, 102: {"oc": 10, "vol": 50, "stale": False}}

    monkeypatch.setattr(_items_helpers, "get_history_summary", fake_history)
    monkeypatch.setattr(_items_helpers.inventory_manager, "get_default_mat_hangar_system_id", lambda: None)

    from services.infra import user_settings
    from services.market import tiered_pricing

    override_state: dict[int, dict[str, object]] = {}

    def fake_overrides():
        counts["overrides"] += 1
        return dict(override_state)

    def fake_tiered(*_args, **_kwargs):
        counts["tiered"] += 1
        return {34: {"unit_price": 4.0}}

    monkeypatch.setattr(user_settings, "get_material_price_overrides", fake_overrides)
    monkeypatch.setattr(tiered_pricing, "get_tiered_prices", fake_tiered)

    req = ManufacturableRequest(
        score_params=ScoreParams(hub="Amarr", price_type_mat="tiered"),
    )
    res1 = _items_helpers._run_manufacturable_query(req)
    assert res1["cached"] is False
    assert counts["tiered"] == 1
    assert counts["overrides"] == 1
    assert counts["history_regions"] == [10000043]

    res2 = _items_helpers._run_manufacturable_query(req)
    assert res2["cached"] is True
    assert counts["tiered"] == 1
    assert counts["overrides"] == 2

    req_force = ManufacturableRequest(
        force_refresh=True,
        score_params=ScoreParams(hub="Amarr", price_type_mat="tiered"),
    )
    res3 = _items_helpers._run_manufacturable_query(req_force)
    assert res3["cached"] is False
    assert counts["tiered"] == 2
    assert counts["overrides"] == 3

    # 覆盖价变更必须使响应缓存失效
    override_state[34] = {"mode": "fixed", "price": 9.9}
    res4 = _items_helpers._run_manufacturable_query(req)
    assert res4["cached"] is False
    assert counts["tiered"] == 3


def test_plan_stats_cache_and_invalidation(monkeypatch) -> None:
    """_compute_plan_stats 连续两次命中缓存，失效后重新聚合。"""
    from api.routes.industry import plans as plans_route

    plans_route.invalidate_plan_stats_cache()
    agg_calls = {"n": 0}

    class FakeDb:
        def connect(self, *_args):
            class _Ctx:
                def __enter__(self):
                    return object()

                def __exit__(self, *_a):
                    return False

            return _Ctx()

    def fake_agg(*_args, **_kwargs):
        agg_calls["n"] += 1
        return ([], 1234.0, 56.0)

    monkeypatch.setattr(plans_route.plan_aggregator, "aggregate_procurement", fake_agg)
    monkeypatch.setattr(plans_route.plan_aggregator, "self_made_type_ids", lambda _r: set())
    monkeypatch.setattr(plans_route.user_settings, "get_price_settings", lambda: {"mat_hub": "Jita"})
    monkeypatch.setattr(plans_route.inventory_manager, "get_default_mat_hangar_and_system", lambda: (1, 30000142))

    sample = [{"id": 1, "status": "pending", "materials_ready": 1, "parallels": 2}]
    s1 = plans_route._compute_plan_stats(sample, FakeDb())
    s2 = plans_route._compute_plan_stats(sample, FakeDb())
    assert s1 == s2
    assert agg_calls["n"] == 1

    plans_route.invalidate_plan_stats_cache()
    plans_route._compute_plan_stats(sample, FakeDb())
    assert agg_calls["n"] == 2


def test_hauling_and_station_trading_use_to_thread(monkeypatch) -> None:
    """hauling 与 station_trading 在 cache-miss 时经 asyncio.to_thread 卸载同步计算。"""
    from api.routes.contract_trade import hauling, station_trading

    calls = {"to_thread": 0}
    orig_to_thread = asyncio.to_thread

    async def spy_to_thread(func, *args, **kwargs):
        calls["to_thread"] += 1
        return await orig_to_thread(func, *args, **kwargs)

    monkeypatch.setattr(asyncio, "to_thread", spy_to_thread)
    hauling._HAULING_CACHE.clear()
    station_trading._SCAN_CACHE.clear()

    async def fake_profile(**_k):
        return {
            "sales_tax_rate": 0.036,
            "npc_broker_rate": 0.03,
            "advanced_broker_relations_level": 5,
        }

    monkeypatch.setattr(hauling, "resolve_character_trade_profile", fake_profile)
    monkeypatch.setattr(station_trading, "resolve_character_trade_profile", fake_profile)
    monkeypatch.setattr(
        hauling.logistics,
        "compute_safe_route",
        lambda *_a, **_k: {"jumps": None, "high_risk_systems": []},
    )
    monkeypatch.setattr(hauling, "get_system_kill_map", lambda: {})

    asyncio.run(
        hauling.scan_hauling(
            src_region="Jita",
            dst_region="Amarr",
            ship_capacity_m3=62500.0,
            max_collateral_isk=1_500_000_000.0,
            budget_isk=1_000_000_000.0,
            max_single_item_budget_pct=25.0,
            target_sell_days=3.0,
            max_sell_days=7.0,
            courier_isk_per_m3=0.0,
            courier_isk_per_jump=0.0,
            courier_collateral_pct=0.0,
            max_price_deviation_pct=35.0,
            min_daily_isk=10_000_000.0,
            min_dst_daily_orders=3.0,
            min_dst_daily_vol=0.0,
            max_backlog_days=0.0,
            min_trip_profit=0.0,
            max_unit_volume=0.0,
            limit=50,
        )
    )
    assert calls["to_thread"] >= 1

    class _EmptyCursor:
        def fetchall(self):
            return []

    class _EmptyConn:
        def execute(self, *_a, **_k):
            return _EmptyCursor()

    class _EmptyDb:
        def connect(self, *_a, **_k):
            class _Ctx:
                def __enter__(self):
                    return _EmptyConn()

                def __exit__(self, *_a):
                    return False

            return _Ctx()

    monkeypatch.setattr(station_trading, "get_region_7d_history_cached", lambda *_a, **_k: {})
    monkeypatch.setattr(station_trading, "get_db", lambda: _EmptyDb())

    before_st = calls["to_thread"]
    asyncio.run(
        station_trading.scan_station_trading(
            region_id=10000002,
            buy_relists=2,
            sell_relists=2,
            max_position_isk=100_000_000.0,
            min_daily_isk=50_000_000.0,
            min_daily_orders=5.0,
            min_daily_volume=0.0,
            min_buy_price=0.0,
            max_buy_price=0.0,
            min_breakeven_relists=0,
            max_price_deviation_pct=45.0,
            max_margin_anomaly_pct=60.0,
            limit=20,
        )
    )
    assert calls["to_thread"] > before_st
