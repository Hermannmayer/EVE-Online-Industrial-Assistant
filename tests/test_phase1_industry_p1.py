"""Phase 1 工业引擎 P1 修复与 SQLite IN 分块回归测试。"""

from __future__ import annotations

import json

import pytest

from services import inventory_manager
from services.hangar_industry_config import resolve_rig_multipliers
from services.plan_aggregator import (
    aggregate_procurement,
    calculate_output_with_overflow,
    check_inventory,
    collect_direct_materials,
    get_market_prices,
)
from services.plan_execution import cancel_plan
from services.research_calculator import research_costs_batch


def test_calculate_output_with_overflow_multiplies_per_run(temp_db):
    with temp_db.connect("bp") as conn:
        conn.execute("DELETE FROM blueprint_products WHERE blueprint_type_id=3001")
        conn.execute("INSERT INTO blueprint_products VALUES (3001, 'manufacturing', 2001, 10)")
    with temp_db.connect("mkt") as conn:
        conn.execute(
            "INSERT OR REPLACE INTO market_prices (type_id, region_id, sell_price, buy_price) VALUES (2001, 10000002, 12.5, 10.0)"
        )

    plan = {
        "product_type_id": 2001,
        "product_name": "弹药",
        "runs": 2,
        "parallels": 3,
        "me_level": 0,
        "sub_level": 0,
        "status": "pending",
    }
    with temp_db.connect("user", "ref", "bp", "mkt") as conn:
        out = calculate_output_with_overflow(conn, [plan])

    assert out[0]["total_qty"] == 60
    assert out[0]["plan_value"] == pytest.approx(60 * 12.5)


def test_reaction_plan_supported_in_procurement_and_direct_materials(temp_db):
    with temp_db.connect("ref") as conn:
        conn.execute(
            "INSERT OR REPLACE INTO item (type_id, zh_name, en_name, volume) VALUES (5001, '反应产物', 'Reaction Product', 1.0)"
        )
        conn.execute(
            "INSERT OR REPLACE INTO item (type_id, zh_name, en_name, volume) VALUES (5002, '反应原料', 'Reaction Input', 0.5)"
        )
    with temp_db.connect("bp") as conn:
        conn.execute("INSERT INTO blueprint_activities VALUES (5501, 'reaction', 3600)")
        conn.execute("INSERT INTO blueprint_products VALUES (5501, 'reaction', 5001, 4)")
        conn.execute("INSERT INTO blueprint_materials VALUES (5501, 'reaction', 5002, 25, 0)")
    with temp_db.connect("mkt") as conn:
        conn.execute(
            "INSERT OR REPLACE INTO market_prices (type_id, region_id, sell_price, buy_price) VALUES (5002, 10000002, 10.0, 8.0)"
        )

    plan = {"product_type_id": 5001, "runs": 3, "parallels": 2, "me_level": 10, "activity": "reaction"}
    with temp_db.connect("user", "ref", "bp", "mkt") as conn:
        rows, cost, vol = aggregate_procurement(conn, [plan], price_type="sell")
        mats = collect_direct_materials(conn, [plan])

    by_type = {r["type_id"]: r for r in rows}
    assert by_type[5002]["need"] == 150
    assert cost == pytest.approx(150 * 10.0)
    assert vol == pytest.approx(150 * 0.5)
    assert mats[5002]["total_qty"] == 150


def test_rig_multipliers_ignore_missing_rig_without_dropping_group_filter(temp_db):
    with temp_db.connect("ref") as conn:
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(item)")}
        if "group_id" not in cols:
            conn.execute("ALTER TABLE item ADD COLUMN group_id INTEGER")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS structure_rigs (type_id INTEGER PRIMARY KEY, mat_bonus REAL, time_bonus REAL)"
        )
        conn.execute("INSERT OR REPLACE INTO structure_rigs VALUES (43920, -2.0, 0.0)")
        conn.execute(
            "INSERT OR REPLACE INTO item (type_id, zh_name, en_name, group_id) VALUES (43920, '装备钻机', 'Rig', 1816)"
        )

    mat_mult, time_mult = resolve_rig_multipliers([43920, 999999], activity="invention", _db=temp_db)
    assert mat_mult == 1.0
    assert time_mult == 1.0


