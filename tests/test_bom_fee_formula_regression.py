"""F10 回归：BOM 成本引擎与自制/采购决策的加法作业费、4% SCC、0 税率与 ME0 EIV。"""

import pytest

from domain.formulas import FACILITY_TAX_NPC
from services.industry import bom_cost_engine, bom_decision_service


def _raw_decision_node(monkeypatch, *, base_qty: int = 10, me: int = 10) -> dict:
    def fake_find(conn, tid, activity):
        if int(tid) == 2001 and activity == "manufacturing":
            return (3001, 1)
        return None

    def fake_materials(conn, bp_id, activity):
        return [(1001, base_qty)]

    monkeypatch.setattr(bom_decision_service, "_find_blueprint_for_product", fake_find)
    monkeypatch.setattr(bom_decision_service, "_get_materials", fake_materials)
    monkeypatch.setattr(
        bom_decision_service,
        "best_inventory_blueprint",
        lambda conn, bp_id: {"me": me, "te": 0, "is_bpo": False, "runs": 1},
    )
    return bom_decision_service._build_raw_tree(
        object(),
        object(),
        2001,
        1,
        depth=0,
        me_override=None,
        visited=frozenset(),
        bp_cache={},
        recipe_cache={},
        collected_ids=set(),
    )


class _StubPricing:
    def __init__(self, *, sci: float, adjusted: dict[int, float]):
        self._sci = sci
        self._adjusted = adjusted

    def get_adjusted_price(self, type_id: int) -> float:
        return self._adjusted.get(int(type_id), 0.0)

    def get_system_cost_index(self, system_id, activity, hub) -> float:
        return self._sci


def test_bom_cost_engine_additive_job_fee_with_scc(temp_db):
    item = bom_cost_engine.batch_compute_bom_costs(
        [2001],
        region_id=bom_cost_engine.JITA_RID,
        me=10,
        system_cost_index=0.05,
        facility_tax=0.01,
        _db=temp_db,
    )[2001]
    assert item["material_cost_unit"] == pytest.approx(8550.0)
    assert item["install_fee_unit"] == pytest.approx(9500.0 * (0.05 + 0.01 + 0.04))
    assert item["total_unit_cost"] == pytest.approx(8550.0 + 950.0)


def test_bom_cost_engine_zero_sci_keeps_scc_and_applies_structure_mult(temp_db):
    zero_sci = bom_cost_engine.batch_compute_bom_costs(
        [2001],
        region_id=bom_cost_engine.JITA_RID,
        me=10,
        system_cost_index=0.0,
        facility_tax=0.0,
        structure_cost_mult=0.95,
        _db=temp_db,
    )[2001]
    assert zero_sci["install_fee_unit"] == pytest.approx(9500.0 * 0.04)

    with_sci = bom_cost_engine.batch_compute_bom_costs(
        [2001],
        region_id=bom_cost_engine.JITA_RID,
        me=10,
        system_cost_index=0.05,
        facility_tax=0.0,
        structure_cost_mult=0.95,
        _db=temp_db,
    )[2001]
    assert with_sci["install_fee_unit"] == pytest.approx(9500.0 * (0.05 * 0.95 + 0.04))


def test_get_item_bom_cost_passes_structure_multiplier(temp_db):
    item = bom_cost_engine.get_item_bom_cost(
        2001,
        region_id=bom_cost_engine.JITA_RID,
        me=10,
        system_cost_index=0.05,
        facility_tax=0.01,
        structure_cost_mult=0.9,
        _db=temp_db,
    )
    assert item is not None
    assert item["install_fee_unit"] == pytest.approx(9500.0 * (0.05 * 0.9 + 0.01 + 0.04))


def test_bom_cost_engine_eiv_prefers_adjusted_price(temp_db):
    with temp_db.connect("mkt") as conn:
        conn.execute("UPDATE market_prices SET adjusted_price = 7.0 WHERE type_id = 1001")
        conn.execute("UPDATE market_prices SET adjusted_price = 11.0 WHERE type_id = 1002")
    item = bom_cost_engine.batch_compute_bom_costs(
        [2001],
        region_id=bom_cost_engine.JITA_RID,
        me=10,
        system_cost_index=0.05,
        facility_tax=0.01,
        _db=temp_db,
    )[2001]
    assert item["material_cost_unit"] == pytest.approx(8550.0)
    assert item["install_fee_unit"] == pytest.approx((1000 * 7.0 + 500 * 11.0) * (0.05 + 0.01 + 0.04))
    assert item["total_unit_cost"] == pytest.approx(8550.0 + 1250.0)


def test_decision_tree_child_keeps_me0_base_qty(monkeypatch):
    node = _raw_decision_node(monkeypatch, base_qty=10, me=10)
    child = node["children"][0]
    assert child["qty"] == pytest.approx(9.0)
    assert child["eiv_qty"] == pytest.approx(10.0)


def test_decision_job_fee_zero_tax_uses_scc_and_me0_eiv(monkeypatch):
    node = _raw_decision_node(monkeypatch, base_qty=10, me=10)
    pricing = _StubPricing(sci=0.05, adjusted={1001: 100.0})
    fee = bom_decision_service._estimate_node_job_fee(
        pricing,
        node,
        system_id=None,
        hub="Jita",
        facility_tax_pct=0.0,
        adj_cache={},
    )
    assert fee == pytest.approx(1000.0 * (0.05 + 0.04))


@pytest.mark.parametrize(
    ("tax_pct", "expected_rate"),
    [(1.0, 0.01), (None, FACILITY_TAX_NPC)],
)
def test_decision_job_fee_tax_rate_and_none_default(monkeypatch, tax_pct, expected_rate):
    node = _raw_decision_node(monkeypatch, base_qty=10, me=10)
    pricing = _StubPricing(sci=0.05, adjusted={1001: 100.0})
    fee = bom_decision_service._estimate_node_job_fee(
        pricing,
        node,
        system_id=None,
        hub="Jita",
        facility_tax_pct=tax_pct,
        adj_cache={},
    )
    assert fee == pytest.approx(1000.0 * (0.05 + expected_rate + 0.04))
