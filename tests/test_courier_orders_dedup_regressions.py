"""模块 1/2/3 回归测试：跑快递派单约束、商业机库挂单守恒、本地与军团 ESI 产线去重。"""

from __future__ import annotations

import sqlite3
from typing import Any, Literal

import pytest

from core.container import get_container
from services.industry import esi_job_dedup, esi_job_sync_service
from services.infra import schema_migrations
from services.infra.schema_migrations_user_late import _migrate_user_v28_to_v29
from services.market import logistics_chains
from services.storage import asset_snapshot_service, hangar_service, order_inventory_bridge


def test_courier_recommend_chains_empty_candidates_returns_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    """显式传入空 candidates 时，recommend-chains 必须直接返回空结果而不绕过筛选。"""
    from api.routes.contract_trade import courier as courier_route

    res = courier_route.api_recommend_courier_chains({"start_system_id": 30000142, "candidates": []})
    assert res["chains"] == []
    assert res["elapsed_ms"] >= 0


def test_courier_recommend_chains_filters_private_403_and_respects_detour(monkeypatch: pytest.MonkeyPatch) -> None:
    """structure_private_403 合同应被过滤，且推荐链应返回 elapsed_ms（不依赖本地参考库）。"""
    from services.market import logistics_routing as logistics

    monkeypatch.setattr(logistics, "get_system_name", lambda sid: str(sid))
    candidates = [
        {
            "contract_id": 101,
            "start_system_id": 30000142,
            "end_system_id": 30000144,
            "start_system_name": "Jita",
            "end_system_name": "Perimeter",
            "reward": 10_000_000,
            "collateral": 50_000_000,
            "volume": 1000,
            "jumps": 2,
            "approach_jumps": 0,
            "risk_flags": ["structure_private_403"],
        }
    ]
    res = logistics_chains.recommend_courier_chains(
        start_system_id=30000142,
        candidates=candidates,
        ship_capacity_m3=60000,
        max_collateral_isk=1_000_000_000,
    )
    assert res["chains"] == []
    assert "elapsed_ms" in res


def test_user_db_v28_to_v29_migration_idempotent(tmp_path) -> None:
    """user.db v28→v29 迁移应幂等新增 open_orders 与 order_events 扩展列。"""
    db_file = str(tmp_path / "user.db")
    conn = sqlite3.connect(db_file)
    try:
        conn.execute(
            "CREATE TABLE open_orders (order_id INTEGER PRIMARY KEY, is_buy INTEGER, price REAL, volume_remain INTEGER)"
        )
        conn.execute(
            "CREATE TABLE order_events (order_id INTEGER, applied_at TEXT, outcome TEXT, is_buy INTEGER, price REAL, volume INTEGER, delta REAL)"
        )
        conn.commit()
    finally:
        conn.close()

    _migrate_user_v28_to_v29(db_file)
    _migrate_user_v28_to_v29(db_file)

    assert schema_migrations.DB_SCHEMA_VERSIONS["user"] >= 29
    conn = sqlite3.connect(db_file)
    try:
        order_cols = {r[1] for r in conn.execute("PRAGMA table_info(open_orders)").fetchall()}
        event_cols = {r[1] for r in conn.execute("PRAGMA table_info(order_events)").fetchall()}
    finally:
        conn.close()

    assert {"unit_cost", "escrow"}.issubset(order_cols)
    assert {"type_id", "char_id", "unit_cost", "source", "realized_profit"}.issubset(event_cols)


def test_get_default_finished_hangar_id_prefers_trade_then_deposit(monkeypatch: pytest.MonkeyPatch) -> None:
    """成品入库默认优先 default_trade_hangar_id，未配置时回退 default_deposit_hangar_id。"""
    from services.infra import user_settings

    monkeypatch.setattr(
        user_settings,
        "get_default_hangar_id",
        lambda key: 7 if key == "default_trade_hangar_id" else 3,
    )
    assert hangar_service.get_default_finished_hangar_id() == 7

    monkeypatch.setattr(
        user_settings,
        "get_default_hangar_id",
        lambda key: None if key == "default_trade_hangar_id" else 3,
    )
    assert hangar_service.get_default_finished_hangar_id() == 3


