"""F12 回归：排产评分 system_id/阶梯定价/科研费、拆解 save_amount 与 BOM 环路终止。"""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from api.routes.industry import parallel
from core.cache import TtlLRUCache
from services.industry.plan_rebuild import compute_child_forest
from services.industry.plan_scoring import manufacturing_unit_costs
from services.market.scoring_service import ScoringService
from services.storage import inventory_manager

_DEFAULT_CFG = {
    "structure_mat_saving": 1.0,
    "structure_time_mod": 1.0,
    "structure_cost_mult": 1.0,
    "facility_tax": None,
}


def _container(svc):
    return SimpleNamespace(
        db=MagicMock(),
        scoring_service=lambda: svc,
        pricing_service=MagicMock(),
    )


class _FakeScoring:
    """只实现 calculate_plan_metrics 用到的制造评分入口。"""

    _db = None

    def __init__(self, result: dict):
        self.result = result
        self.calls: list[dict] = []

    def calc_manufacturing_score(self, *args, **kwargs):
        self.calls.append(kwargs)
        return dict(self.result)


class _UnitCostScoring:
    """只实现 manufacturing_unit_costs 用到的蓝图/评分入口。"""

    _db = None

    def __init__(self, reaction_ids: set[int] | None = None):
        self.reaction_ids = set(reaction_ids or ())
        self.reaction_calls: list[dict] = []

    def _best_blueprint_levels(self, ids):
        return {}

    def _reaction_product_ids(self, ids):
        return set(self.reaction_ids)

    def calc_manufacturing_score(self, *args, **kwargs):
        return {
            "status": "",
            "output_qty": 2,
            "make_cost_per_unit": 999.0,
            "materials": [{"type_id": 1001, "base_qty": 1000, "qty": 900, "unit_price": 5.0}],
            "breakdown": {"installation_fee": 250.0, "research_cost": 50.0, "material_cost": 4500.0},
        }

    def calc_reaction_score(self, type_id, char_config, **kwargs):
        self.reaction_calls.append(kwargs)
        return {
            "status": "",
            "output_qty": 5,
            "make_cost_per_unit": 999.0,
            "materials": [{"type_id": 1002, "base_qty": 20, "qty": 10, "unit_price": 5.0}],
            "breakdown": {"reaction_install_fee": 100.0},
        }


def test_plan_metrics_passes_effective_system_id_to_hangar_config(temp_db, monkeypatch):
    """resolve_hangar_industry_config 必须收到计划星系，低安/零安改件倍率才生效。"""
    seen: dict = {}

    def fake_cfg(hangar_id, **kwargs):
        seen["hangar_id"] = hangar_id
        seen.update(kwargs)
        return dict(_DEFAULT_CFG)

    monkeypatch.setattr("services.industry.hangar_industry_config.resolve_hangar_industry_config", fake_cfg)
    svc = ScoringService(temp_db, TtlLRUCache(max_size=10))
    plan = {
        "product_type_id": 2001,
        "me_level": 0,
        "te_level": 0,
        "runs": 1,
        "parallels": 1,
        "mat_hangar_id": 1,
        "solar_system_id": 30000150,
        "facility_tax": 0.0,
    }
    with patch("core.container.get_container", return_value=_container(svc)):
        metrics = ScoringService.calculate_plan_metrics(plan, {}, mat_hub="Jita", sell_hub="Jita")

    assert seen["hangar_id"] == 1
    assert seen["system_id"] == 30000150
    assert seen["activity"] == "manufacturing"
    assert seen["product_type_id"] == 2001
    assert metrics["solar_system_id"] == 30000150


