"""阶段 A–D 回归测试：合同防倒挂/拍卖 BPC 状态、军团资产树展开、同源绑定拦截、v28 迁移与产线融合聚合。"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from domain.contract_arbitrage import evaluate_contract_arbitrage
from services.esi import asset_tree_resolver
from services.industry import esi_job_sync_service
from services.infra import schema_migrations
from services.storage import hangar_service


def test_contract_arbitrage_clamps_inverted_buy_and_returns_status() -> None:
    """买单倒挂（buy > sell）必须钳制为 sell 并标记 buy_inverted，且纯 BPC 拍卖返回 status='ok'。"""
    contract = {"contract_id": 239138979, "type": "auction", "price": 510_000_000.0, "buyout": 0.0}
    items = [
        {
            "type_id": 529070,
            "quantity": 1,
            "is_included": True,
            "is_blueprint_copy": True,
            "runs": 1,
            "material_efficiency": 0,
        }
    ]
    recipes = {
        529070: {
            "product_type_id": 52907,
            "output_qty": 1,
            "materials": [(34, 1_000_000)],
        }
    }
    buy_map = {52907: 5_637_000_000.0, 34: 3_930.0}
    sell_map = {52907: 4_538_000_000.0, 34: 3_930.0}

    res = evaluate_contract_arbitrage(
        contract,
        items,
        buy_map,
        sell_map,
        recipes=recipes,
        blueprint_type_ids=frozenset({529070}),
        sales_tax_rate=0.03375,
        broker_fee_rate=0.015,
    )
    assert res["status"] == "ok"
    assert res["buy_inverted"] is True
    assert "buy_inverted" in res["risk_flags"]
    assert res["sell_tax_fee"] > 0
    assert res["bpc_instant_mfg_value"] <= res["bpc_mfg_value"] + res["sell_tax_fee"]
    assert res["mfg_profit_excl_bp"] is not None
    assert res["mfg_profit"] == pytest.approx(res["mfg_profit_excl_bp"] - 510_000_000.0)


def test_contract_arbitrage_bpo_does_not_conflate_single_run_ref() -> None:
    """纯 BPO 合同的 mfg_profit 为 None，单轮制造参考写入 bpo_single_run_ref。"""
    contract = {"contract_id": 1, "type": "item_exchange", "price": 100_000_000.0, "buyout": 0.0}
    items = [{"type_id": 588, "quantity": 1, "is_included": True, "is_blueprint_copy": False}]
    recipes = {588: {"product_type_id": 587, "output_qty": 1, "materials": [(34, 100)]}}
    res = evaluate_contract_arbitrage(
        contract,
        items,
        {588: 80_000_000.0, 587: 500_000.0, 34: 10.0},
        {588: 90_000_000.0, 587: 600_000.0, 34: 10.0},
        recipes=recipes,
        blueprint_type_ids=frozenset({588}),
    )
    assert res["mfg_profit"] is None
    assert res["bpo_single_run_ref"] is not None
    assert res["bpo_single_run_ref"] > 0


def test_asset_tree_resolver_unfolds_office_and_containers() -> None:
    """军团资产与蓝图必须沿 Office 和集装箱向上解析到真实空间站与 CorpSAG 分部，并过滤装配槽位。"""
    station_id = 60003760
    office_id = 1_000_000_000_111
    box_id = 1_000_000_000_222
    ship_id = 1_000_000_000_333
    raw_assets = [
        {
            "item_id": office_id,
            "type_id": 27,
            "location_id": station_id,
            "location_flag": "OfficeFolder",
            "quantity": 1,
        },
        {"item_id": box_id, "type_id": 17366, "location_id": office_id, "location_flag": "CorpSAG2", "quantity": 1},
        {"item_id": 9001, "type_id": 34, "location_id": box_id, "location_flag": "Unlocked", "quantity": 50000},
        {"item_id": 9002, "type_id": 35, "location_id": ship_id, "location_flag": "HiSlot0", "quantity": 1},
    ]
    norm_assets, parent_map, skipped = asset_tree_resolver.normalize_assets_with_tree(raw_assets, is_corp=True)
    assert skipped >= 2
    trit = next(a for a in norm_assets if a["item_id"] == 9001)
    assert trit["location_id"] == station_id
    assert trit["location_flag"] == "CorpSAG2"
    assert all(a["item_id"] != 9002 for a in norm_assets)

    norm_bps, _ = asset_tree_resolver.normalize_blueprints_with_tree(
        [
            {
                "item_id": 9999,
                "type_id": 588,
                "location_id": box_id,
                "location_flag": "Unlocked",
                "quantity": -1,
                "runs": -1,
            }
        ],
        parent_map,
        is_corp=True,
    )
    assert norm_bps[0]["location_id"] == station_id
    assert norm_bps[0]["location_flag"] == "CorpSAG2"


def test_hangar_esi_binding_rejects_duplicate_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """同一军团分部禁止被两个机库重复绑定，防止总净资产双计。"""
    cfg_path = tmp_path / "hangar_config.json"
    monkeypatch.setattr(hangar_service, "_hangar_config_path", lambda: str(cfg_path))
    binding = {
        "mode": "corp",
        "corporation_id": 98000001,
        "char_id": 1001,
        "location_id": 60003760,
        "location_flag": "CorpSAG1",
    }
    hangar_service.save_hangar_esi_binding(1, binding)
    with pytest.raises(ValueError, match="已被机库 #1 绑定"):
        hangar_service.save_hangar_esi_binding(2, binding)
    # 同一机库重复保存自身绑定允许通过
    saved = hangar_service.save_hangar_esi_binding(1, binding)
    assert saved["location_flag"] == "CorpSAG1"


def test_reconcile_includes_in_progress_and_unified_groups_merge() -> None:
    """对账必须包含 in_progress 本地计划，且同类 ESI 作业折叠合并为单个聚合组。"""
    local_plans = [
        {
            "id": 10,
            "product_type_id": 587,
            "product_name": "裂谷级",
            "runs": 5,
            "parallels": 2,
            "char_name": "PilotA",
            "status": "in_progress",
            "activity": "manufacturing",
        }
    ]
    jobs = [
        {
            "job_id": 1,
            "source": "corp",
            "source_label": "军团",
            "installer_name": "PilotA",
            "product_type_id": 587,
            "product_name": "裂谷级",
            "activity_id": 1,
            "runs": 5,
            "status": "active",
            "progress_pct": 40.0,
            "remaining_seconds": 3600,
            "remaining_text": "1h",
        },
        {
            "job_id": 2,
            "source": "corp",
            "source_label": "军团",
            "installer_name": "PilotB",
            "product_type_id": 587,
            "product_name": "裂谷级",
            "activity_id": 1,
            "runs": 5,
            "status": "ready",
            "progress_pct": 100.0,
            "remaining_seconds": 0,
            "remaining_text": "即将完成",
        },
    ]
    bindings = {1: {"plan_id": 10, "bind_mode": "auto"}, 2: {"plan_id": 10, "bind_mode": "auto"}}
    diffs = esi_job_sync_service.reconcile_with_local(jobs, local_plans, bindings)
    assert all(d["kind"] != "esi_only" for d in diffs)
    assert any(d["kind"] == "ready_mismatch" for d in diffs)

    groups = esi_job_sync_service.build_unified_groups(jobs, local_plans, bindings)
    assert len(groups) == 1
    assert groups[0]["line_count"] == 2
    assert groups[0]["total_runs"] == 10
    assert groups[0]["ready_count"] == 1
    assert groups[0]["binding_status"] == "bound"
    assert groups[0]["action_needed"] == "confirm_complete"


def test_user_db_v27_to_v28_migration(tmp_path: Path) -> None:
    """v27→v28 迁移应为 user_blueprints 补列并新建 esi_industry_jobs / plan_esi_job_bindings。"""
    db_file = tmp_path / "user.db"
    with sqlite3.connect(str(db_file)) as conn:
        conn.execute(
            "CREATE TABLE user_blueprints (id INTEGER PRIMARY KEY, hangar_id INTEGER, blueprint_type_id INTEGER)"
        )
        conn.commit()
    schema_migrations._migrate_user_v27_to_v28(str(db_file))
    with sqlite3.connect(str(db_file)) as conn:
        bp_cols = {r[1] for r in conn.execute("PRAGMA table_info(user_blueprints)").fetchall()}
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    assert {"esi_item_id", "esi_source"}.issubset(bp_cols)
    assert {"esi_industry_jobs", "plan_esi_job_bindings"}.issubset(tables)
