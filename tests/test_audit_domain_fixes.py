"""审计缺陷修复回归测试套件（覆盖 domain/、services/industry|market|storage/、repositories/ 全部 P0/P1 修复点）。"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from core.cache import TtlLRUCache
from core.cache_generation import run_cache_invalidators
from domain.contract_analysis import buyer_ask_value
from domain.contract_arbitrage import evaluate_contract_arbitrage
from domain.financial_ledger import classify_journal_expense, compute_financial_ledger
from domain.inventory_ledger import InventoryPosition, LedgerEntry, LedgerEventType, apply_ledger_event
from domain.scoring import calc_trade_score
from repositories.inventory_ledger_repo import _LEDGER_POSITIONS_CACHE, InventoryLedgerRepository
from services.industry import (
    bom_decision_service,
    bom_expander,
    esi_job_sync_service,
    hangar_industry_config,
    plan_aggregator_requirements,
    plan_scoring,
    plan_start_gate,
    refining_service,
    research_scoring,
)
from services.industry.plan_execution import start as plan_start
from services.infra import ui_text
from services.infra.schema_baseline_user import init_fresh_user_db
from services.infra.schema_migrations_financial_ledger import FINANCIAL_LEDGER_DDL_STATEMENTS
from services.market import (
    contract_service,
    courier_scanner_service,
    courier_scoring,
    financial_cost_bridge,
    financial_ledger_service,
    liquidation_service,
    logistics_routing,
    scoring_service,
    trade_math,
)
from services.storage import esi_hangar_sync_service, history_parquet_store, inventory_awareness, inventory_queries


def _make_simple_db(path_or_conn: str | sqlite3.Connection):
    class _Db:
        @contextmanager
        def connect(self, *_names: str):
            if isinstance(path_or_conn, sqlite3.Connection):
                yield path_or_conn
            else:
                conn = sqlite3.connect(path_or_conn)
                conn.row_factory = sqlite3.Row
                try:
                    yield conn
                    conn.commit()
                finally:
                    conn.close()

        def direct_connect(self, *_names: str):
            if isinstance(path_or_conn, sqlite3.Connection):
                return path_or_conn
            conn = sqlite3.connect(path_or_conn)
            conn.row_factory = sqlite3.Row
            return conn

        def query_all(self, _name: str, sql: str, params: tuple = ()):
            with self.connect(_name) as conn:
                return conn.execute(sql, params).fetchall()

    return _Db()


def test_aud001_collateral_excluded_from_facility_ops_and_deducted_expenses() -> None:
    """AUD-001: contract_collateral_deposited 归类为 other 且不计入 deducted_expenses。"""
    assert classify_journal_expense("contract_collateral_deposited") == "other"
    res = compute_financial_ledger(
        transactions=[],
        journals=[
            {
                "owner_type": "character",
                "owner_id": 1,
                "date_iso": "2026-12-01T00:00:00Z",
                "ref_type": "contract_collateral_deposited",
                "amount": -5_000_000.0,
                "is_ignored": 0,
            }
        ],
        cost_lots=[],
        owned_entity_ids={1},
    )
    assert res["expense_breakdown"]["facility_ops"] == 0.0
    assert res["kpi"]["deducted_expenses"] == 0.0
    assert res["kpi"]["operating_cashflow"] == 0.0


def test_aud002_lookup_system_security_uses_solar_system_table() -> None:
    """AUD-002: _lookup_system_security 查 solar_system.security。"""
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE solar_system (solar_system_id INTEGER PRIMARY KEY, security REAL)")
    conn.execute("INSERT INTO solar_system VALUES (30000142, 0.9459)")
    sec = hangar_industry_config._lookup_system_security(30000142, _db=_make_simple_db(conn))
    assert sec == pytest.approx(0.9459)
    conn.close()


def test_aud003_and_aud019_bom_decision_market_fee_and_hangar_config(monkeypatch) -> None:
    """AUD-003/019: bom_decision_service 正确累加 broker_init+broker_relist+sales_tax 并接入建筑减免。"""
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE inventory_items (hangar_id INTEGER, type_id INTEGER, quantity INTEGER, cost_price REAL)")
    db = _make_simple_db(conn)
    monkeypatch.setattr(bom_decision_service, "_collect_existing_child_plans", lambda *_a, **_k: {})
    monkeypatch.setattr(bom_decision_service, "_load_hangar_inventory", lambda *_a, **_k: {})
    monkeypatch.setattr(
        bom_decision_service,
        "_find_blueprint_for_product",
        lambda _c, tid, act: (900, 1) if (tid == 100 and act == "manufacturing") else None,
    )
    monkeypatch.setattr(bom_decision_service, "_get_materials", lambda _c, _bp, _act: [(34, 100)])
    monkeypatch.setattr(bom_decision_service, "best_inventory_blueprint", lambda *_a, **_k: None)
    monkeypatch.setattr(
        "services.industry.hangar_industry_config.resolve_hangar_industry_config",
        lambda *_a, **_k: {"structure_mat_saving": 0.9, "structure_cost_mult": 0.95, "facility_tax": 1.0},
    )
    monkeypatch.setattr(
        bom_decision_service.tiered_pricing,
        "get_tiered_prices",
        lambda *_a, **_k: {
            100: {"unit_price": 5000.0, "sell_price": 5000.0, "buy_price": 4500.0},
            34: {"unit_price": 10.0, "sell_price": 10.0, "buy_price": 9.0},
        },
    )
    monkeypatch.setattr(
        bom_decision_service.item_valuation_service,
        "evaluate_plan_cost_breakdown",
        lambda *_a, **_k: {
            "total_mult": 2,
            "metrics": {
                "revenue": 10000.0,
                "breakdown": {"broker_init": 100.0, "broker_relist": 50.0, "sales_tax": 200.0},
            },
        },
    )
    fake_pricing = SimpleNamespace(
        get_adjusted_price=lambda _tid: 10.0,
        get_system_cost_index=lambda *_a: 0.05,
    )
    fake_container = SimpleNamespace(db=db, pricing_service=fake_pricing)
    res = bom_decision_service.build_plan_decision_tree(
        {"id": 1, "product_type_id": 100, "runs": 2, "parallels": 1, "me_level": 0, "mat_hangar_id": 5},
        container=fake_container,
    )
    assert res["market_fee"] == pytest.approx(700.0)
    assert res["tree"]["children"][0]["qty"] == pytest.approx(180.0)
    conn.close()


def test_aud004_inventory_queries_usage_filters_hangar_and_test_bp_and_me() -> None:
    """AUD-004: usage_map 按 mat_hangar_id 过滤、排除测试蓝图并按 ME 计算。"""
    conn = sqlite3.connect(":memory:")
    conn.execute("ATTACH DATABASE ':memory:' AS ref")
    conn.execute("ATTACH DATABASE ':memory:' AS mkt")
    conn.execute("ATTACH DATABASE ':memory:' AS bp")
    conn.executescript(
        """
        CREATE TABLE inventory_items (id INTEGER PRIMARY KEY, hangar_id INTEGER, type_id INTEGER, quantity INTEGER, cost_price REAL);
        CREATE TABLE hangars (id INTEGER PRIMARY KEY, facility_type TEXT, facility_tax REAL, rigs TEXT);
        CREATE TABLE production_plans (
            id INTEGER PRIMARY KEY, product_type_id INTEGER, runs INTEGER, parallels INTEGER,
            activity TEXT, me_level INTEGER, status TEXT, mat_hangar_id INTEGER, solar_system_id INTEGER
        );
        CREATE TABLE ref.item (type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT, category_id INTEGER, group_id INTEGER);
        CREATE TABLE mkt.market_prices (type_id INTEGER, region_id INTEGER, sell_price REAL, buy_price REAL, buy_volume REAL, sell_volume REAL);
        CREATE TABLE bp.blueprint_products (blueprint_type_id INTEGER, product_type_id INTEGER, activity TEXT, quantity INTEGER);
        CREATE TABLE bp.blueprint_activities (blueprint_type_id INTEGER, activity TEXT, time INTEGER);
        CREATE TABLE bp.blueprint_materials (blueprint_type_id INTEGER, activity TEXT, material_type_id INTEGER, quantity INTEGER);

        INSERT INTO hangars VALUES (1, 'npc', NULL, NULL), (2, 'npc', NULL, NULL);
        INSERT INTO inventory_items VALUES (1, 1, 34, 1000, 5.0);
        INSERT INTO ref.item VALUES (34, '三钛', 'Tritanium', 4, 18), (45732, '测试反应堆蓝图', 'Test Reaction Blueprint', 9, 100), (46207, '真实蓝图', 'Real Blueprint', 9, 100);
        INSERT INTO bp.blueprint_products VALUES (45732, 16672, 'manufacturing', 1), (46207, 16672, 'manufacturing', 1);
        INSERT INTO bp.blueprint_activities VALUES (45732, 'manufacturing', 100), (46207, 'manufacturing', 100);
        INSERT INTO bp.blueprint_materials VALUES (45732, 'manufacturing', 34, 999), (46207, 'manufacturing', 34, 100);
        INSERT INTO production_plans VALUES (1, 16672, 2, 1, 'manufacturing', 10, 'pending', 1, NULL);
        INSERT INTO production_plans VALUES (2, 16672, 5, 1, 'manufacturing', 0, 'pending', 2, NULL);
        """
    )
    items = inventory_queries.get_items(1, _db=_make_simple_db(conn))
    assert len(items) == 1
    assert items[0]["plan_usage"] == 180
    conn.close()


def test_aud006_manual_buy_writes_cost_lot_and_patch_owner_scope(tmp_path, monkeypatch) -> None:
    """AUD-006: 手动记账买入同步幂等写 cost_lot_entries，patch_ledger_entry 按主体隔离并联动忽略。"""
    db_path = tmp_path / "user.db"
    conn = sqlite3.connect(str(db_path))
    for sql in FINANCIAL_LEDGER_DDL_STATEMENTS:
        conn.execute(sql)
    conn.execute(
        "INSERT INTO wallet_transactions_archive (owner_type, owner_id, division, transaction_id, date_iso, type_id, quantity, unit_price, is_buy) "
        "VALUES ('character', 101, 1, -1, '2026-12-01T00:00:00Z', 34, 10, 5.0, 0)"
    )
    conn.commit()
    conn.close()
    monkeypatch.setattr(
        financial_ledger_service, "get_container", lambda: SimpleNamespace(db=_make_simple_db(str(db_path)))
    )
    res = financial_ledger_service.add_manual_ledger_entry(
        type_id=587, side="buy", quantity=4, unit_price=1000.0, date_iso="2026-12-02T00:00:00Z"
    )
    assert res["ok"] is True
    tx_id = res["transaction_id"]
    with sqlite3.connect(str(db_path)) as c:
        lot = c.execute(
            "SELECT source_kind, owner_type, owner_id, source_ref_id, quantity, unit_cost, is_ignored "
            "FROM cost_lot_entries WHERE source_ref_id = ?",
            (tx_id,),
        ).fetchone()
    assert lot == ("manual_buy", "manual", 0, tx_id, 4.0, 1000.0, 0)

    financial_ledger_service.patch_ledger_entry("transaction", -1, is_ignored=True, owner_type="manual", owner_id=0)
    with sqlite3.connect(str(db_path)) as c:
        char_ignored = c.execute(
            "SELECT is_ignored FROM wallet_transactions_archive WHERE owner_type='character' AND transaction_id=-1"
        ).fetchone()[0]
        manual_lot_ignored = c.execute(
            "SELECT is_ignored FROM cost_lot_entries WHERE source_kind='manual_buy' AND source_ref_id=?",
            (tx_id,),
        ).fetchone()[0]
    assert char_ignored == 0
    if tx_id == -1:
        assert manual_lot_ignored == 1
    else:
        financial_ledger_service.patch_ledger_entry(
            "transaction", tx_id, is_ignored=True, owner_type="manual", owner_id=0
        )
        with sqlite3.connect(str(db_path)) as c:
            manual_lot_ignored = c.execute(
                "SELECT is_ignored FROM cost_lot_entries WHERE source_kind='manual_buy' AND source_ref_id=?",
                (tx_id,),
            ).fetchone()[0]
        assert manual_lot_ignored == 1


def test_aud010_trade_score_profit_per_m3_uses_total_volume() -> None:
    """AUD-010: profit_per_m3 应除以 volume_m3 * quantity。"""
    prices = SimpleNamespace(get_volume=lambda *_a, **_k: 1_000_000)
    r1 = calc_trade_score(
        type_id=34,
        buy_price=100.0,
        sell_price=200.0,
        volume_m3=2.0,
        prices=prices,
        char_config={},
        buy_hub="Jita",
        sell_hub="Jita",
        quantity=1,
    )
    r10 = calc_trade_score(
        type_id=34,
        buy_price=100.0,
        sell_price=200.0,
        volume_m3=2.0,
        prices=prices,
        char_config={},
        buy_hub="Jita",
        sell_hub="Jita",
        quantity=10,
    )
    assert r10["profit_per_m3"] == pytest.approx(r1["profit_per_m3"], abs=0.02)


def test_aud011_buyer_ask_value_skips_bpc() -> None:
    """AUD-011: buyer_ask_value 遇 BPC 跳过 BPO 市价并计入 missing。"""
    total, priced, missing = buyer_ask_value(
        [{"type_id": 777, "quantity": 1, "is_included": False, "is_blueprint_copy": True}],
        {777: 10_000_000.0},
    )
    assert total == 0.0
    assert priced == 0
    assert missing == 1


def test_aud012_contract_arbitrage_bpo_no_sell_fallback_and_no_double_tax() -> None:
    """AUD-012: BPO 无买单时不拿 p_sell 充当 bpo_buy_value；纯 BPO 不把制造税叠加进 sell_tax_fee。"""
    bp_id = 777
    res = evaluate_contract_arbitrage(
        {"type": "item_exchange", "price": 100.0},
        [{"type_id": bp_id, "quantity": 1, "is_included": True, "is_blueprint_copy": False}],
        {},
        {bp_id: 1_000.0, 778: 500.0, 34: 10.0},
        recipes={bp_id: {"product_type_id": 778, "output_qty": 1, "materials": [(34, 10)]}},
        blueprint_type_ids={bp_id},
        sales_tax_rate=0.05,
        broker_fee_rate=0.02,
    )
    assert res["bpo_buy_value"] == 0.0
    assert res["bpo_sell_value"] == 1_000.0
    assert res["sell_tax_fee"] == pytest.approx(70.0)
    assert res["bpo_mfg_sell_tax_fee"] == pytest.approx(35.0)


def test_aud013_contract_service_passes_trade_profile_rates(monkeypatch) -> None:
    """AUD-013: load_exchange_contracts 向 blueprint_exchange_metrics 传递默认/角色税费率。"""
    captured: dict[str, float] = {}
    monkeypatch.setattr(
        contract_service, "_contract_rows", lambda *_a: [{"contract_id": 1, "type": "item_exchange", "price": 10.0}]
    )
    monkeypatch.setattr(
        contract_service, "_items_by_contract", lambda *_a: {1: [{"type_id": 777, "quantity": 1, "is_included": True}]}
    )
    monkeypatch.setattr(contract_service, "_blueprint_type_ids", lambda *_a: {777})
    monkeypatch.setattr(contract_service, "_recipes_for", lambda *_a: {})
    monkeypatch.setattr(contract_service, "price_map_for", lambda *_a: {777: 100.0})
    monkeypatch.setattr(contract_service, "_attach_icons", lambda *_a: None)
    monkeypatch.setattr(contract_service, "_attach_places", lambda *_a: None)
    monkeypatch.setattr(contract_service, "_attach_issuers", lambda *_a: None)
    monkeypatch.setattr(
        "services.esi.char_config_resolver.resolve_char_config",
        lambda: {"skills": {"会计学": 0, "经纪人关系学": 0}, "market": {}},
    )

    def _spy(*_a, **kw):
        captured["sales_tax_rate"] = kw.get("sales_tax_rate", -1.0)
        captured["broker_fee_rate"] = kw.get("broker_fee_rate", -1.0)
        return {"market_value": 100.0}

    monkeypatch.setattr(contract_service.ca, "blueprint_exchange_metrics", _spy)
    contract_service.load_exchange_contracts(10000002)
    assert captured == {"sales_tax_rate": 0.075, "broker_fee_rate": 0.03}


def test_aud014_cost_bridge_accepts_explicit_owner(tmp_path) -> None:
    """AUD-014: record_local_plan_cost_lot 支持显式 owner_type/owner_id。"""
    db_path = tmp_path / "user.db"
    with sqlite3.connect(str(db_path)) as conn:
        assert financial_cost_bridge.record_local_plan_cost_lot(
            conn,
            plan_id=12,
            product_type_id=587,
            quantity=2,
            unit_cost=100.0,
            owner_type="character",
            owner_id=42,
        )
        row = conn.execute("SELECT owner_type, owner_id FROM cost_lot_entries WHERE source_ref_id=12").fetchone()
    assert row == ("character", 42)


def test_aud015_liquidation_undercut_tolerance_and_positive_refund(monkeypatch) -> None:
    """AUD-015: liquidation_service undercut 容差为 1e-6，正额日志冲减费用而非 abs 叠加。"""
    import asyncio

    async def _fake_fetch(_cid):
        return (
            [
                {
                    "order_id": 1,
                    "type_id": 34,
                    "region_id": 10000002,
                    "price": 100.00,
                    "volume_remain": 10,
                    "is_buy_order": False,
                }
            ],
            [],
            [
                {"ref_type": "brokers_fee", "amount": -100.0},
                {"ref_type": "brokers_fee", "amount": 25.0},
            ],
            False,
        )

    async def _fake_profile(*_a, **_k):
        return {"character_name": "Pilot", "sales_tax_rate": 0.05, "npc_broker_rate": 0.02}

    monkeypatch.setattr(liquidation_service, "_fetch_character_orders_and_wallet", _fake_fetch)
    monkeypatch.setattr(liquidation_service, "list_token_rows", lambda: [{"character_id": 1}])
    monkeypatch.setattr(liquidation_service, "resolve_character_trade_profile", _fake_profile)
    monkeypatch.setattr(
        liquidation_service,
        "_load_liquidation_metadata",
        lambda _tids: ({34: ("三钛", "Tritanium")}, {(34, 10000002): (90.0, 99.995)}),
    )
    res = asyncio.run(liquidation_service.analyze_liquidation(character_id=1, period_days=30))
    assert res["kpi"]["total_broker_fees"] == 75.0
    assert "undercut" in res["items"][0]["flags"]


def test_aud016_ledger_cache_invalidation_zero_cost_adjust_and_mixed_hangars(tmp_path) -> None:
    """AUD-016: 账本写后失效缓存、支持显式成本归零、跨机库混用未迁移机库不丢库存。"""
    pos = apply_ledger_event(
        InventoryPosition(available_qty=10, avg_unit_cost=50.0),
        LedgerEntry(
            idempotency_key="k0",
            hangar_id=1,
            type_id=34,
            event_type=LedgerEventType.STOCK_ADJUST,
            qty_delta=0,
            unit_cost=0.0,
            note="cost_adjust",
        ),
    )
    assert pos.avg_unit_cost == 0.0

    db_path = tmp_path / "user.db"
    init_fresh_user_db(db_path)
    repo = InventoryLedgerRepository(db_path)
    repo.append_entry(
        LedgerEntry(
            idempotency_key="k1",
            hangar_id=1,
            type_id=34,
            event_type=LedgerEventType.STOCK_IN,
            qty_delta=10,
            unit_cost=20.0,
        )
    )
    assert (1, 34) in repo.compute_positions(hangar_id=1)
    assert len(_LEDGER_POSITIONS_CACHE._cache) >= 1
    repo.append_entry(
        LedgerEntry(
            idempotency_key="k2",
            hangar_id=1,
            type_id=34,
            event_type=LedgerEventType.STOCK_OUT,
            qty_delta=-3,
        )
    )
    assert len(_LEDGER_POSITIONS_CACHE._cache) == 0

    with sqlite3.connect(str(db_path)) as conn:
        conn.execute("INSERT INTO hangars (id, name) VALUES (1, 'L1'), (2, 'Legacy')")
        conn.execute("INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price) VALUES (2, 34, 5, 10.0)")
        conn.commit()
    cost_map = inventory_queries.get_inventory_cost_map(_db=_make_simple_db(str(db_path)))
    assert cost_map[34][0] == 12


def test_aud017_inventory_awareness_multiplies_output_and_excludes_science(tmp_path, monkeypatch) -> None:
    """AUD-017: in_production_qty 乘单轮产出并排除科研计划。"""
    db_path = tmp_path / "mix.db"
    with sqlite3.connect(str(db_path)) as conn:
        conn.executescript(
            """
            CREATE TABLE production_plans (product_type_id INTEGER, runs INTEGER, parallels INTEGER, status TEXT, activity TEXT);
            CREATE TABLE blueprint_products (blueprint_type_id INTEGER, product_type_id INTEGER, activity TEXT, quantity INTEGER);
            CREATE TABLE blueprint_activities (blueprint_type_id INTEGER, activity TEXT, time INTEGER);
            CREATE TABLE item (type_id INTEGER, zh_name TEXT, en_name TEXT);
            INSERT INTO production_plans VALUES (16672, 2, 3, 'in_progress', 'manufacturing');
            INSERT INTO production_plans VALUES (16672, 5, 1, 'in_progress', 'invention');
            INSERT INTO blueprint_products VALUES (46207, 16672, 'manufacturing', 100);
            INSERT INTO blueprint_activities VALUES (46207, 'manufacturing', 60);
            """
        )
    monkeypatch.setattr(inventory_awareness, "get_container", lambda: SimpleNamespace(db=_make_simple_db(str(db_path))))
    monkeypatch.setattr(inventory_awareness.user_settings, "get_include_corp_wallet", lambda: True)
    inventory_awareness.invalidate_inventory_awareness_cache()
    aware = inventory_awareness.get_inventory_awareness(force=True)
    assert aware[16672]["in_production_qty"] == 600


def test_aud018_start_plan_force_shortfall_estimates_cost(monkeypatch) -> None:
    """AUD-018: allow_short=True 强启缺料时按参考市价补足 cost_total。"""
    captured_snap: dict[str, str] = {}

    class _Conn:
        def execute(self, sql, params=()):
            if "material_cost_snapshot=?" in sql:
                captured_snap["json"] = params[1]
            return SimpleNamespace(rowcount=1, fetchone=lambda: None, fetchall=lambda: [])

    class _Db:
        @contextmanager
        def connect(self, *_a):
            yield _Conn()

    monkeypatch.setattr(plan_start, "_container", lambda: SimpleNamespace(db=_Db()))
    monkeypatch.setattr(plan_start, "_plan_status", lambda _pid: "pending")
    monkeypatch.setattr(plan_start, "_active_plans_for_material_check", lambda: [])
    monkeypatch.setattr(plan_start, "check_materials", lambda *_a, **_k: [{"type_id": 34, "need": 100, "missing": 60}])
    monkeypatch.setattr(plan_start, "get_plan_binding_state", lambda _pid: {"bound": [1]})
    monkeypatch.setattr(plan_start, "_plan_activity", lambda *_a: "manufacturing")
    monkeypatch.setattr(plan_start, "_blueprint_kind_violation", lambda *_a: None)
    monkeypatch.setattr(plan_start, "get_plan_runs_map", lambda *_a: {})
    monkeypatch.setattr(plan_start, "_binding_shortfall", lambda *_a, **_k: None)
    monkeypatch.setattr("services.storage.inventory_manager.get_hangar_system_id", lambda _h: 30000142)
    monkeypatch.setattr("services.storage.inventory_manager.get_hangar_cost_map", lambda _h: {34: 10.0})
    monkeypatch.setattr("services.storage.inventory_manager.deduct_item", lambda *_a, **_k: 40)
    monkeypatch.setattr("services.storage.inventory_manager.get_item_price", lambda _tid: 12.0)
    monkeypatch.setattr("services.market.financial_cost_bridge.is_esi_bound_hangar", lambda _h: False)

    import json

    res = plan_start.start_plan({"id": 9, "runs": 1, "parallels": 1}, mat_hangar_id=1, allow_short=True)
    assert res["ok"] is True
    assert json.loads(captured_snap["json"])["total"] == pytest.approx(1000.0)


def test_aud019_research_invention_fees_per_run_divides_total_attempts(monkeypatch) -> None:
    """AUD-019: 发明 fees_per_run 按 total_attempts = runs * parallels 均摊，并透传 mat_hangar_id。"""
    bp_conn = sqlite3.connect(":memory:")
    bp_conn.execute("ATTACH DATABASE ':memory:' AS ref")
    bp_conn.executescript(
        """
        CREATE TABLE blueprints (blueprint_type_id INTEGER, max_production_limit INTEGER);
        CREATE TABLE blueprint_activities (blueprint_type_id INTEGER, activity TEXT, time INTEGER);
        CREATE TABLE blueprint_materials (blueprint_type_id INTEGER, activity TEXT, material_type_id INTEGER, quantity INTEGER);
        CREATE TABLE blueprint_products (blueprint_type_id INTEGER, activity TEXT, product_type_id INTEGER, quantity INTEGER, probability REAL);
        CREATE TABLE blueprint_skills (blueprint_type_id INTEGER, activity TEXT, skill_type_id INTEGER);
        CREATE TABLE ref.item (type_id INTEGER, zh_name TEXT, en_name TEXT);
        CREATE TABLE market_prices (type_id INTEGER, region_id INTEGER, adjusted_price REAL, sell_price REAL, buy_price REAL, fetch_time TEXT);
        INSERT INTO blueprints VALUES (2001, 10), (1001, 10);
        INSERT INTO blueprint_activities VALUES (1001, 'invention', 3600);
        INSERT INTO blueprint_products VALUES (1001, 'invention', 2001, 1, 0.5);
        INSERT INTO blueprint_products VALUES (2001, 'manufacturing', 3001, 1, 1.0);
        INSERT INTO ref.item VALUES (3001, 'T2船', 'T2 Ship');
        """
    )
    monkeypatch.setattr("core.container.get_container", lambda: SimpleNamespace(db=_make_simple_db(bp_conn)))
    monkeypatch.setattr(
        research_scoring,
        "invention_plan_cost",
        lambda **_k: {
            "material_cost": 0.0,
            "fee": 6000.0,
            "total_cost": 6000.0,
            "materials": [],
            "success_rate": 0.5,
            "attempts": 6,
            "runs_per_bpc": 1,
            "bpc_unit_cost": 1000.0,
            "output_runs": 3,
            "expected_runs": 3.0,
            "max_output_runs": 6,
            "is_actual": False,
        },
    )
    monkeypatch.setattr(research_scoring, "materials_with_names", lambda *_a, **_k: [])
    seen: dict[str, object] = {}

    def _mfg_spy(plan_arg, *_a, **_k):
        seen["mat_hangar_id"] = plan_arg.get("mat_hangar_id")
        return {"revenue": 10000.0, "material_cost": 2000.0, "fees": 500.0}

    res = research_scoring.calculate_research_metrics(
        plan_data={"product_type_id": 2001, "blueprint_type_id": 2001, "mat_hangar_id": 7},
        char_config={},
        activity="invention",
        mat_hub="Jita",
        sell_hub="Jita",
        price_type_mat="sell",
        price_type_prod="sell",
        system_id=30000142,
        effective_system_id=30000142,
        structure_cost_mult=1.0,
        structure_time_mod=1.0,
        fac_tax=0.0,
        runs=2,
        parallels=3,
        mfg_calc_fn=_mfg_spy,
    )
    assert res["fees_per_run"] == pytest.approx(1000.0)
    assert seen["mat_hangar_id"] == 7
    bp_conn.close()


def test_aud020_services_caches_registered_and_bounded() -> None:
    """AUD-020: scoring_service / history_parquet_store / esi_hangar_sync_service / courier_scoring 缓存可失效且有上限。"""
    sc = TtlLRUCache(max_size=10)
    svc = scoring_service.ScoringService(None, sc)  # type: ignore[arg-type]
    sc.set("k", 1)
    scoring_service._research_cost_cache.set("r", 1.0)
    history_parquet_store._LATEST_DATE_CACHE[("d", None)] = (9999999999.0, 0, "2026-12-01")
    esi_hangar_sync_service._CORP_NAME_CACHE[123] = (9999999999.0, "Corp")
    courier_scoring._PUBLIC_STRUCTURES_CACHE = (9999999999.0, {1000000000001})

    run_cache_invalidators()
    assert svc._cache.get("k") is None
    assert scoring_service._research_cost_cache.get("r") is None
    assert len(history_parquet_store._LATEST_DATE_CACHE) == 0
    assert len(esi_hangar_sync_service._CORP_NAME_CACHE) == 0
    assert courier_scoring._PUBLIC_STRUCTURES_CACHE[1] == set()


def test_aud021_start_gate_group_isolation_and_best_blueprint_row() -> None:
    """AUD-021: 子项抵扣按分组隔离；best_blueprint_levels 取单张最优行且排除测试蓝图。"""
    assert (
        plan_start_gate._child_belongs_to_plan(
            {"group_number": 2, "source_mother_ids": "20"},
            {"id": 10, "group_number": 1},
        )
        is False
    )
    assert (
        plan_start_gate._child_belongs_to_plan(
            {"group_number": 1, "source_mother_ids": "10,20"},
            {"id": 10, "group_number": 1},
        )
        is True
    )

    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE blueprint_products (blueprint_type_id INTEGER, product_type_id INTEGER, activity TEXT, quantity INTEGER);
        CREATE TABLE blueprint_activities (blueprint_type_id INTEGER, activity TEXT, time INTEGER);
        CREATE TABLE item (type_id INTEGER, zh_name TEXT, en_name TEXT);
        CREATE TABLE user_blueprints (blueprint_type_id INTEGER, is_bpo INTEGER, me_level INTEGER, te_level INTEGER);
        INSERT INTO item VALUES (45732, '测试蓝图', 'Test BP'), (46207, '真实蓝图', 'Real BP');
        INSERT INTO blueprint_products VALUES (45732, 16672, 'manufacturing', 1), (46207, 16672, 'manufacturing', 1);
        INSERT INTO blueprint_activities VALUES (45732, 'manufacturing', 10), (46207, 'manufacturing', 10);
        INSERT INTO user_blueprints VALUES (46207, 1, 10, 12), (46207, 0, 5, 20);
        """
    )
    levels = plan_scoring.best_blueprint_levels(_make_simple_db(conn), [16672])
    assert levels[16672] == (10, 12)
    conn.close()