def test_order_bridge_manual_hangar_deduct_and_profit(monkeypatch: pytest.MonkeyPatch) -> None:
    """纯手工商业机库：新挂卖单扣库存并快照成本，成交写出带利润事件且不双扣；ESI 机库不重复扣减。"""
    deducts: list[tuple[int, int, int]] = []
    adds: list[tuple[int, int, int, float]] = []

    monkeypatch.setattr(hangar_service, "get_default_finished_hangar_id", lambda: 9)
    monkeypatch.setattr(hangar_service, "get_all_hangar_esi_bindings", lambda: {"9": {"mode": "manual"}})
    monkeypatch.setattr(
        order_inventory_bridge.inventory_manager,
        "get_inventory_rows",
        lambda hid: [{"type_id": 34, "cost_price": 4.0}],
    )
    monkeypatch.setattr(
        order_inventory_bridge.inventory_manager,
        "deduct_item",
        lambda hid, tid, qty: deducts.append((hid, tid, qty)),
    )
    monkeypatch.setattr(
        order_inventory_bridge.inventory_manager,
        "add_item",
        lambda hid, tid, qty, cost_price=0.0: adds.append((hid, tid, qty, cost_price)),
    )

    new_sell = [{"order_id": 1, "is_buy": 0, "type_id": 34, "volume_remain": 100, "price": 6.0, "char_id": 10}]
    res1 = order_inventory_bridge.reconcile_orders_with_trade_hangar([], new_sell, char_ids={10})
    assert new_sell[0]["unit_cost"] == 4.0
    assert deducts == [(9, 34, 100)]
    assert res1["need_sync_trade_hangar"] is False

    res2 = order_inventory_bridge.reconcile_orders_with_trade_hangar(new_sell, [], char_ids={10})
    assert len(res2["events"]) == 1
    ev = res2["events"][0]
    assert ev["outcome"] == "filled"
    assert ev["realized_profit"] == 200.0
    assert ev["delta"] == 600.0

    # 撤单回库
    assert order_inventory_bridge.apply_manual_hangar_settlement(
        is_buy=False, outcome="cancelled", type_id=34, volume=50, price=6.0, unit_cost=4.0
    )
    assert adds == [(9, 34, 50, 4.0)]

    # ESI 绑定机库绝不重复扣减手工库存
    deducts.clear()
    monkeypatch.setattr(hangar_service, "get_all_hangar_esi_bindings", lambda: {"9": {"mode": "corp"}})
    new_sell2 = [{"order_id": 2, "is_buy": 0, "type_id": 34, "volume_remain": 100, "price": 6.0, "char_id": 10}]
    res3 = order_inventory_bridge.reconcile_orders_with_trade_hangar(new_sell2, [], char_ids={10})
    assert deducts == []
    assert res3["need_sync_trade_hangar"] is True


def test_marketlog_buy_filled_does_not_double_deduct_wallet() -> None:
    """买单挂单已冻结 Escrow，Marketlogs `filled` 不应再次产生负向钱包 delta。"""
    from api.routes.query._orders_helpers import _make_change_row

    row = _make_change_row(
        99,
        {"type_id": 34, "type_name": "三钛合金"},
        "gone",
        100,
        5.0,
        True,
        None,
    )
    assert row["delta"] == 0.0


def test_ownership_self_only_vs_solo_corp_and_installer_binding() -> None:
    """军团产线归属：self_only 过滤他团员，solo_corp 全团计入，installer_bindings 优先级最高。"""
    other_job = {
        "source": "corp",
        "installer_id": 99999,
        "installer_name": "Other Guy",
    }
    is_mine, _ = esi_job_dedup.resolve_job_ownership(
        other_job, {"mychar"}, {1001}, {"mode": "self_only", "installer_bindings": {}}
    )
    assert is_mine is False

    is_mine_solo, _ = esi_job_dedup.resolve_job_ownership(
        other_job, {"mychar"}, {1001}, {"mode": "solo_corp", "installer_bindings": {}}
    )
    assert is_mine_solo is True

    is_mine_bind, matched = esi_job_dedup.resolve_job_ownership(
        other_job,
        {"mychar"},
        {1001},
        {"mode": "self_only", "installer_bindings": {"99999": "AltOne"}},
    )
    assert is_mine_bind is True
    assert matched == "AltOne"