def test_plan_metrics_reaction_branch_computes_with_real_scoring_service(temp_db, monkeypatch):
    """真实反应评分须接收结构材料/时间修正，而不是被签名过滤后静默忽略。"""
    monkeypatch.setattr(
        "services.industry.hangar_industry_config.resolve_hangar_industry_config",
        lambda *a, **k: {
            "structure_mat_saving": 0.5,
            "structure_time_mod": 0.5,
            "structure_cost_mult": 1.0,
            "facility_tax": None,
        },
    )
    with temp_db.connect("ref") as conn:
        conn.execute(
            "INSERT OR REPLACE INTO item (type_id, zh_name, en_name, volume) VALUES (5001, '反应产物', 'R', 1.0)"
        )
        conn.execute(
            "INSERT OR REPLACE INTO item (type_id, zh_name, en_name, volume) VALUES (5002, '反应原料', 'M', 0.5)"
        )
    with temp_db.connect("bp") as conn:
        conn.execute("INSERT INTO blueprint_activities VALUES (5501, 'reaction', 3600)")
        conn.execute("INSERT INTO blueprint_products VALUES (5501, 'reaction', 5001, 5)")
        conn.execute("INSERT INTO blueprint_materials VALUES (5501, 'reaction', 5002, 10, 0)")
    with temp_db.connect("mkt") as conn:
        conn.execute("DELETE FROM market_prices WHERE type_id IN (5001, 5002)")
        conn.execute(
            "INSERT INTO market_prices (type_id, region_id, buy_price, sell_price, adjusted_price, "
            "buy_volume, sell_volume, fetch_time) VALUES (5002, 10000002, 8.0, 10.0, 10.0, 1000, 1000, '2026-01-01')"
        )
        conn.execute(
            "INSERT INTO market_prices (type_id, region_id, buy_price, sell_price, adjusted_price, "
            "buy_volume, sell_volume, fetch_time) VALUES (5001, 10000002, 900.0, 1000.0, 1000.0, 1000, 1000, '2026-01-01')"
        )

    svc = ScoringService(temp_db, TtlLRUCache(max_size=10))
    plan = {
        "product_type_id": 5001,
        "activity": "reaction",
        "me_level": 0,
        "te_level": 0,
        "runs": 1,
        "parallels": 1,
        "solar_system_id": 30000142,
        "facility_tax": 0.0,
    }
    with patch("core.container.get_container", return_value=_container(svc)):
        metrics = ScoringService.calculate_plan_metrics(plan, {}, mat_hub="Jita", sell_hub="Jita")

    assert metrics["status"] == ""
    assert metrics["material_cost"] == pytest.approx(50.0)
    assert metrics["profit"] > 0
    assert metrics["calculated_time"] == pytest.approx(1800.0)
    assert metrics["breakdown"]["structure_mat_saving"] == pytest.approx(0.5)
    assert metrics["breakdown"]["structure_time_mod"] == pytest.approx(0.5)


def test_line_levels_branch_passes_sell_price_type_for_tiered(temp_db, monkeypatch):
    """逐线分支在 tiered 口径下必须把 "sell" 传给评分服务，不能传不存在的 "tiered" 价型。"""
    monkeypatch.setattr(
        "services.industry.hangar_industry_config.resolve_hangar_industry_config", lambda *a, **k: dict(_DEFAULT_CFG)
    )
    monkeypatch.setattr("services.infra.user_settings.get_material_price_overrides", lambda: {})
    monkeypatch.setattr("services.market.tiered_pricing.get_tiered_prices", lambda *a, **k: {})

    svc = ScoringService(temp_db, TtlLRUCache(max_size=10))
    original = svc.calc_manufacturing_score
    seen: list[str | None] = []

    def spy(*args, **kwargs):
        seen.append(kwargs.get("price_type_mat"))
        return original(*args, **kwargs)

    svc.calc_manufacturing_score = spy
    plan = {
        "product_type_id": 2001,
        "me_level": 0,
        "te_level": 0,
        "runs": 1,
        "parallels": 2,
        "line_levels": [(0, 0), (5, 0)],
        "solar_system_id": 30000142,
        "facility_tax": 0.0,
    }
    with patch("core.container.get_container", return_value=_container(svc)):
        ScoringService.calculate_plan_metrics(plan, {}, mat_hub="Jita", sell_hub="Jita", price_type_mat="tiered")

    assert len(seen) == 2
    assert seen == ["sell", "sell"]


def test_tiered_recompute_deducts_research_cost(monkeypatch):
    """阶梯重算利润时必须扣除 BPC 研究成本，不能只减材料费与费用。"""
    fake = _FakeScoring(
        {
            "status": "",
            "score": 0.0,
            "profit_per_run": 470.0,
            "revenue_per_run": 1000.0,
            "fees_per_run": 100.0,
            "hours_per_run": 1.0,
            "breakdown": {
                "material_cost": 400.0,
                "bp_me": 0,
                "structure_mat_saving": 1.0,
                "research_cost": 30.0,
                "installation_fee": 50.0,
            },
            "materials": [{"type_id": 1001, "base_qty": 10, "qty": 10, "unit_price": 40.0}],
        }
    )
    monkeypatch.setattr(
        "services.industry.hangar_industry_config.resolve_hangar_industry_config", lambda *a, **k: dict(_DEFAULT_CFG)
    )
    monkeypatch.setattr("services.infra.user_settings.get_material_price_overrides", lambda: {})
    monkeypatch.setattr(
        "services.market.tiered_pricing.get_tiered_prices",
        lambda *a, **k: {1001: {"unit_price": 50.0, "order_type": "buy"}},
    )
    plan = {
        "product_type_id": 2001,
        "me_level": 0,
        "te_level": 0,
        "runs": 1,
        "parallels": 1,
        "solar_system_id": 30000142,
        "facility_tax": 0.0,
    }
    with patch("core.container.get_container", return_value=_container(fake)):
        metrics = ScoringService.calculate_plan_metrics(
            plan, {}, mat_hub="Jita", sell_hub="Jita", price_type_mat="tiered"
        )

    assert metrics["material_cost"] == pytest.approx(500.0)
    assert metrics["profit"] == pytest.approx(1000.0 - 500.0 - 100.0 - 30.0)
    assert metrics["margin"] == pytest.approx(370.0 / 630.0 * 100.0, abs=0.01)


