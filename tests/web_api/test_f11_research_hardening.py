"""F11 回归：反应作业费、科研机库配置解析、blueprint_activities 缺列兼容与 TE 百分比折算。"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

pytestmark = pytest.mark.web_api


def _insert_hangar(db: Any, *, facility_type: str, facility_tax: float | None, rigs: str = "[]") -> int:
    with db.write_transaction("user") as conn:
        cur = conn.execute(
            "INSERT INTO hangars (name, solar_system_id, facility_type, facility_tax, rigs) VALUES (?, ?, ?, ?, ?)",
            ("F11 科研站", 30000142, facility_type, facility_tax, rigs),
        )
        return int(cur.lastrowid)


def _drop_max_production_limit_column(db: Any) -> None:
    with db.write_transaction("bp") as conn:
        conn.execute(
            "CREATE TABLE blueprint_activities_no_limit (blueprint_type_id INTEGER, activity TEXT, time INTEGER)"
        )
        conn.execute(
            "INSERT INTO blueprint_activities_no_limit (blueprint_type_id, activity, time) "
            "SELECT blueprint_type_id, activity, time FROM blueprint_activities"
        )
        conn.execute("DROP TABLE blueprint_activities")
        conn.execute("ALTER TABLE blueprint_activities_no_limit RENAME TO blueprint_activities")


def test_reaction_cost_breakdown_reads_reaction_install_fee(monkeypatch: pytest.MonkeyPatch) -> None:
    """反应计划 breakdown 只有 reaction_install_fee 时 job_cost 不再恒为 0，且 installation_fee 仍优先。"""
    from api.routes.industry import bom as bom_route

    plan = {
        "id": 7,
        "activity": "reaction",
        "product_type_id": 0,
        "product_name": "反应产物",
        "me_level": 0,
        "te_level": 0,
        "mat_hub": "Jita",
    }
    bd: dict[str, float] = {
        "reaction_install_fee": 50.0,
        "broker_init": 0.0,
        "broker_relist": 0.0,
        "sales_tax": 0.0,
        "revenue": 500.0,
    }
    dto = {
        "total_mult": 2,
        "material_cost": 100.0,
        "metrics": {"revenue": 1000.0, "total_cost": 1100.0, "breakdown": bd},
    }
    monkeypatch.setattr(bom_route, "_load_plan_or_404", lambda plan_id: plan)
    monkeypatch.setattr(bom_route.user_settings, "get_price_settings", lambda: {})
    monkeypatch.setattr(bom_route.item_valuation_service, "evaluate_plan_cost_breakdown", lambda *a, **k: dto)
    monkeypatch.setattr(bom_route, "get_container", lambda: SimpleNamespace())

    result = bom_route.get_plan_cost_breakdown(
        7, price_type_mat=None, price_type_prod=None, mat_mult=None, prod_mult=None
    )
    assert result["job_cost"] == 100.0
    assert result["total_cost"] == 200.0

    bd["installation_fee"] = 30.0
    result = bom_route.get_plan_cost_breakdown(
        7, price_type_mat=None, price_type_prod=None, mat_mult=None, prod_mult=None
    )
    assert result["job_cost"] == 60.0


def test_research_preview_uses_hangar_industry_config_service(
    isolated_web_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """科研预览从 hangars 表解析设施税/时间/成本倍率，不再查询不存在的 hangar_industry_config 表。"""
    from services.industry import research_scoring

    client = isolated_web_env["client"]
    hid = _insert_hangar(isolated_web_env["db"], facility_type="raitaru", facility_tax=2.0)
    captured: dict[str, Any] = {}

    def _fake_metrics(*args: Any, **kwargs: Any) -> dict[str, Any]:
        captured.update(kwargs)
        return {"breakdown": {}}

    monkeypatch.setattr(research_scoring, "calculate_research_metrics", _fake_metrics)
    resp = client.get(
        f"/api/industry/research/preview?type_id=787&activity=copying&mat_hangar_id={hid}&runs=1&parallels=1"
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["facility_name"] == "F11 科研站"
    assert body["structure_time_mod"] == pytest.approx(0.85)
    assert body["structure_cost_mult"] == pytest.approx(0.97)
    assert captured["fac_tax"] == pytest.approx(2.0)
    assert captured["structure_time_mod"] == pytest.approx(0.85)
    assert captured["structure_cost_mult"] == pytest.approx(0.97)


def test_blueprint_activities_without_max_production_limit_column(
    isolated_web_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """缺 max_production_limit 列的旧蓝图缓存库：科研预览、研究成本、蓝图加入规划均不 500。"""
    from api.routes.inventory import blueprints as inv_blueprints_route
    from services.esi import char_config_resolver
    from services.industry import plan_execution, plan_service

    client = isolated_web_env["client"]
    db = isolated_web_env["db"]
    hid = _insert_hangar(db, facility_type="npc", facility_tax=None)
    _drop_max_production_limit_column(db)

    monkeypatch.setattr(char_config_resolver, "get_character_list", lambda: ["F11 Pilot"])
    monkeypatch.setattr(plan_service, "calculate_plan_metrics", lambda *a, **k: {})
    monkeypatch.setattr(plan_service, "insert_plans_batch", lambda rows, auto_bind=False: [4242])
    monkeypatch.setattr(plan_execution, "bind_blueprints_many", lambda bindings: None)
    monkeypatch.setattr(
        inv_blueprints_route.inventory_manager, "get_default_mat_hangar_and_system", lambda: (None, 30000142)
    )
    monkeypatch.setattr(inv_blueprints_route.inventory_manager, "get_hangar_name", lambda hangar_id: "F11")

    preview = client.get("/api/industry/research/preview?type_id=787&activity=copying&runs=1&parallels=1")
    assert preview.status_code == 200, preview.text
    assert preview.json()["max_production_limit"] == 0

    cost = client.get("/api/industry/blueprints/787/research-cost?solar_system_id=30000142")
    assert cost.status_code == 200, cost.text
    assert cost.json()["kind"] == "copying"
    activities = cost.json()["activities"]
    assert {"copying", "research_material", "research_time"} <= set(activities)
    assert all(item["max_production_limit"] == 0 for item in activities.values())

    missing = client.get("/api/industry/blueprints/999999999/research-cost?solar_system_id=30000142")
    assert missing.status_code != 500, missing.text
    assert missing.status_code == 404
    assert "detail" in missing.json()

    created = client.post(
        "/api/inventory/blueprints",
        json={"hangar_id": hid, "blueprint_type_id": 787, "is_bpo": True},
    )
    assert created.status_code == 200, created.text
    added = client.post("/api/inventory/blueprints/add-to-plan", json={"blueprint_ids": [created.json()["id"]]})
    assert added.status_code == 200, added.text
    assert added.json()["skipped"] == 0
    assert added.json()["groups"] == 1


def test_research_te_percent_converted_to_level_with_science_job_time(
    isolated_web_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """TE 目标 8% → 研究 4 级，并叠加高级工业理论 5 级与 TE 研究概论 5 级时长减免。"""
    from api.routes.industry import research as research_route
    from services.esi import char_config_resolver
    from services.industry import research_plans

    client = isolated_web_env["client"]
    monkeypatch.setattr(research_plans, "research_cost_per_run", lambda *a, **k: None)
    monkeypatch.setattr(
        char_config_resolver,
        "resolve_char_config",
        lambda char_name: {"skills": {"高级工业理论": 5, "研究概论": 5}},
    )
    monkeypatch.setattr(research_route.user_settings, "load_settings", lambda: {})

    resp = client.get(
        "/api/industry/blueprints/787/research-cost"
        "?solar_system_id=30000142&char_name=F11%20Pilot&current_level=0&target_level=8"
    )
    assert resp.status_code == 200, resp.text
    te = resp.json()["activities"]["research_time"]
    assert te["from_level"] == 0
    assert te["to_level"] == 4
    assert te["estimated_time_sec"] == pytest.approx(20604.0, abs=0.1)