def test_auto_bind_respects_parallels_quota_and_me_te_activity(monkeypatch: pytest.MonkeyPatch) -> None:
    """auto_bind_matching_jobs 应按 parallels 配额分配且识别 researching_material_efficiency。"""
    assert esi_job_sync_service._plan_activity_id({"activity": "researching_material_efficiency"}) == 4
    assert esi_job_sync_service._plan_activity_id({"activity": "researching_time_efficiency"}) == 3

    local_plans = [
        {
            "id": 1,
            "product_type_id": 500,
            "activity": "manufacturing",
            "status": "in_progress",
            "parallels": 1,
            "char_name": "A",
        },
        {
            "id": 2,
            "product_type_id": 500,
            "activity": "manufacturing",
            "status": "in_progress",
            "parallels": 1,
            "char_name": "B",
        },
    ]
    jobs = [
        {"job_id": 10, "product_type_id": 500, "activity_id": 1, "is_mine": True, "matched_local_char": "B"},
        {"job_id": 11, "product_type_id": 500, "activity_id": 1, "is_mine": True, "matched_local_char": "A"},
        {"job_id": 12, "product_type_id": 500, "activity_id": 1, "is_mine": True, "matched_local_char": "C"},
    ]
    monkeypatch.setattr(esi_job_sync_service, "load_bindings_map", lambda active_only=True: {})
    inserted: list[tuple[int, int]] = []

    class _FakeConn:
        def __enter__(self) -> _FakeConn:
            return self

        def __exit__(self, *args: Any) -> Literal[False]:
            return False

        def execute(self, *args: Any, **kwargs: Any) -> None:
            return None

        def executemany(self, _sql: str, rows: list[tuple[int, int, str]]) -> None:
            inserted.extend((r[0], r[1]) for r in rows)

        def commit(self) -> None:
            return None

    class _FakeDB:
        def connect(self, _alias: str) -> _FakeConn:
            return _FakeConn()

    monkeypatch.setattr(esi_job_sync_service, "get_container", lambda: type("C", (), {"db": _FakeDB()})())
    binds = esi_job_sync_service.auto_bind_matching_jobs(jobs, local_plans)
    assert binds[10]["plan_id"] == 2
    assert binds[11]["plan_id"] == 1
    assert 12 not in binds
    assert len(inserted) == 2


def test_build_unified_groups_pending_not_bound_and_other_member_isolated() -> None:
    """pending 计划不得伪造 bound；非本人军团作业应标记 is_other_member 且不计入本人 line_count。"""
    local_plans = [
        {
            "id": 1,
            "product_type_id": 600,
            "product_name": "Ship",
            "activity": "manufacturing",
            "status": "pending",
            "parallels": 2,
            "runs": 1,
            "char_name": "Me",
        }
    ]
    jobs = [
        {
            "job_id": 20,
            "product_type_id": 600,
            "product_name": "Ship",
            "activity_id": 1,
            "runs": 1,
            "status": "active",
            "source": "corp",
            "is_mine": True,
            "installer_name": "Me",
        },
        {
            "job_id": 21,
            "product_type_id": 700,
            "product_name": "OtherShip",
            "activity_id": 1,
            "runs": 1,
            "status": "active",
            "source": "corp",
            "is_mine": False,
            "installer_name": "Stranger",
        },
    ]
    groups = esi_job_sync_service.build_unified_groups(jobs, local_plans, {})
    by_tid = {g["product_type_id"]: g for g in groups}
    assert by_tid[600]["binding_status"] == "esi_only"
    assert by_tid[700]["is_other_member"] is True
    assert by_tid[700]["line_count"] == 0
    assert by_tid[700]["other_member_count"] == 1