def test_manufacturing_unit_costs_tiered_uses_me_qty_job_fee_and_updates_unit_cost(monkeypatch):
    """阶梯定价重算必须读 ME 折减后的 qty 与 installation_fee，并回写 make_cost_per_unit。"""
    monkeypatch.setattr("services.infra.user_settings.get_material_price_overrides", lambda: {})
    monkeypatch.setattr(
        "services.market.tiered_pricing.get_tiered_prices",
        lambda *a, **k: {1001: {"unit_price": 10.0, "order_type": "buy"}},
    )
    svc = _UnitCostScoring()
    with patch("core.container.get_container", return_value=_container(svc)):
        costs = manufacturing_unit_costs(svc, [2001], mat_hub="Jita", price_type_mat="tiered")

    # (900×10 + 250 作业费 + 50 研究费) ÷ 2 产出
    assert costs[2001] == pytest.approx((900 * 10.0 + 250.0 + 50.0) / 2)


def test_manufacturing_unit_costs_tiered_reaction_uses_reaction_install_fee(monkeypatch):
    """反应分支阶梯重算读 reaction_install_fee，并把结构材料/时间参数交给支持的反应评分实现。"""
    monkeypatch.setattr("services.infra.user_settings.get_material_price_overrides", lambda: {})
    monkeypatch.setattr(
        "services.market.tiered_pricing.get_tiered_prices",
        lambda *a, **k: {1002: {"unit_price": 8.0, "order_type": "buy"}},
    )
    svc = _UnitCostScoring(reaction_ids={5001})
    with patch("core.container.get_container", return_value=_container(svc)):
        costs = manufacturing_unit_costs(svc, [5001], mat_hub="Jita", price_type_mat="tiered")

    assert costs[5001] == pytest.approx((10 * 8.0 + 100.0) / 5)
    call = svc.reaction_calls[0]
    assert call["structure_mat_saving"] == 1.0
    assert call["structure_time_mod"] == 1.0


def test_manufacturing_unit_costs_resolves_reaction_config_with_activity_and_system(monkeypatch):
    """机库配置解析需带 system_id；反应产物再按 activity=reaction/product_type_id 解析。"""
    calls: list[tuple[tuple, dict]] = []

    def fake_cfg(*args, **kwargs):
        calls.append((args, kwargs))
        return dict(_DEFAULT_CFG)

    monkeypatch.setattr("services.industry.hangar_industry_config.resolve_hangar_industry_config", fake_cfg)
    svc = _UnitCostScoring(reaction_ids={5001})
    costs = manufacturing_unit_costs(
        svc, [5001], mat_hub="Jita", price_type_mat="sell", hangar_id=1, system_id=30000150
    )

    assert 5001 in costs
    assert calls[0][1]["system_id"] == 30000150
    assert any(
        kw.get("activity") == "reaction" and kw.get("product_type_id") == 5001 and kw.get("system_id") == 30000150
        for _args, kw in calls
    )


