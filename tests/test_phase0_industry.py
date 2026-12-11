"""Phase 0 工业制造、科研与执行计划引擎 P0 修复的最小回归测试。"""

from __future__ import annotations

import pytest

import services.research_calculator as rc
from domain.research import te_percent_to_level
from services import plan_execution
from services.plan_rebuild import compute_child_forest
from services.repositories.plan_repository import PlanRepository


def _clear_singleton_cache() -> None:
    from services.database_manager import get_db

    sdb = get_db()
    if hasattr(sdb._local, "connections"):
        sdb._local.connections.clear()


@pytest.fixture
def industry_db(db_manager):
    """初始化包含蓝图、参考物品、计划与库存表的临时库。"""
    _clear_singleton_cache()
    with db_manager.connect("user") as conn:
        conn.executescript(PlanRepository.SCHEMA)
        conn.executescript(
            "CREATE TABLE IF NOT EXISTS plan_blueprint_bindings ("
            "plan_id INTEGER NOT NULL, blueprint_id INTEGER NOT NULL, runs_used INTEGER DEFAULT 0, "
            "PRIMARY KEY (plan_id, blueprint_id));"
            "CREATE TABLE IF NOT EXISTS user_blueprints ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, hangar_id INTEGER, blueprint_type_id INTEGER NOT NULL, "
            "is_bpo INTEGER DEFAULT 1, me_level INTEGER DEFAULT 0, te_level INTEGER DEFAULT 0, "
            "runs INTEGER DEFAULT 0, quantity INTEGER DEFAULT 1, notes TEXT DEFAULT '', "
            "cost_per_run REAL DEFAULT 0);"
            "CREATE TABLE IF NOT EXISTS hangars ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, solar_system_id INTEGER DEFAULT 30000142);"
            "CREATE TABLE IF NOT EXISTS inventory_items ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, hangar_id INTEGER NOT NULL, type_id INTEGER NOT NULL, "
            "quantity INTEGER NOT NULL DEFAULT 0, cost_price REAL DEFAULT 0, created_at TEXT DEFAULT '', "
            "UNIQUE (hangar_id, type_id));"
        )
    with db_manager.connect("bp") as conn:
        conn.executescript(
            "CREATE TABLE IF NOT EXISTS blueprint_products ("
            "blueprint_type_id INTEGER, activity TEXT, product_type_id INTEGER, quantity INTEGER, probability REAL);"
            "CREATE TABLE IF NOT EXISTS blueprint_materials ("
            "blueprint_type_id INTEGER, activity TEXT, material_type_id INTEGER, quantity INTEGER);"
            "CREATE TABLE IF NOT EXISTS blueprint_activities ("
            "blueprint_type_id INTEGER, activity TEXT, time INTEGER, max_production_limit INTEGER DEFAULT 100);"
        )
    with db_manager.connect("ref") as conn:
        conn.executescript(
            "CREATE TABLE IF NOT EXISTS item ("
            "type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT, group_id INTEGER DEFAULT 0, "
            "category_id INTEGER DEFAULT 0, market_group_id INTEGER DEFAULT 1);"
            "CREATE TABLE IF NOT EXISTS industry_system_costs ("
            "solar_system_id INTEGER, activity TEXT, cost_index REAL);"
        )
    return db_manager


def test_p0_1_research_calculator_uses_blueprint_id_for_invention(industry_db, monkeypatch):
    with industry_db.connect("bp") as conn:
        conn.execute("INSERT INTO blueprint_products VALUES (3002, 'manufacturing', 2002, 1, NULL)")
        conn.execute("INSERT INTO blueprint_materials VALUES (3002, 'manufacturing', 1011, 50)")
        conn.execute("INSERT INTO blueprint_products VALUES (3003, 'invention', 3002, 1, 0.5)")
        conn.execute("INSERT INTO blueprint_materials VALUES (3003, 'invention', 1002, 2)")
        conn.execute("INSERT INTO blueprint_activities VALUES (3003, 'invention', 63900, 10)")

    monkeypatch.setattr(rc, "_prices", lambda ids: {t: (50.0 if t == 1002 else 1.0) for t in ids})
    with industry_db.connect("bp") as conn:
        cost = rc.research_costs_batch(conn, [2002])[2002]
    assert cost is not None
    assert cost >= 200.0


def test_p0_2_te_percent_to_level():
    assert te_percent_to_level(-4) == 0
    assert te_percent_to_level(0) == 0
    assert te_percent_to_level(2) == 1
    assert te_percent_to_level(4) == 2
    assert te_percent_to_level(19) == 9
    assert te_percent_to_level(20) == 10
    assert te_percent_to_level(30) == 10