def test_line_value_proportional_dedup(monkeypatch: pytest.MonkeyPatch) -> None:
    """已绑定计划交付 1 条应按比例退 1 条成本；未绑定同品 ESI 不应叠加双计。"""
    monkeypatch.setattr(
        asset_snapshot_service,
        "_load_esi_job_state",
        lambda include_corp: (
            {1: ["active", "delivered"]},
            [
                {
                    "job_id": 99,
                    "blueprint_type_id": 800,
                    "product_type_id": 800,
                    "activity_id": 1,
                    "runs": 1,
                    "source": "personal",
                }
            ],
        ),
    )
    monkeypatch.setattr(
        "services.industry.plan_service.load_plans_for_wizard",
        lambda: [
            {"id": 1, "category": "manufacturing", "status": "in_progress", "parallels": 2, "product_type_id": 500},
            {"id": 2, "category": "manufacturing", "status": "in_progress", "parallels": 1, "product_type_id": 800},
        ],
    )
    monkeypatch.setattr(
        "services.industry.plan_execution.material_requirements",
        lambda plan: [{"type_id": 34, "need": 100.0 if plan["id"] == 1 else 20.0}],
    )
    monkeypatch.setattr(asset_snapshot_service, "_sell_prices", lambda tids: {34: 10.0})
    # plan 1 按 1/2 折算 -> 50 * 10 = 500; plan 2 -> 20 * 10 = 200; 未绑定 job 99 同品扣减不叠加
    val = asset_snapshot_service._line_value(include_corp=True)
    assert val == 700.0
    # 顺带确认 get_container 在当前环境可调用
    assert get_container() is not None


def test_plan_multi_route_reports_collateral_bottleneck(monkeypatch: pytest.MonkeyPatch) -> None:
    """货舱未满但抵押接近上限时，plan_multi_courier_route 应报告 collateral_bottleneck=True。"""
    from services.market import logistics_multi_route
    from services.market import logistics_routing as logistics

    monkeypatch.setattr(logistics, "_load_gate_graph", lambda: ({1: {2}, 2: {1}}, {1: 0.9, 2: 0.9}))
    monkeypatch.setattr(logistics, "_GATE_NAMES", {1: "Jita", 2: "Perimeter"})
    res = logistics_multi_route.plan_multi_courier_route(
        start_system_id=1,
        contracts=[
            {
                "contract_id": 5001,
                "start_system_id": 1,
                "end_system_id": 2,
                "reward": 10_000_000,
                "collateral": 1_400_000_000,
                "volume": 50_000,
            }
        ],
        ship_capacity_m3=350_000,
        max_collateral_isk=1_500_000_000,
    )
    assert res["unfeasible"] is False
    assert res["volume_utilization"] < 0.6
    assert res["collateral_utilization"] >= 0.85
    assert res["collateral_bottleneck"] is True


def test_recommend_chains_large_freighter_aggregates_same_route_and_exceeds_10(monkeypatch: pytest.MonkeyPatch) -> None:
    """大货仓在存在 >40 笔高单价分散单时，仍能通过同路线聚合打包突破前 40 截断并拼出 >10 单。"""
    from services.market import logistics_routing as logistics

    monkeypatch.setattr(logistics, "_load_gate_graph", lambda: ({1: {2, 3}, 2: {1}, 3: {1}}, {1: 0.9, 2: 0.9, 3: 0.9}))
    monkeypatch.setattr(logistics, "_GATE_NAMES", {1: "Jita", 2: "Perimeter", 3: "Amarr"})
    monkeypatch.setattr(
        logistics, "get_system_name", lambda sid: {1: "Jita", 2: "Perimeter", 3: "Amarr"}.get(int(sid), str(sid))
    )
    monkeypatch.setattr(
        logistics,
        "compute_safe_route",
        lambda a, b, **kw: {
            "jumps": 0 if a == b else 1,
            "path": [a] if a == b else [a, b],
            "high_risk_systems": [],
            "lowsec_systems": [],
            "route_mode": "highsec",
        },
    )

    candidates: list[dict[str, Any]] = []
    # 45 笔单笔高价但不可并行满载的大件单，占满传统前 40 截断位置
    for i in range(45):
        candidates.append(
            {
                "contract_id": 1000 + i,
                "start_system_id": 1,
                "end_system_id": 3,
                "start_system_name": "Jita",
                "end_system_name": "Amarr",
                "reward": 12_000_000,
                "collateral": 2_000_000_000,
                "volume": 300_000,
                "jumps": 1,
                "approach_jumps": 0,
                "isk_per_jump": 12_000_000,
                "total_isk_per_jump": 12_000_000,
            }
        )
    # 12 笔同路线 1 -> 2 的低单价中小单，单笔排在 40 之外，但同船打包总收益远超单笔
    for i in range(12):
        candidates.append(
            {
                "contract_id": 2000 + i,
                "start_system_id": 1,
                "end_system_id": 2,
                "start_system_name": "Jita",
                "end_system_name": "Perimeter",
                "reward": 3_000_000,
                "collateral": 100_000_000,
                "volume": 20_000,
                "jumps": 1,
                "approach_jumps": 0,
                "isk_per_jump": 3_000_000,
                "total_isk_per_jump": 3_000_000,
            }
        )

    res = logistics_chains.recommend_courier_chains(
        start_system_id=1,
        candidates=candidates,
        ship_capacity_m3=350_000,
        max_collateral_isk=2_500_000_000,
        max_contracts_per_chain=15,
    )
    assert res["chains"]
    best = res["chains"][0]
    assert len(best["contract_ids"]) == 12
    assert best["route_label"] == "Jita → Perimeter"
    assert best["volume_utilization"] > 0.6


