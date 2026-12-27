"""F13 回归：材料整批取整、精炼浮点漂移与数量守卫、满级研究、零概率发明与并行数钳制。"""

from __future__ import annotations

import sqlite3
from types import SimpleNamespace

import pytest

from domain.formulas import calc_material_for_runs
from services.industry.plan_scoring import calculate_total_metrics
from services.industry.refining_service import RefiningService


class _RefiningFakeDB:
    """精炼服务所需的最小 ref 库：reprocessing_materials + item。"""

    def __init__(self) -> None:
        self._conn = sqlite3.connect(":memory:")
        self._conn.execute(
            "CREATE TABLE reprocessing_materials (type_id INTEGER, material_type_id INTEGER, quantity REAL)"
        )
        self._conn.execute(
            "CREATE TABLE item (type_id INTEGER, zh_name TEXT, en_name TEXT, volume REAL,"
            " category_id INTEGER, en_group_name TEXT)"
        )
        self._conn.executemany(
            "INSERT INTO item (type_id, zh_name, en_name, volume, category_id, en_group_name)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            [
                (34, "三钛合金", "Tritanium", 0.01, 4, "Material"),
                (1230, "凡晶石", "Veldspar", 0.1, 25, "Veldspar"),
            ],
        )
        self._conn.execute("INSERT INTO reprocessing_materials VALUES (1230, 34, 100.0)")
        self._conn.commit()

    def connect(self, *_names: str) -> sqlite3.Connection:
        return self._conn


class _RefiningFakePricing:
    def __init__(self, prices: dict[int, float]) -> None:
        self._prices = prices

    def get_price(self, type_id: int, *_args: object, **_kwargs: object) -> float | None:
        return self._prices.get(type_id)


def _refining_service() -> RefiningService:
    return RefiningService(_RefiningFakeDB(), pricing_service=_RefiningFakePricing({34: 5.0, 1230: 100.0}))


def test_calc_material_for_runs_keeps_sub_cent_formula_remainder() -> None:
    """100.004 的有效余数必须向上取整到 101，而不是被两位小数截断成 100。"""
    assert calc_material_for_runs(100, me_level=0, runs=1, structure_mat_saving=1.00004) == 101
    assert calc_material_for_runs(100, wastefactor=10, me_level=10, runs=10) == 900


def test_refining_quantity_non_positive_returns_zero() -> None:
    """quantity <= 0 不得产出负数量或带零数量的材料行。"""
    svc = _refining_service()
    for quantity in (0, -5):
        result = svc.calc_value(1230, quantity=quantity)
        assert result["output"] == []
        assert result["total_value"] == 0
        assert result["input_value"] == 0
        assert result["profit"] == 0
        assert result["margin_pct"] == 0


def test_refining_floor_avoids_float_drift() -> None:
    """100 × 0.57 的浮点漂移不能把 57 个产出截成 56。"""
    result = _refining_service().calc_value(1230, quantity=1, yield_override=0.57)
    assert result["yield_rate"] == 0.57
    assert result["output"][0]["qty"] == 57


def _seed_research_metrics_db(db) -> None:
    with db.connect("bp") as conn:
        conn.executescript(
            """
            CREATE TABLE blueprint_materials (
                blueprint_type_id INTEGER, activity TEXT, material_type_id INTEGER, quantity INTEGER);
            CREATE TABLE blueprint_activities (
                blueprint_type_id INTEGER, activity TEXT, time INTEGER, max_production_limit INTEGER);
            INSERT INTO blueprint_activities VALUES (9101, 'research_material', 2100, 0);
            """
        )


def test_research_scoring_no_time_when_current_level_reaches_target(db_manager, monkeypatch) -> None:
    """当前 ME 已 10 级、目标 5 级时，耗时为 0 且不再伪报成 4→5 的 1 级研究。"""
    from services.industry.research_scoring import calculate_research_metrics

    _seed_research_metrics_db(db_manager)
    monkeypatch.setattr("core.container.get_container", lambda: SimpleNamespace(db=db_manager))
    metrics = calculate_research_metrics(
        {"blueprint_type_id": 9101, "me_level": 10},
        {},
        activity="researching_material_efficiency",
        mat_hub="Jita",
        sell_hub="Jita",
        price_type_mat="sell",
        price_type_prod="sell",
        system_id=30000142,
        effective_system_id=30000142,
        structure_cost_mult=1.0,
        structure_time_mod=1.0,
        fac_tax=0.0,
        runs=5,
        parallels=1,
    )
    assert metrics["breakdown"]["current_level"] == 10
    assert metrics["breakdown"]["target_level"] == 5
    assert metrics["breakdown"]["job_count"] == 0
    assert metrics["calculated_time"] == 0
    assert metrics["breakdown"]["time_per_job"] == 0
    assert metrics["total_cost"] == 0.0


def _seed_zero_probability_bp(db) -> None:
    with db.connect("bp") as conn:
        conn.executescript(
            """
            CREATE TABLE blueprint_products (
                blueprint_type_id INTEGER, activity TEXT, product_type_id INTEGER,
                quantity INTEGER, probability REAL);
            CREATE TABLE blueprint_materials (
                blueprint_type_id INTEGER, activity TEXT, material_type_id INTEGER, quantity INTEGER);
            CREATE TABLE blueprint_activities (
                blueprint_type_id INTEGER, activity TEXT, time INTEGER);
            INSERT INTO blueprint_products VALUES (4001, 'manufacturing', 5001, 1, NULL);
            INSERT INTO blueprint_products VALUES (4002, 'manufacturing', 5002, 1, NULL);
            INSERT INTO blueprint_products VALUES (4101, 'invention', 4001, 1, 0.0);
            INSERT INTO blueprint_products VALUES (4102, 'invention', 4002, 1, 0.01);
            INSERT INTO blueprint_materials VALUES (4101, 'invention', 1002, 2);
            INSERT INTO blueprint_materials VALUES (4102, 'invention', 1002, 2);
            INSERT INTO blueprint_activities VALUES (4001, 'manufacturing', 600);
            INSERT INTO blueprint_activities VALUES (4002, 'manufacturing', 600);
            """
        )


def test_research_calculator_keeps_zero_probability(db_manager, monkeypatch) -> None:
    """probability=0.0 不能被当成 100%：成本须与 0.01 概率同口径，而非与 1.0 同口径。"""
    from services.industry import research_calculator as rc

    _seed_zero_probability_bp(db_manager)
    monkeypatch.setattr(rc, "_prices", lambda ids: {})
    monkeypatch.setattr(rc, "_market_prices", lambda ids: {1002: 50.0})
    monkeypatch.setattr(rc, "_batch_installation_sci", lambda solar_system_id: {"invention": 0.0})
    with db_manager.connect("bp") as conn:
        costs = rc.research_costs_batch(conn, [5001, 5002])

    assert costs[5001] == pytest.approx(10000.0)
    assert costs[5002] == pytest.approx(10000.0)


@pytest.mark.parametrize("parallels", [0, -2])
def test_plan_scoring_daily_output_uses_clamped_parallels(parallels: int) -> None:
    """daily_output 必须使用钳位后的并行数：非法 parallels 不能把日产出算成 0。"""
    per_run = {
        "profit_per_run": 0,
        "revenue_per_run": 0,
        "hours_per_run": 1.0,
        "breakdown": {"material_cost": 0, "bp_me": 0, "structure_mat_saving": 1.0},
        "materials": [],
    }
    total = calculate_total_metrics(per_run, runs=1, parallels=parallels)
    assert total["total_daily_output"] == 24.0