def test_cancel_ready_plan_returns_materials(db_manager):
    with db_manager.connect("user") as conn:
        conn.executescript(
            """
            CREATE TABLE hangars (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE);
            CREATE TABLE inventory_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT, hangar_id INTEGER, type_id INTEGER,
                quantity INTEGER, cost_price REAL, created_at TEXT
            );
            CREATE TABLE production_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT, product_type_id INTEGER, runs INTEGER,
                parallels INTEGER, status TEXT, mat_hangar_id INTEGER, started_at TEXT,
                material_short TEXT, deducted_materials TEXT, material_cost_snapshot TEXT,
                assigned_blueprint_id INTEGER
            );
            CREATE TABLE plan_blueprint_bindings (plan_id INTEGER, blueprint_id INTEGER, runs_used INTEGER);
            INSERT INTO hangars (id, name) VALUES (1, '主库');
            INSERT INTO production_plans (
                id, product_type_id, runs, parallels, status, mat_hangar_id,
                started_at, deducted_materials, material_cost_snapshot
            ) VALUES (10, 2001, 1, 1, 'ready', 1, '2026-01-01 00:00:00', ?, ?);
            """
        )
        conn.execute(
            "UPDATE production_plans SET deducted_materials=?, material_cost_snapshot=? WHERE id=10",
            (json.dumps({"1001": 250}), json.dumps({"total": 1250.0, "unit": {"1001": 5.0}})),
        )

    res = cancel_plan({"id": 10, "status": "ready"})
    assert res["ok"] is True
    assert res["returned"] == 250
    with db_manager.connect("user") as conn:
        status = conn.execute("SELECT status FROM production_plans WHERE id=10").fetchone()[0]
        qty = conn.execute("SELECT quantity FROM inventory_items WHERE hangar_id=1 AND type_id=1001").fetchone()[0]
    assert status == "pending"
    assert qty == 250


def test_move_items_handles_null_cost_price(db_manager):
    with db_manager.connect("user") as conn:
        conn.executescript(
            """
            CREATE TABLE inventory_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT, hangar_id INTEGER, type_id INTEGER,
                quantity INTEGER, cost_price REAL, created_at TEXT
            );
            INSERT INTO inventory_items (id, hangar_id, type_id, quantity, cost_price, created_at)
            VALUES (1, 1, 1001, 100, NULL, '2026-01-01 00:00:00');
            INSERT INTO inventory_items (id, hangar_id, type_id, quantity, cost_price, created_at)
            VALUES (2, 2, 1001, 100, 10.0, '2026-01-01 00:00:00');
            """
        )

    inventory_manager.move_items([1], 2)
    with db_manager.connect("user") as conn:
        row = conn.execute(
            "SELECT quantity, cost_price FROM inventory_items WHERE hangar_id=2 AND type_id=1001"
        ).fetchone()
    assert tuple(row) == (200, 5.0)


def test_chunked_in_queries_handle_over_999_ids(temp_db):
    many_ids = list(range(10000, 11100))
    with temp_db.connect("user") as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS inventory_items (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "hangar_id INTEGER, type_id INTEGER, quantity INTEGER, cost_price REAL)"
        )
        conn.execute(
            "INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price) VALUES (1, 10005, 42, 1.0)"
        )

    with temp_db.connect("user", "ref", "bp", "mkt") as conn:
        inv = check_inventory(conn, set(many_ids))
        prices = get_market_prices(conn, set(many_ids))
    assert inv == {10005: 42}
    assert isinstance(prices, dict)

    mats = inventory_manager.get_blueprint_materials_batch(many_ids)
    assert len(mats) == len(many_ids)

    with temp_db.connect("bp") as bp_conn:
        costs = research_costs_batch(bp_conn, many_ids)
    assert len(costs) == len(many_ids)
