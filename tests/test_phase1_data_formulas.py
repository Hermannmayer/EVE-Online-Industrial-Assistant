"""Phase 1 Worker 1C 回归测试：覆盖公式收口、改装件类别、定价分块与可信度、查名回退、合同估值、异动窗口与评分防护。"""

from __future__ import annotations

import math
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta

import pytest

from core import eve_formulas
from domain import contract_analysis as ca
from domain import formulas, rigs, scoring
from domain.ports import PriceProvider
from services import asset_snapshot_service, contract_service, name_resolver
from services.market_movers_service import get_movers
from services.price_history import PRICE_HISTORY_DDL
from services.repositories.market_repository import MarketRepository


class _SqliteDb:
    """最小真实 SQLite 连接管理器（用于 tmp_path 库测试）。"""

    def __init__(self, paths: dict[str, object]) -> None:
        self._paths = paths

    @contextmanager
    def connect(self, *aliases: str):
        primary = aliases[0]
        conn = sqlite3.connect(self._paths[primary])
        conn.row_factory = sqlite3.Row
        for alias in aliases[1:]:
            if alias in self._paths:
                conn.execute(f"ATTACH DATABASE ? AS {alias}", (str(self._paths[alias]),))
        try:
            yield conn
        finally:
            conn.close()


class _StubPrices(PriceProvider):
    def __init__(self, *, mat_price: float = 10.0, adj_price: float = 10.0, volume: int = 1000) -> None:
        self._mat_price = mat_price
        self._adj_price = adj_price
        self._volume = volume

    def get_price(self, type_id: int, price_type: str, hub: str | None = None) -> float | None:
        return self._mat_price

    def get_volume(self, type_id: int, vol_type: str = "total", hub: str | None = None) -> int:
        return self._volume

    def get_system_cost_index(self, system_id: int | None, activity: str = "manufacturing", hub: str = "Jita") -> float:
        return 0.02

    def get_adjusted_price(self, type_id: int) -> float | None:
        return self._adj_price


def test_formulas_single_source_and_clamping():
    assert formulas.INDUSTRY_SKILL_MULT == eve_formulas.INDUSTRY_SKILL_MULT
    assert formulas.ADV_INDUSTRY_SKILL_MULT == eve_formulas.ADV_INDUSTRY_SKILL_MULT
    assert formulas.TE_MULT_PER_LEVEL == eve_formulas.TE_MULT_PER_LEVEL

    assert eve_formulas.calc_sales_tax_rate({"会计学": 20}) == pytest.approx(7.5 * (1 - 0.11 * 5))
    assert eve_formulas.calc_relist_discount({"高级经纪人关系学": 20}) == 80
    assert eve_formulas.calc_broker_rate({"经纪人关系学": 20}, {}, base_rate=2.0) == 1.0
    assert formulas.calc_production_time(1000, industry_skill=30, adv_industry_skill=30, te_level=100) > 0


def test_rig_category_32_is_advanced_medium_ship():
    assert rigs.RIG_CATEGORY_BY_CATEGORY_ID[32] == "advanced_medium_ship"
    assert rigs.rig_category_for_product(category_id=32, group_id=954) == "advanced_medium_ship"


def test_market_repository_chunking_nonpositive_and_reliability(tmp_path):
    mkt_path = tmp_path / "mkt.db"
    conn = sqlite3.connect(mkt_path)
    conn.execute(
        "CREATE TABLE market_prices ("
        "type_id INTEGER, region_id INTEGER, buy_price REAL, sell_price REAL, "
        "adjusted_price REAL DEFAULT 0, buy_volume INTEGER DEFAULT 0, sell_volume INTEGER DEFAULT 0)"
    )
    rows = [(tid, 10000002, 100.0, 120.0, 110.0, 1000, 1000) for tid in range(1, 1101)]
    rows.append((9001, 10000002, 0.0, 0.0, 0.0, 0, 0))
    rows.append((9002, 10000002, -5.0, -10.0, 0.0, 100, 100))
    rows.append((9003, 10000002, 0.0, 500.0, 0.0, 0, 10))  # 无买单对手盘 -> 不可信
    conn.executemany("INSERT INTO market_prices VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
    conn.commit()
    conn.close()

    repo = MarketRepository(_SqliteDb({"mkt": mkt_path}))
    tids = list(range(1, 1101))
    snap = repo.get_batch_market_snapshot(tids, 10000002)
    assert len(snap) == 1100
    adj = repo.get_adjusted_prices(tids)
    assert adj is not None and len(adj) == 1100

    assert repo.get_price(9001, "sell", "Jita") is None
    assert repo.get_price(9002, "buy", "Jita") is None
    reliable = repo.get_prices_by_region([1, 9001, 9002, 9003], 10000002, "sell", reliable_only=True)
    assert reliable == {1: 120.0}


def test_name_resolver_double_in_chunking_and_empty_name_fallback():
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT)")
    conn.executemany(
        "INSERT INTO item VALUES (?, ?, ?)",
        [(i, f"物品{i}", f"Item{i}") for i in range(1, 601)] + [(9999, "", "")],
    )

    found = name_resolver.search_item_type_ids_batch(conn, [f"物品{i}" for i in range(1, 601)])
    assert len(found) == 600
    assert found["物品550"] == 550

    resolved = name_resolver.resolve_item_names_batch(conn, [1, 9999, 88888])
    assert resolved == {1: "物品1", 9999: "9999", 88888: "88888"}
    conn.close()