def test_aud048_english_labels_in_services(monkeypatch) -> None:
    """AUD-048: plan_aggregator_requirements 与 esi_job_sync_service 在英文模式下返回英文。"""
    monkeypatch.setattr(ui_text, "is_english", lambda: True)
    assert esi_job_sync_service._activity_label(1) == "Manufacturing"
    assert esi_job_sync_service._activity_label(99) == "Job 99"
    assert "Blueprint" in plan_aggregator_requirements._source_label("manufacturing")


def test_p2_refining_logistics_bom_and_courier_unreachable(monkeypatch) -> None:
    """P2: trade_math 委托、refining remainder_qty、logistics 兜底跳数、BOM 合并叶子、不可达 isk_per_jump=None。"""
    assert trade_math.next_sell_price(1000.0) == 999.9
    assert logistics_routing.TRADE_HUB_DISTANCES[("Jita", "Amarr")] == 45
    assert logistics_routing.TRADE_HUB_DISTANCES[("Amarr", "Jita")] == 45

    pricing = SimpleNamespace(get_price=lambda tid, *_a: 10.0 if tid == 34 else 2.0)
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE item (type_id INTEGER, portion_size INTEGER, category_id INTEGER, en_group_name TEXT, zh_name TEXT, en_name TEXT)"
    )
    conn.execute(
        "INSERT INTO item VALUES (1230, 100, 25, 'Veldspar', '凡晶石', 'Veldspar'), (34, 1, 4, 'Mineral', '三钛', 'Tritanium')"
    )
    conn.execute("CREATE TABLE reprocessing_materials (type_id INTEGER, material_type_id INTEGER, quantity INTEGER)")
    conn.execute("INSERT INTO reprocessing_materials VALUES (1230, 34, 400)")
    rs = refining_service.RefiningService(_make_simple_db(conn), pricing)
    out = rs.calc_value(1230, 250, yield_override=0.5)
    assert out["remainder_qty"] == 50
    assert out["input_value"] == pytest.approx(400.0)
    conn.close()

    monkeypatch.setattr(
        bom_expander,
        "_expand",
        lambda *_a, **_k: bom_expander.BomNode(
            type_id=1,
            name="Root",
            quantity=1,
            base_quantity=1,
            is_intermediate=True,
            subtotal=20.0,
            children=[
                bom_expander.BomNode(
                    type_id=34,
                    name="Trit",
                    quantity=5,
                    base_quantity=5,
                    is_intermediate=False,
                    unit_price=2.0,
                    subtotal=10.0,
                    depth=1,
                ),
                bom_expander.BomNode(
                    type_id=34,
                    name="Trit",
                    quantity=5,
                    base_quantity=5,
                    is_intermediate=False,
                    unit_price=2.0,
                    subtotal=10.0,
                    depth=1,
                ),
            ],
        ),
    )
    monkeypatch.setattr(bom_expander, "_default_db", lambda: _make_simple_db(sqlite3.connect(":memory:")))
    exp = bom_expander.expand_bom(1, 1)
    assert len(exp["raw_materials"]) == 1
    assert exp["raw_materials"][0]["total_qty"] == 10.0

    # 不可达合同 isk_per_jump 必须返回 None
    monkeypatch.setattr(courier_scanner_service, "_ensure_tables", lambda: None)
    c_conn = sqlite3.connect(":memory:")
    c_conn.row_factory = sqlite3.Row
    c_conn.execute(
        "CREATE TABLE public_contracts (contract_id INTEGER, region_id INTEGER, type TEXT, title TEXT, reward REAL, "
        "collateral REAL, volume REAL, days_to_complete INTEGER, date_issued TEXT, date_expired TEXT, "
        "start_location_id INTEGER, end_location_id INTEGER, issuer_id INTEGER, issuer_corporation_id INTEGER, "
        "fetch_time TEXT)"
    )
    c_conn.execute(
        "INSERT INTO public_contracts VALUES (1, 10000002, 'courier', '', 1000000, 1000, 100, 3, '', '', 60003760, 60008494, 1, 1, '2026-12-01T00:00:00Z')"
    )
    monkeypatch.setattr(courier_scanner_service, "get_db", lambda: _make_simple_db(c_conn))
    monkeypatch.setattr(
        courier_scanner_service,
        "_load_station_meta",
        lambda _ids: {
            60003760: ("Jita", 30000142, "Jita", 0.95),
            60008494: ("Amarr", 30002187, "Amarr", 1.0),
        },
    )
    monkeypatch.setattr(courier_scanner_service.logistics, "get_system_name", lambda _sid: "Sys")
    monkeypatch.setattr(
        courier_scanner_service.logistics,
        "compute_safe_routes_batch",
        lambda pairs, **_k: {pair: {"jumps": None, "high_risk_systems": [], "lowsec_systems": []} for pair in pairs},
    )
    rows = courier_scanner_service.scan_courier_contracts(
        region_id=10000002,
        npc_only=True,
        route_mode="shortest",
        avoid_gank_systems=False,
    )
    assert rows["items"][0]["isk_per_jump"] is None
    assert rows["items"][0]["total_isk_per_jump"] is None
    assert rows["items"][0]["isk_per_m3_jump"] is None
    c_conn.close()