def test_recommend_chains_roundtrip_respects_first_pickup_approach_without_dropping_return_legs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """return_to_start=True 且 max_approach_jumps=0 时，首单必须从起点出发，同时能吸收回程单形成真闭环。"""
    from services.market import logistics_routing as logistics

    monkeypatch.setattr(logistics, "_load_gate_graph", lambda: ({1: {2}, 2: {1}}, {1: 0.9, 2: 0.9}))
    monkeypatch.setattr(logistics, "_GATE_NAMES", {1: "Jita", 2: "Amarr"})
    monkeypatch.setattr(logistics, "get_system_name", lambda sid: {1: "Jita", 2: "Amarr"}.get(int(sid), str(sid)))
    monkeypatch.setattr(
        logistics,
        "compute_safe_route",
        lambda a, b, **kw: {
            "jumps": 0 if a == b else 5,
            "path": [a] if a == b else [a, b],
            "high_risk_systems": [],
            "lowsec_systems": [],
            "route_mode": "highsec",
        },
    )

    candidates = [
        {
            "contract_id": 3001,
            "start_system_id": 1,
            "end_system_id": 2,
            "start_system_name": "Jita",
            "end_system_name": "Amarr",
            "reward": 10_000_000,
            "collateral": 200_000_000,
            "volume": 50_000,
            "jumps": 5,
            "approach_jumps": 0,
            "isk_per_jump": 2_000_000,
            "total_isk_per_jump": 2_000_000,
        },
        {
            "contract_id": 3002,
            "start_system_id": 2,
            "end_system_id": 1,
            "start_system_name": "Amarr",
            "end_system_name": "Jita",
            "reward": 25_000_000,
            "collateral": 200_000_000,
            "volume": 50_000,
            "jumps": 5,
            "approach_jumps": 5,
            "isk_per_jump": 5_000_000,
            "total_isk_per_jump": 2_500_000,
        },
    ]

    res = logistics_chains.recommend_courier_chains(
        start_system_id=1,
        candidates=candidates,
        ship_capacity_m3=350_000,
        max_collateral_isk=2_500_000_000,
        max_approach_jumps=0,
        return_to_start=True,
    )
    assert res["chains"]
    best = res["chains"][0]
    assert best["chain_type"] == "roundtrip"
    assert set(best["contract_ids"]) == {3001, 3002}
    assert best["steps"][0]["action"] == "pickup"
    assert best["steps"][0]["system_id"] == 1


