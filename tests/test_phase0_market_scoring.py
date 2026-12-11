"""Phase 0 市场分析、评分与大盘指数 P0 修复的最小回归测试。"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta
from unittest.mock import patch

import pytest

from core.eve_formulas import calc_broker_rate, calc_relist_discount, calc_relist_fee, calc_sales_tax_rate
from core.skill_keys import BROKER_RELATIONS
from domain.formulas import calc_job_cost_fees
from domain.research import ACTIVITY_RESEARCH_TE, research_level_time_seconds
from domain.scoring import BlueprintRecipe, Material, calc_manufacturing_score, calc_reaction_score, calc_trade_score
from services import market_index_service as mis
from services.scoring_facade import _research_costs_fingerprint
from services.scoring_service import ScoringService
from ui_qml.workers.score_worker import ScoreW


class _StubPrices:
    def __init__(self, prices: dict[tuple[int, str], float], volume: int = 0, sci: float = 0.05):
        self._prices = prices
        self._volume = volume
        self._sci = sci

    def get_price(self, type_id: int, price_type: str, hub: str | None = None) -> float | None:
        return self._prices.get((type_id, price_type))

    def get_volume(self, type_id: int, vol_type: str = "total", hub: str | None = None) -> int:
        return self._volume

    def get_system_cost_index(self, system_id: int | None, activity: str = "manufacturing", hub: str = "Jita") -> float:
        return self._sci

    def get_adjusted_price(self, type_id: int) -> float | None:
        return self._prices.get((type_id, "adjusted"))


class _FakeConnMgr:
    def __init__(self, mkt_conn: sqlite3.Connection, ref_conn: sqlite3.Connection | None = None):
        self._conns = {"mkt": mkt_conn}
        if ref_conn is not None:
            self._conns["ref"] = ref_conn

    @contextmanager
    def connect(self, *names: str):
        yield self._conns[names[0]]


def test_4_p0_1_trade_cross_hub_uses_sell_rate_and_no_negative_relist():
    char_cfg = {
        "skills": {BROKER_RELATIONS: 0},
        "market": {
            "jita": {"faction_standing": 10.0, "corp_standing": 10.0},
            "amarr": {"faction_standing": 0.0, "corp_standing": 0.0},
        },
    }
    prices = _StubPrices({}, volume=1000)
    res = calc_trade_score(
        type_id=34,
        buy_price=100.0,
        sell_price=200.0,
        volume_m3=1.0,
        prices=prices,
        char_config=char_cfg,
        buy_hub="Jita",
        sell_hub="Amarr",
        quantity=10,
    )
    skills = char_cfg["skills"]
    buy_rate = calc_broker_rate(skills, char_cfg["market"]["jita"])
    sell_rate = calc_broker_rate(skills, char_cfg["market"]["amarr"])
    relist_disc = calc_relist_discount(skills)
    tax_rate = calc_sales_tax_rate(skills)

    expected_sell = (
        2000.0
        - 2000.0 * (sell_rate / 100.0)
        - calc_relist_fee(2000.0, 1000.0, sell_rate, relist_disc)
        - 2000.0 * (tax_rate / 100.0)
    )
    assert buy_rate != sell_rate
    assert res["sell_revenue"] == pytest.approx(round(expected_sell, 2))

    inverted = calc_trade_score(
        type_id=34,
        buy_price=200.0,
        sell_price=100.0,
        volume_m3=1.0,
        prices=prices,
        char_config=char_cfg,
        buy_hub="Jita",
        sell_hub="Amarr",
        quantity=10,
    )
    expected_inv_sell = (
        1000.0
        - 1000.0 * (sell_rate / 100.0)
        - calc_relist_fee(1000.0, 0.0, sell_rate, relist_disc)
        - 1000.0 * (tax_rate / 100.0)
    )
    assert inverted["sell_revenue"] == pytest.approx(round(expected_inv_sell, 2))


def test_4_p0_2_reaction_uses_positive_structure_mult_job_fees_and_mat_mult():
    prices = _StubPrices({(1001, "sell"): 1000.0}, volume=5000, sci=0.10)
    res = calc_reaction_score(
        product_type_id=2001,
        prod_qty=10,
        base_time=3600,
        prod_price=5000.0,
        materials=((1001, "MatA", 10),),
        prices=prices,
        char_config={},
        mat_source_hub="Jita",
        sell_hub="Jita",
        price_type_mat="sell",
        system_id=30000142,
        structure_cost_mult=0.95,
        facility_tax_pct=2.0,
        mat_price_mult=1.5,
    )
    expected_fees = calc_job_cost_fees(
        eiv=0.05 * 50000.0,
        sci=0.10,
        structure_mult=0.95,
        facility_tax=0.02,
    )
    assert res["breakdown"]["material_cost"] == pytest.approx(15000.0)
    assert res["breakdown"]["reaction_install_fee"] == pytest.approx(expected_fees["total_fee"])
    assert res["breakdown"]["structure_cost_mult"] == pytest.approx(0.95)
    assert res["make_cost_per_unit"] == pytest.approx(round((15000.0 + expected_fees["total_fee"]) / 10, 2))


def test_4_p0_3_research_costs_fingerprint_o1_and_score_worker_fallback_none():
    big_costs = {tid: float(tid) * 1.5 for tid in range(1, 200)}
    fp = _research_costs_fingerprint(big_costs, 42)
    assert fp == "63.0"
    assert _research_costs_fingerprint(None, 42) == ""

    worker = ScoreW([{"id": 34}], is_mfg=True, cfg={"hub": "Jita", "char": "", "tax": 0.0})
    with (
        patch("ui_qml.workers.score_worker.get_container") as mock_gc,
        patch("services.inventory_manager.get_default_mat_hangar_system_id", return_value=None),
        patch("services.research_calculator.research_costs_batch", side_effect=RuntimeError("boom")),
    ):
        mock_gc.return_value.market_repo.get_batch_market_snapshot.return_value = {}
        mock_gc.return_value.db.connect.side_effect = RuntimeError("db boom")
        worker._calc_item = lambda row: row  # type: ignore[method-assign]
        worker.run()
    assert worker._research_costs is None


def test_4_p0_4_market_index_splits_region_and_plex_anchors():
    mkt = sqlite3.connect(":memory:")
    mkt.execute(
        "CREATE TABLE price_history ("
        "type_id INTEGER, region_id INTEGER, date TEXT, average REAL, volume INTEGER, "
        "PRIMARY KEY (type_id, region_id, date))"
    )
    mkt.execute("CREATE TABLE global_price_daily (type_id INTEGER, date TEXT, average_price REAL)")
    mkt.execute(mis.MARKET_INDEX_DDL)

    ref = sqlite3.connect(":memory:")
    ref.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY, market_group_id INTEGER, zh_name TEXT, en_name TEXT)")

    base = date(2026, 10, 1)
    mineral_ids = sorted(mis.MPI_TYPES)
    for d_off in range(10):
        day = (base + timedelta(days=d_off)).isoformat()
        for tid in mineral_ids:
            mkt.execute(
                "INSERT INTO price_history VALUES (?, ?, ?, ?, ?)", (tid, mis.JITA_RID, day, 10.0 + d_off, 1000)
            )
            if d_off == 0:
                ref.execute("INSERT INTO item VALUES (?, ?, ?, ?)", (tid, 1857, f"M{tid}", f"M{tid}"))
        mkt.execute("INSERT INTO global_price_daily VALUES (?, ?, ?)", (mis.PLEX_TYPE_ID, day, 5_000_000.0 + d_off))

    partial_day = (base + timedelta(days=10)).isoformat()
    mkt.execute(
        "INSERT INTO price_history VALUES (?, ?, ?, ?, ?)", (mineral_ids[0], mis.JITA_RID, partial_day, 99.0, 10)
    )
    mkt.execute("INSERT INTO global_price_daily VALUES (?, ?, ?)", (mis.PLEX_TYPE_ID, partial_day, 5_100_000.0))

    conn_mgr = _FakeConnMgr(mkt, ref)
    series = mis.get_index_series(["mpi", "plex"], region_id=mis.JITA_RID, _db=conn_mgr)
    by_key = {item["key"]: item["points"] for item in series}
    expected_region_end = (base + timedelta(days=9)).isoformat()

    assert by_key["mpi"][-1]["date"] == expected_region_end
    assert by_key["plex"][-1]["date"] == partial_day
    max_mpi_mat = mkt.execute(
        "SELECT MAX(date) FROM market_index_daily WHERE type_id = ? AND region_id = ?",
        (mis.INDEX_TYPE_IDS["mpi"], mis.JITA_RID),
    ).fetchone()[0]
    assert max_mpi_mat == expected_region_end


def test_4_p0_5_zero_volume_populates_metrics_with_zero_score():
    prices = _StubPrices({(100, "sell"): 10.0, (100, "adjusted"): 10.0}, volume=0, sci=0.01)
    recipe = BlueprintRecipe(
        product_type_id=200,
        blueprint_type_id=201,
        prod_qty=1,
        base_time=3600,
        materials=(Material(type_id=100, name="Tritanium", base_qty=10, wastefactor=10),),
    )
    mfg = calc_manufacturing_score(
        recipe=recipe,
        prod_price=5000.0,
        prices=prices,
        research_cost=0.0,
        char_config={},
        mat_source_hub="Jita",
        sell_hub="Jita",
        price_type_mat="sell",
        bp_me=0,
        bp_te=0,
        system_id=30000142,
        structure_bonus=0.0,
        structure_time_mod=1.0,
        structure_mat_saving=1.0,
        facility_tax_pct=0.0,
        is_alpha=False,
    )
    assert mfg["score"] == 0.0
    assert mfg["profit_per_run"] > 0
    assert mfg["hours_per_run"] > 0
    assert mfg["cost_per_unit"] > 0
    assert mfg["breakdown"]["revenue"] == 5000.0

    trade = calc_trade_score(
        type_id=200,
        buy_price=100.0,
        sell_price=500.0,
        volume_m3=2.0,
        prices=prices,
        char_config={},
        buy_hub="Jita",
        sell_hub="Jita",
        quantity=10,
    )
    assert trade["score"] == 0.0
    assert trade["gross_profit"] > 0
    assert trade["buy_cost"] > 0
    assert trade["profit_per_m3"] > 0

    rxn = calc_reaction_score(
        product_type_id=200,
        prod_qty=1,
        base_time=3600,
        prod_price=5000.0,
        materials=((100, "Tritanium", 10),),
        prices=prices,
        char_config={},
        mat_source_hub="Jita",
        sell_hub="Jita",
        price_type_mat="sell",
        system_id=30000142,
    )
    assert rxn["score"] == 0.0
    assert rxn["profit_per_run"] > 0
    assert rxn["hours_per_run"] > 0
    assert rxn["breakdown"]["revenue"] == 5000.0


def test_3_p0_2_te_research_converts_pct_to_0_10_levels():
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE blueprint_materials (blueprint_type_id INTEGER, activity TEXT, material_type_id INTEGER, quantity INTEGER)"
    )
    conn.execute(
        "CREATE TABLE blueprint_activities (blueprint_type_id INTEGER, activity TEXT, time INTEGER, max_production_limit INTEGER)"
    )
    conn.execute(
        "CREATE TABLE blueprint_skills (blueprint_type_id INTEGER, activity TEXT, skill_type_id INTEGER, level INTEGER)"
    )
    conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT)")
    conn.execute("CREATE TABLE market_prices (type_id INTEGER, sell_price REAL, buy_price REAL)")
    conn.execute(
        "CREATE TABLE user_hangars (id INTEGER PRIMARY KEY, solar_system_id INTEGER, facility_type TEXT, rig_1 TEXT, rig_2 TEXT, rig_3 TEXT, facility_tax REAL)"
    )
    conn.execute("INSERT INTO blueprint_activities VALUES (998, ?, 1000, 10)", (ACTIVITY_RESEARCH_TE,))

    class _FakeDb:
        @contextmanager
        def connect(self, *names: str):
            yield conn

    class _FakeContainer:
        db = _FakeDb()

        def scoring_service(self):
            return ScoringService(self.db, None)

    with (
        patch("core.container.get_container", return_value=_FakeContainer()),
        patch(
            "services.hangar_industry_config.resolve_hangar_industry_config",
            return_value={
                "structure_cost_mult": 1.0,
                "structure_time_mod": 1.0,
                "structure_mat_saving": 1.0,
                "facility_tax": 0.0,
            },
        ),
        patch("services.scoring_service.get_system_cost_index", return_value=0.05),
        patch("services.scoring_service.get_price", return_value=0.0),
    ):
        metrics = ScoringService.calculate_plan_metrics(
            {
                "product_type_id": 999,
                "blueprint_type_id": 998,
                "activity": ACTIVITY_RESEARCH_TE,
                "runs": 20,
                "parallels": 1,
                "te_level": 10,
                "solar_system_id": 30000142,
            },
            {},
        )
    assert metrics["breakdown"]["target_level"] == 10
    assert metrics["breakdown"]["current_level"] == 5
    assert metrics["calculated_time"] == round(research_level_time_seconds(1000, target_level=10, current_level=5))