def test_p0_3_reaction_complete_plan_uses_reaction_output_per_run(industry_db):
    with industry_db.connect("bp") as conn:
        conn.execute("INSERT INTO blueprint_products VALUES (46200, 'reaction', 16672, 100, NULL)")
        conn.execute("INSERT INTO blueprint_activities VALUES (46200, 'reaction', 3600, 100)")
    with industry_db.connect("ref") as conn:
        conn.execute(
            "INSERT INTO item (type_id, zh_name, en_name, market_group_id) "
            "VALUES (46200, '反应配方', 'Reaction Formula', 1)"
        )
    with industry_db.connect("user") as conn:
        conn.execute("INSERT INTO hangars (id, name) VALUES (1, '产出库')")
        conn.execute(
            "INSERT INTO production_plans (id, product_type_id, product_name, blueprint_type_id, "
            "runs, parallels, activity, status, deposit_hangar_id, material_cost) "
            "VALUES (10, 16672, '碳化钨', 46200, 3, 2, 'reaction', 'ready', 1, 6000.0)"
        )

    assert plan_execution.output_per_run(16672, activity="reaction") == 100
    res = plan_execution.complete_plan({"id": 10})
    assert res["ok"] is True
    with industry_db.connect("user") as conn:
        row = conn.execute("SELECT quantity FROM inventory_items WHERE hangar_id=1 AND type_id=16672").fetchone()
    assert row is not None
    assert int(row[0]) == 600


def test_p0_4_stacked_bpc_consumes_covered_lines_on_complete(industry_db):
    with industry_db.connect("bp") as conn:
        conn.execute("INSERT INTO blueprint_products VALUES (3001, 'manufacturing', 2001, 1, NULL)")
        conn.execute("INSERT INTO blueprint_activities VALUES (3001, 'manufacturing', 3600, 100)")
    with industry_db.connect("ref") as conn:
        conn.execute("INSERT INTO item (type_id, zh_name, en_name, market_group_id) VALUES (3001, '蓝图', 'BP', 1)")
    with industry_db.connect("user") as conn:
        conn.execute("INSERT INTO hangars (id, name) VALUES (1, '产出库')")
        conn.execute(
            "INSERT INTO user_blueprints (id, hangar_id, blueprint_type_id, is_bpo, runs, quantity) "
            "VALUES (50, 1, 3001, 0, 10, 3)"
        )
        conn.execute(
            "INSERT INTO production_plans (id, product_type_id, product_name, blueprint_type_id, "
            "runs, parallels, activity, status, deposit_hangar_id) "
            "VALUES (20, 2001, '产品', 3001, 10, 3, 'manufacturing', 'ready', 1)"
        )
        conn.execute("INSERT INTO plan_blueprint_bindings (plan_id, blueprint_id) VALUES (20, 50)")

    res = plan_execution.complete_plan({"id": 20})
    assert res["ok"] is True
    with industry_db.connect("user") as conn:
        bp_row = conn.execute("SELECT id FROM user_blueprints WHERE id=50").fetchone()
    assert bp_row is None


def test_p0_5_compute_child_forest_multiplies_node_parallels(industry_db):
    with industry_db.connect("bp") as conn:
        conn.execute("INSERT INTO blueprint_products VALUES (6001, 'manufacturing', 5001, 1, NULL)")
        conn.execute("INSERT INTO blueprint_activities VALUES (6001, 'manufacturing', 3600, 100)")
        conn.execute("INSERT INTO blueprint_materials VALUES (6001, 'manufacturing', 5002, 600)")
        conn.execute("INSERT INTO blueprint_products VALUES (6002, 'manufacturing', 5002, 100, NULL)")
        conn.execute("INSERT INTO blueprint_activities VALUES (6002, 'manufacturing', 3600, 100)")
        conn.execute("INSERT INTO blueprint_materials VALUES (6002, 'manufacturing', 5003, 10)")
        conn.execute("INSERT INTO blueprint_products VALUES (6003, 'manufacturing', 5003, 1, NULL)")
        conn.execute("INSERT INTO blueprint_activities VALUES (6003, 'manufacturing', 3600, 100)")

    mothers = [
        {
            "id": 1,
            "product_type_id": 5001,
            "runs": 1,
            "parallels": 1,
            "me_level": 0,
            "sub_level": 0,
        }
    ]
    with industry_db.connect("bp", "user", "ref") as conn:
        nodes = compute_child_forest(conn, mothers, stocks={}, existing_parallels={5002: 3})

    assert nodes[5002]["parallels"] == 3
    assert nodes[5002]["runs"] == 2
    assert nodes[5003]["demand"] == 60
    assert nodes[5003]["runs"] == 60


def test_p0_6_ensure_plan_auto_bind_loads_activity_and_blueprint_type_id(industry_db):
    with industry_db.connect("user") as conn:
        conn.execute("INSERT INTO hangars (id, name) VALUES (1, '科研库')")
        conn.execute(
            "INSERT INTO user_blueprints (id, hangar_id, blueprint_type_id, is_bpo, runs, quantity) "
            "VALUES (60, 1, 3001, 1, 0, 1)"
        )
        conn.execute(
            "INSERT INTO production_plans (id, product_type_id, product_name, blueprint_type_id, "
            "runs, parallels, activity, status) "
            "VALUES (30, 3001, '拷贝蓝图', 3001, 5, 2, 'copying', 'pending')"
        )

    assert plan_execution.ensure_plan_auto_bind(30) is True
    assert plan_execution.get_plan_blueprints(30) == [60]