def test_scan_courier_direction_filter(monkeypatch: pytest.MonkeyPatch) -> None:
    """scan_courier_contracts 应支持 direction=outbound / inbound 过滤。"""
    from services.market import courier_scanner_service

    monkeypatch.setattr(courier_scanner_service, "_ensure_tables", lambda: None)
    monkeypatch.setattr(courier_scanner_service, "get_system_kill_map", lambda: {})
    monkeypatch.setattr(
        courier_scanner_service,
        "_load_station_meta",
        lambda ids: {
            60003760: ("Jita 4-4", 1, "Jita", 0.9),
            60008494: ("Amarr VIII", 2, "Amarr", 1.0),
        },
    )

    class _FakeDB:
        def query_all(self, _alias: str, _sql: str, _params: tuple[Any, ...]) -> list[dict[str, Any]]:
            return [
                {
                    "contract_id": 1,
                    "region_id": 10000002,
                    "title": "out",
                    "reward": 10_000_000,
                    "collateral": 100_000_000,
                    "volume": 10_000,
                    "days_to_complete": 3,
                    "date_issued": "",
                    "date_expired": "",
                    "start_location_id": 60003760,
                    "end_location_id": 60008494,
                    "issuer_id": 1,
                    "fetch_time": "",
                },
                {
                    "contract_id": 2,
                    "region_id": 10000002,
                    "title": "in",
                    "reward": 12_000_000,
                    "collateral": 100_000_000,
                    "volume": 10_000,
                    "days_to_complete": 3,
                    "date_issued": "",
                    "date_expired": "",
                    "start_location_id": 60008494,
                    "end_location_id": 60003760,
                    "issuer_id": 1,
                    "fetch_time": "",
                },
            ]

    monkeypatch.setattr(courier_scanner_service, "get_db", lambda: _FakeDB())
    from services.market import logistics, logistics_routing

    for mod in (logistics_routing, logistics):
        monkeypatch.setattr(
            mod,
            "compute_safe_routes_batch",
            lambda pairs, **kw: {
                p: {"jumps": 1, "path": list(p), "high_risk_systems": [], "lowsec_systems": []} for p in pairs
            },
        )
        monkeypatch.setattr(
            mod,
            "compute_safe_route",
            lambda a, b, **kw: {
                "jumps": 0 if a == b else 1,
                "path": [a, b],
                "high_risk_systems": [],
                "lowsec_systems": [],
            },
        )

    out_res = courier_scanner_service.scan_courier_contracts(start_system_id=1, direction="outbound", npc_only=True)
    assert [x["contract_id"] for x in out_res["items"]] == [1]

    in_res = courier_scanner_service.scan_courier_contracts(start_system_id=1, direction="inbound", npc_only=True)
    assert [x["contract_id"] for x in in_res["items"]] == [2]


def test_esi_corrected_char_usage_splits_lines_and_assigns_real_esi_chars(monkeypatch: pytest.MonkeyPatch) -> None:
    """ESI 实盘应按 esi_character_id/installer_bindings 落到真实角色 1/2/3，并返回分拆 by_line。"""
    from services.esi import char_config_resolver

    fake_cfg = {
        "characters": {
            "1": {"esi_character_id": 1001, "skills": {"高级量产技术": 5, "批量生产学": 5}},
            "2": {"esi_character_id": 1002, "skills": {"高级量产技术": 4, "批量生产学": 5}},
            "3": {"esi_character_id": 1003, "skills": {"高级量产技术": 5, "批量生产学": 5}},
        }
    }
    monkeypatch.setattr(char_config_resolver, "load_all_data", lambda: fake_cfg)
    monkeypatch.setattr(char_config_resolver, "get_character_list", lambda: ["1", "2", "3"])
    monkeypatch.setattr(esi_job_dedup, "load_local_char_names_and_ids", lambda: (set(), {1001, 1002, 1003}))

    cached_jobs = [
        {"job_id": 1, "source": "corp", "installer_id": 1001, "activity_id": 1, "status": "active"},
        {"job_id": 2, "source": "corp", "installer_id": 1002, "activity_id": 1, "status": "active"},
        {"job_id": 3, "source": "corp", "installer_id": 1003, "activity_id": 1, "status": "ready"},
    ]
    plans = [
        {"id": 10, "char_name": "1", "category": "manufacturing", "status": "in_progress", "parallels": 3},
    ]
    bindings = {1: {"plan_id": 10}, 2: {"plan_id": 10}, 3: {"plan_id": 10}}

    snap = esi_job_dedup.compute_esi_corrected_char_line_usage(
        plans,
        include_pending=False,
        cached_jobs=cached_jobs,
        bindings=bindings,
        ownership_config={"mode": "self_only", "installer_bindings": {}},
    )
    assert snap["esi_corrected"] is True
    by_char = dict(snap["per_char"])
    assert by_char["1"]["manufacturing"][0] == 1
    assert by_char["2"]["manufacturing"][0] == 1
    assert by_char["3"]["manufacturing"][0] == 1
    assert snap["by_line"]["manufacturing"]["active"] == 3
    assert snap["by_line"]["manufacturing"]["max"] == 32
    assert snap["by_line"]["manufacturing"]["ready"] == 1