def test_contract_analysis_missing_price_and_unpriced_bpc():
    out = ca.auction_metrics({"price": 100.0, "buyout": 0.0}, [{"type_id": 34, "quantity": 1}], {})
    assert out["status"] == ca.STATUS_NO_PRICE
    assert out["price_diff"] is None
    assert out["diff_pct"] is None

    recipe = {"product_type_id": 2000, "output_qty": 1, "materials": [(34, 100)]}
    bp_out = ca.blueprint_exchange_metrics(
        {"price": 500.0},
        [{"type_id": 1000, "quantity": 1, "is_blueprint_copy": True, "runs": 2, "material_efficiency": 0}],
        {2000: 1000.0, 34: 1.0},  # 蓝图 1000 本身无市价，产物与材料有价
        {1000: recipe},
        {1000},
    )
    assert bp_out["manufacturing_profit"] == 1800.0
    assert bp_out["price_diff"] is None


def test_count_tab_handles_missing_contract_issuers(tmp_path, monkeypatch):
    mkt_path = tmp_path / "mkt.db"
    conn = sqlite3.connect(mkt_path)
    conn.execute(
        "CREATE TABLE public_contracts ("
        "contract_id INTEGER PRIMARY KEY, region_id INTEGER, type TEXT, price REAL, "
        "buyout REAL, volume REAL, issuer_id INTEGER, date_expired TEXT)"
    )
    conn.commit()
    conn.close()

    class _Container:
        db = _SqliteDb({"mkt": mkt_path})

    monkeypatch.setattr(contract_service, "get_container", lambda: _Container())
    assert contract_service.count_tab(10000002, "auction", {"issuer": "张三"}) == 0


def test_asset_snapshot_sell_prices_respects_reliability(tmp_path, monkeypatch):
    mkt_path = tmp_path / "mkt.db"
    conn = sqlite3.connect(mkt_path)
    conn.execute(
        "CREATE TABLE market_prices ("
        "type_id INTEGER, region_id INTEGER, buy_price REAL, sell_price REAL, "
        "buy_volume INTEGER, sell_volume INTEGER)"
    )
    conn.executemany(
        "INSERT INTO market_prices VALUES (?, 10000002, ?, ?, ?, ?)",
        [
            (1001, 4.0, 5.0, 1000, 1000),  # 可信
            (1002, 0.0, 99999.0, 0, 1),  # 无买单 -> 不可信
        ],
    )
    conn.commit()
    conn.close()

    monkeypatch.setattr(asset_snapshot_service, "_default_db", lambda: _SqliteDb({"mkt": mkt_path}))
    assert asset_snapshot_service._sell_prices({1001, 1002}) == {1001: 5.0}


def test_market_movers_long_window_uses_actual_window_days(temp_db):
    today = date.today()
    with temp_db.connect("mkt") as conn:
        conn.execute(PRICE_HISTORY_DDL)
        for offset in range(40):
            day = (today - timedelta(days=offset)).isoformat()
            avg = 12.0 if offset < 20 else 10.0
            conn.execute(
                "INSERT INTO price_history (type_id, region_id, date, average, highest, lowest, "
                "volume, order_count, fetched_at) VALUES (2001, 10000002, ?, ?, ?, ?, 100, 1, '2026-01-01')",
                (day, avg, avg, avg),
            )
    movers = get_movers(days=20, limit=10, _db=temp_db)
    row = next(r for r in movers if r["typeId"] == 2001)
    assert row["volume"] == pytest.approx(100.0)
    assert row["volume_ratio"] == pytest.approx(1.0)


def test_scoring_guards_zero_prod_qty_and_nonfinite():
    recipe_zero = scoring.BlueprintRecipe(1, 2, prod_qty=0, base_time=100, materials=())
    res_zero = scoring.calc_manufacturing_score(
        recipe=recipe_zero,
        prod_price=100.0,
        prices=_StubPrices(),
        research_cost=0.0,
        char_config=None,
        mat_source_hub="Jita",
        sell_hub="Jita",
        price_type_mat="sell",
        bp_me=10,
        bp_te=20,
        system_id=None,
        structure_bonus=0.0,
        structure_time_mod=1.0,
        structure_mat_saving=1.0,
        facility_tax_pct=0.0,
        is_alpha=False,
    )
    assert res_zero["cost_per_unit"] == 0.0
    assert math.isfinite(res_zero["score"])

    recipe_ok = scoring.BlueprintRecipe(1, 2, prod_qty=1, base_time=100, materials=())
    res_nan = scoring.calc_manufacturing_score(
        recipe=recipe_ok,
        prod_price=float("nan"),
        prices=_StubPrices(),
        research_cost=0.0,
        char_config=None,
        mat_source_hub="Jita",
        sell_hub="Jita",
        price_type_mat="sell",
        bp_me=10,
        bp_te=20,
        system_id=None,
        structure_bonus=0.0,
        structure_time_mod=1.0,
        structure_mat_saving=1.0,
        facility_tax_pct=0.0,
        is_alpha=False,
    )
    assert res_nan["score"] == 0.0
    assert math.isfinite(res_nan["profit_per_run"])