def _seed_bp_cycle(temp_db):
    with temp_db.connect("bp") as conn:
        conn.execute("DELETE FROM blueprint_activities WHERE blueprint_type_id IN (3101, 3102, 3103)")
        conn.execute("DELETE FROM blueprint_products WHERE blueprint_type_id IN (3101, 3102, 3103)")
        conn.execute("DELETE FROM blueprint_materials WHERE blueprint_type_id IN (3101, 3102, 3103)")
        conn.execute("INSERT INTO blueprint_activities VALUES (3101, 'manufacturing', 600)")
        conn.execute("INSERT INTO blueprint_activities VALUES (3102, 'manufacturing', 600)")
        conn.execute("INSERT INTO blueprint_activities VALUES (3103, 'manufacturing', 600)")
        conn.execute("INSERT INTO blueprint_products VALUES (3101, 'manufacturing', 2003, 1)")
        conn.execute("INSERT INTO blueprint_products VALUES (3102, 'manufacturing', 2004, 1)")
        conn.execute("INSERT INTO blueprint_products VALUES (3103, 'manufacturing', 2005, 1)")
        conn.execute("INSERT INTO blueprint_materials VALUES (3101, 'manufacturing', 2004, 2, 10)")
        conn.execute("INSERT INTO blueprint_materials VALUES (3102, 'manufacturing', 2003, 3, 10)")
        conn.execute("INSERT INTO blueprint_materials VALUES (3103, 'manufacturing', 2005, 1, 10)")
        conn.execute("INSERT INTO blueprint_materials VALUES (3001, 'manufacturing', 2003, 1, 10)")


def _cycle_mother(product_type_id: int) -> dict:
    return {
        "id": 1,
        "product_type_id": product_type_id,
        "runs": 1,
        "parallels": 1,
        "me_level": 0,
        "structure_mat_saving": 1.0,
        "status": "pending",
        "group_number": 1,
        "sub_level": 0,
    }


def test_compute_child_forest_cycle_bom_terminates_as_leaf(temp_db, monkeypatch):
    """循环 BOM（2003 ↔ 2004）必须安全终止为叶节点，需求不得逐轮放大。"""
    _seed_bp_cycle(temp_db)
    monkeypatch.setattr(inventory_manager, "_default_db", lambda: temp_db)
    inventory_manager.init_db()

    with temp_db.connect("ref", "user", "bp") as conn:
        nodes = compute_child_forest(conn, [_cycle_mother(2001)], stocks={}, existing_parallels={})

    assert set(nodes) == {2003, 2004}
    assert nodes[2003]["demand"] == 1
    assert nodes[2003]["runs"] == 1
    assert nodes[2004]["demand"] == 2
    assert nodes[2004]["runs"] == 2


def test_compute_child_forest_self_cycle_mother_has_no_children(temp_db, monkeypatch):
    """母项蓝图直接以自身产物为材料时，视为叶节点，不产生子项节点。"""
    _seed_bp_cycle(temp_db)
    monkeypatch.setattr(inventory_manager, "_default_db", lambda: temp_db)
    inventory_manager.init_db()

    with temp_db.connect("ref", "user", "bp") as conn:
        nodes = compute_child_forest(conn, [_cycle_mother(2005)], stocks={}, existing_parallels={})

    assert nodes == {}


def test_decompose_preview_save_amount_prefers_demand(monkeypatch):
    """拆解预览的 save_amount 必须优先使用 line["demand"]，与批量预览口径一致。"""
    stub = SimpleNamespace(manufacturing_unit_costs=lambda *a, **k: {2001: 60.0})
    container = SimpleNamespace(db=MagicMock(), scoring_service=lambda: stub, pricing_service=MagicMock())
    monkeypatch.setattr(parallel, "get_container", lambda: container)
    monkeypatch.setattr(parallel, "_load_plan_or_404", lambda pid: {"id": pid, "sub_level": 0, "group_number": 1})
    monkeypatch.setattr(
        parallel.plan_decompose,
        "decompose_plan",
        lambda plan, **kw: [
            {
                "product_type_id": 2001,
                "demand": 10,
                "net_qty": 999,
                "quantity": 999,
                "required_qty": 999,
                "runs": 2,
                "parallels": 3,
            }
        ],
    )
    monkeypatch.setattr(parallel.industry_dialog_queries, "get_max_group_number", lambda db: 0)
    monkeypatch.setattr(
        parallel.user_settings,
        "get_price_settings",
        lambda: {"mat_hub": "Jita", "mat_price_type": "tiered", "mat_mult": 1.0},
    )
    monkeypatch.setattr(parallel.user_settings, "get_material_price_overrides", lambda: {})
    monkeypatch.setattr(parallel, "_estimate_decompose_line_summary", lambda plan, line, ps: (0.0, 0.0))
    monkeypatch.setattr(parallel, "_item_display_name", lambda tid: "X")
    monkeypatch.setattr(
        "services.market.tiered_pricing.get_tiered_prices",
        lambda *a, **k: {2001: {"unit_price": 100.0, "order_type": "buy"}},
    )

    result = parallel.preview_decompose_plan(1, None)

    assert result["items"][0]["save_amount"] == pytest.approx((100.0 - 60.0) * 10)