def test_build_unified_groups_deduplicates_unbound_local_vs_esi() -> None:
    """同产品 6 条本人 ESI 与 6 条未绑定本地运行计划不应翻倍成 12 线，应标 duplicate_local_count=6。"""
    jobs = [
        {
            "job_id": 500 + i,
            "product_type_id": 999,
            "product_name": "Laser II",
            "activity_id": 1,
            "runs": 19,
            "status": "active",
            "source": "corp",
            "is_mine": True,
            "installer_name": "Me",
        }
        for i in range(6)
    ]
    local_plans = [
        {
            "id": 900,
            "product_type_id": 999,
            "product_name": "Laser II",
            "activity": "manufacturing",
            "status": "in_progress",
            "parallels": 6,
            "runs": 19,
            "char_name": "1",
        }
    ]
    groups = esi_job_sync_service.build_unified_groups(jobs, local_plans, {})
    assert len(groups) == 1
    g = groups[0]
    assert g["line_count"] == 6
    assert g["duplicate_local_count"] == 6
    assert g["total_runs"] == 114


def test_pick_least_loaded_character_balances_new_plans(monkeypatch: pytest.MonkeyPatch) -> None:
    """新建计划未指定角色时，pick_least_loaded_character 应优先分配空闲槽位最多的角色。"""
    from services.esi import char_config_resolver

    monkeypatch.setattr(char_config_resolver, "get_character_list", lambda: ["1", "2", "3"])
    monkeypatch.setattr(
        esi_job_dedup,
        "compute_esi_corrected_char_line_usage",
        lambda plans, include_pending=True: {
            "per_char": [
                ("1", {"manufacturing": (11, 11)}),
                ("2", {"manufacturing": (2, 10)}),
                ("3", {"manufacturing": (5, 11)}),
            ]
        },
    )
    assert esi_job_dedup.pick_least_loaded_character([], "manufacturing") == "2"


def test_reconcile_dedup_and_sync_char_assignments(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """一键去重对齐应绑定/清理重复占位计划并按 ESI 修正角色；sync_char_assignments 应均衡超员 pending。"""
    from services.esi import char_config_resolver

    db_file = str(tmp_path / "user.db")
    conn = sqlite3.connect(db_file)
    try:
        conn.execute(
            "CREATE TABLE production_plans (id INTEGER PRIMARY KEY, product_type_id INTEGER, activity TEXT, category TEXT, status TEXT, parallels INTEGER, char_name TEXT)"
        )
        conn.execute(
            "CREATE TABLE plan_esi_job_bindings (job_id INTEGER PRIMARY KEY, plan_id INTEGER, bind_mode TEXT, created_at TEXT)"
        )
        conn.execute(
            "CREATE TABLE esi_industry_jobs (job_id INTEGER PRIMARY KEY, source TEXT, character_id INTEGER, installer_id INTEGER, installer_name TEXT, corporation_id INTEGER, activity_id INTEGER, blueprint_id INTEGER, blueprint_type_id INTEGER, product_type_id INTEGER, runs INTEGER, status TEXT, start_date TEXT, end_date TEXT, facility_id INTEGER, cost REAL, synced_at TEXT)"
        )
        conn.execute(
            "INSERT INTO production_plans VALUES (1, 500, 'manufacturing', 'manufacturing', 'in_progress', 1, '1')"
        )
        conn.execute(
            "INSERT INTO production_plans VALUES (2, 500, 'manufacturing', 'manufacturing', 'in_progress', 1, '1')"
        )
        conn.execute(
            "INSERT INTO production_plans VALUES (3, 600, 'manufacturing', 'manufacturing', 'pending', 1, '1')"
        )
        conn.execute(
            "INSERT INTO esi_industry_jobs VALUES (77, 'corp', 1002, 1002, 'AltTwo', 1, 1, 1, 500, 500, 10, 'active', '', '', 1, 0, '')"
        )
        conn.commit()
    finally:
        conn.close()

    class _LocalDB:
        def connect(self, _alias: str):
            return sqlite3.connect(db_file)

        def query_all(self, _alias: str, sql: str, params: tuple[Any, ...] = ()):
            c = sqlite3.connect(db_file)
            c.row_factory = sqlite3.Row
            try:
                return c.execute(sql, params).fetchall()
            finally:
                c.close()

    from services.industry import esi_job_queries

    monkeypatch.setattr(esi_job_dedup, "get_container", lambda: type("C", (), {"db": _LocalDB()})())
    monkeypatch.setattr(esi_job_sync_service, "get_container", lambda: type("C", (), {"db": _LocalDB()})())
    monkeypatch.setattr(esi_job_queries, "get_container", lambda: type("C", (), {"db": _LocalDB()})())
    monkeypatch.setattr(esi_job_dedup, "load_local_char_names_and_ids", lambda: (set(), {1001, 1002}))
    monkeypatch.setattr(
        esi_job_dedup,
        "get_ownership_config",
        lambda: {"mode": "self_only", "installer_bindings": {}},
    )
    monkeypatch.setattr(
        char_config_resolver,
        "load_all_data",
        lambda: {
            "characters": {
                "1": {"esi_character_id": 1001, "skills": {}},
                "2": {"esi_character_id": 1002, "skills": {"高级量产技术": 5}},
            }
        },
    )
    monkeypatch.setattr(char_config_resolver, "get_character_list", lambda: ["1", "2"])
    from services.industry import esi_job_queries

    monkeypatch.setattr(
        esi_job_queries,
        "load_local_plans_for_reconcile",
        lambda include_pending=True: [
            dict(r) for r in _LocalDB().query_all("user", "SELECT * FROM production_plans WHERE status != 'completed'")
        ],
    )

    res = esi_job_dedup.reconcile_dedup_plans()
    assert res["bound_count"] == 1
    assert res["deduped_plans"] == 1
    assert res["reassigned_chars"] == 1

    c = sqlite3.connect(db_file)
    try:
        rows = {r[0]: (r[1], r[2]) for r in c.execute("SELECT id, status, char_name FROM production_plans").fetchall()}
    finally:
        c.close()
    assert rows[1] == ("in_progress", "2")
    assert rows[2][0] == "completed"

    # 再把 plan 3 改为 pending 并在 '1' 超员场景下验证均衡到 '2'
    c = sqlite3.connect(db_file)
    try:
        c.execute("INSERT INTO production_plans VALUES (4, 700, 'manufacturing', 'manufacturing', 'pending', 1, '1')")
        c.commit()
    finally:
        c.close()
    sync_res = esi_job_dedup.sync_char_assignments_from_esi()
    assert sync_res["rebalanced_pending"] >= 1
    c = sqlite3.connect(db_file)
    try:
        pending_chars = {
            r[0]: r[1] for r in c.execute("SELECT id, char_name FROM production_plans WHERE id IN (3, 4)").fetchall()
        }
    finally:
        c.close()
    assert pending_chars[3] == "2"
    assert pending_chars[4] == "1"


def test_esi_jobs_routes_kv_updated_at_and_no_import_error(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    """带 updated_at NOT NULL 的 kv_settings 应能正常保存归属配置，且两个新路由不报 ModuleNotFoundError。"""
    from api.routes.industry import esi_jobs

    db_file = str(tmp_path / "user.db")
    conn = sqlite3.connect(db_file)
    try:
        conn.execute("CREATE TABLE kv_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL)")
        conn.commit()
    finally:
        conn.close()

    class _LocalDB:
        def connect(self, _alias: str):
            return sqlite3.connect(db_file)

    monkeypatch.setattr(esi_job_dedup, "get_container", lambda: type("C", (), {"db": _LocalDB()})())
    monkeypatch.setattr(
        esi_job_dedup,
        "reconcile_dedup_plans",
        lambda: {"ok": True, "bound_count": 0, "deduped_plans": 0, "reassigned_chars": 0},
    )
    monkeypatch.setattr(
        esi_job_dedup,
        "sync_char_assignments_from_esi",
        lambda: {"ok": True, "updated_running": 0, "rebalanced_pending": 0},
    )
    monkeypatch.setattr("services.storage.asset_snapshot_service.record_snapshot", lambda: None)

    saved = esi_jobs.patch_esi_job_ownership_config({"mode": "self_only", "installer_bindings": {"2115252966": "1"}})
    assert saved["installer_bindings"] == {"2115252966": "1"}
    assert esi_job_dedup.get_ownership_config()["installer_bindings"] == {"2115252966": "1"}

    assert esi_jobs.reconcile_esi_dedup()["ok"] is True
    assert esi_jobs.sync_esi_char_assignments()["ok"] is True
