"""159fee0a 精准业务 Bug 回归测试（8 项后端核心业务缺陷）。"""

from __future__ import annotations

import json
import sqlite3
import threading
from types import SimpleNamespace

import pytest

from api.routes.contract_trade import hauling
from services.industry import bom_decision_service, bp_flow_planner, plan_rebuild, research_scoring
from services.industry.plan_execution import cancel as cancel_mod
from services.industry.plan_execution import research_output


def test_bom_decision_reads_me_te_and_bpo_runs_from_inventory(monkeypatch) -> None:
    """Bug 1: _build_raw_tree 必须兼容 best_inventory_blueprint 的 me_level/te_level 并查询 is_bpo/runs。"""
    conn = sqlite3.connect(":memory:")
    conn.execute("ATTACH DATABASE ':memory:' AS user")
    conn.execute(
        "CREATE TABLE user.user_blueprints ("
        "id INTEGER PRIMARY KEY, blueprint_type_id INTEGER, is_bpo INTEGER, "
        "me_level INTEGER, te_level INTEGER, runs INTEGER, quantity INTEGER)"
    )
    conn.execute(
        "INSERT INTO user.user_blueprints (blueprint_type_id, is_bpo, me_level, te_level, runs, quantity) "
        "VALUES (3001, 1, 10, 20, -1, 1), (3002, 0, 8, 12, 5, 2)"
    )

    def fake_find(_conn, tid, activity):
        if activity == "manufacturing" and int(tid) == 2001:
            return (3001, 1)
        if activity == "manufacturing" and int(tid) == 2002:
            return (3002, 1)
        return None

    monkeypatch.setattr(bom_decision_service, "_find_blueprint_for_product", fake_find)
    monkeypatch.setattr(bom_decision_service, "_get_materials", lambda _c, _bp, _act: [(1001, 100)])

    bpo_node = bom_decision_service._build_raw_tree(
        object(),
        conn,
        2001,
        1,
        depth=0,
        me_override=None,
        visited=frozenset(),
        bp_cache={},
        recipe_cache={},
        collected_ids=set(),
    )
    assert bpo_node["bp_me"] == 10
    assert bpo_node["bp_te"] == 20
    assert bpo_node["bp_runs_avail"] is None  # BPO 无限流程

    bpc_node = bom_decision_service._build_raw_tree(
        object(),
        conn,
        2002,
        1,
        depth=0,
        me_override=None,
        visited=frozenset(),
        bp_cache={},
        recipe_cache={},
        collected_ids=set(),
    )
    assert bpc_node["bp_me"] == 8
    assert bpc_node["bp_te"] == 12
    assert bpc_node["bp_runs_avail"] == 10  # 5 runs * 2 qty
    conn.close()


def test_research_scoring_fees_per_run_divides_by_job_count(monkeypatch) -> None:
    """Bug 2: research_scoring 的 fees_per_run 应除以 job_k 而非直接返回总费用。"""
    bp_conn = sqlite3.connect(":memory:")
    bp_conn.execute("CREATE TABLE blueprints (blueprint_type_id INTEGER, max_production_limit INTEGER)")
    bp_conn.execute("CREATE TABLE blueprint_activities (blueprint_type_id INTEGER, activity TEXT, time INTEGER)")
    bp_conn.execute(
        "CREATE TABLE blueprint_materials (blueprint_type_id INTEGER, activity TEXT, material_type_id INTEGER, quantity INTEGER)"
    )
    bp_conn.execute(
        "CREATE TABLE blueprint_products (blueprint_type_id INTEGER, activity TEXT, product_type_id INTEGER, quantity INTEGER, probability REAL)"
    )
    bp_conn.execute(
        "CREATE TABLE market_prices (type_id INTEGER, region_id INTEGER, adjusted_price REAL, sell_price REAL, buy_price REAL, fetch_time TEXT)"
    )
    bp_conn.execute("INSERT INTO blueprints VALUES (1001, 10)")
    bp_conn.execute("INSERT INTO blueprint_activities VALUES (1001, 'copying', 3600)")
    bp_conn.execute("INSERT INTO blueprint_materials VALUES (1001, 'manufacturing', 34, 100)")

    class _FakeDB:
        def connect(self, *_names: str):
            class _Ctx:
                def __enter__(self_inner):
                    return bp_conn

                def __exit__(self_inner, *_a):
                    return False

            return _Ctx()

    monkeypatch.setattr("core.container.get_container", lambda: SimpleNamespace(db=_FakeDB()))
    monkeypatch.setattr(
        research_scoring,
        "copying_plan_cost",
        lambda **_k: {
            "material_cost": 0.0,
            "fee": 4000.0,
            "total_cost": 4000.0,
            "materials": [],
            "runs_per_copy": 2,
            "copies": 4,
            "total_runs": 8,
            "output_runs": 8,
            "per_copy_cost": 1000.0,
        },
    )
    monkeypatch.setattr(research_scoring, "materials_with_names", lambda *_a, **_k: [])

    res = research_scoring.calculate_research_metrics(
        plan_data={"product_type_id": 1001, "blueprint_type_id": 1001},
        char_config={},
        activity="copying",
        mat_hub="Jita",
        sell_hub="Jita",
        price_type_mat="sell",
        price_type_prod="sell",
        system_id=30000142,
        effective_system_id=30000142,
        structure_cost_mult=1.0,
        structure_time_mod=1.0,
        fac_tax=0.0,
        runs=2,
        parallels=4,
    )
    assert res["fees"] == pytest.approx(4000.0)
    assert res["fees_per_run"] == pytest.approx(1000.0)  # 按作业次数均摊而非总费用 4000
    assert res["revenue_per_run"] == 0.0
    bp_conn.close()


def test_bp_flow_planner_does_not_fabricate_capacity_for_exhausted_bpc(monkeypatch) -> None:
    """Bug 3: 已耗尽 BPC（runs=0）可用容量应为 0，不能强行分配 1 流程。"""
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE user_blueprints (id INTEGER PRIMARY KEY, is_bpo INTEGER, quantity INTEGER, runs INTEGER)"
    )
    conn.execute("INSERT INTO user_blueprints VALUES (1, 1, 1, -1), (2, 0, 1, 0)")

    class _FakeDB:
        def connect(self, *_names: str):
            class _Ctx:
                def __enter__(self_inner):
                    return conn

                def __exit__(self_inner, *_a):
                    return False

            return _Ctx()

    monkeypatch.setattr(bp_flow_planner, "get_blueprint_max_limit", lambda *_a, **_k: 0)
    _p, _r, runs_by_bp = bp_flow_planner.allocate_runs_across_selected_blueprints(
        _FakeDB(), {"activity": "manufacturing", "blueprint_type_id": 3001}, [1, 2], total_runs=5
    )
    assert runs_by_bp[2] == 0
    assert runs_by_bp[1] >= 5
    conn.close()


def test_research_output_clamps_bpc_count_when_runs_less_than_copies(monkeypatch) -> None:
    """Bug 4: actual_output_runs < actual_bpc_count 时不得多算总入库流程数。"""
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE user_blueprints ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, hangar_id INTEGER, blueprint_type_id INTEGER, "
        "is_bpo INTEGER, me_level INTEGER, te_level INTEGER, runs INTEGER, quantity INTEGER, "
        "cost_per_run REAL, notes TEXT)"
    )
    monkeypatch.setattr(
        "services.industry.plan_execution._expected_bpc_cost_per_run",
        lambda _tid: 100.0,
    )
    msgs: list[str] = []
    deposited = research_output._deposit_research_output(
        conn,
        plan_id=1,
        activity="invention",
        product_type_id=9999,
        deposit_hangar_id=1,
        runs=1,
        parallels=1,
        decryptor_type_id=None,
        actual_output_runs=3,
        actual_bpc_count=5,
        messages=msgs,
    )
    assert deposited == 1
    row = conn.execute("SELECT quantity, runs FROM user_blueprints WHERE blueprint_type_id=9999").fetchone()
    assert row == (3, 1)  # 3 * 1 == 3，而非 5 * 1 == 5
    conn.close()


def test_cancel_plan_merges_partial_cost_snapshot_with_hangar_cost(monkeypatch) -> None:
    """Bug 5: cancel_plan 成本快照缺键时应合并当前机库成本而非按 0 退库。"""
    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE production_plans ("
        "id INTEGER PRIMARY KEY, product_type_id INTEGER, runs INTEGER, parallels INTEGER, "
        "status TEXT, material_short TEXT, mat_hangar_id INTEGER, deducted_materials TEXT, "
        "material_cost_snapshot TEXT, me_level INTEGER, te_level INTEGER, activity TEXT, "
        "solar_system_id INTEGER, facility TEXT, started_at TEXT, assigned_blueprint_id INTEGER)"
    )
    conn.execute(
        "INSERT INTO production_plans VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (
            1,
            2001,
            1,
            1,
            "in_progress",
            "{}",
            7,
            json.dumps({"1001": 10, "1002": 5}),
            json.dumps({"unit": {"1001": 50.0}}),  # 缺少 1002
            0,
            0,
            "manufacturing",
            30000142,
            "",
            None,
            None,
        ),
    )

    recorded: list[tuple[int, int, float]] = []

    class _FakeDB:
        def write_transaction(self, _name: str):
            class _Ctx:
                def __enter__(self_inner):
                    return conn

                def __exit__(self_inner, *_a):
                    return False

            return _Ctx()

        def connect(self, _name: str):
            class _Ctx:
                def __enter__(self_inner):
                    return conn

                def __exit__(self_inner, *_a):
                    return False

            return _Ctx()

    monkeypatch.setattr(cancel_mod, "_container", lambda: SimpleNamespace(db=_FakeDB()))
    monkeypatch.setattr(
        "services.storage.inventory_manager.get_hangar_cost_map",
        lambda _hid: {1001: 40.0, 1002: 120.0},
    )
    monkeypatch.setattr(
        "services.storage.inventory_manager.add_item",
        lambda _hid, tid, qty, cost, **_k: recorded.append((tid, qty, cost)),
    )
    monkeypatch.setattr(
        "services.infra.name_resolver.resolve_item_names_batch",
        lambda _c, tids: {t: f"Item{t}" for t in tids},
    )
    monkeypatch.setattr(cancel_mod, "_clear_plan_bindings", lambda *_a, **_k: None)

    res = cancel_mod.cancel_plan({"id": 1})
    assert res["ok"] is True
    cost_by_tid = {tid: cost for tid, _qty, cost in recorded}
    assert cost_by_tid[1001] == pytest.approx(50.0)  # 快照优先
    assert cost_by_tid[1002] == pytest.approx(120.0)  # 缺失键回退机库均价而非 0
    conn.close()


def test_plan_rebuild_prune_preserves_locked_child_mother_links(monkeypatch) -> None:
    """Bug 6: prune=True 时不得清空在产锁定子项的 source_mother_ids 与 demand。"""
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE production_plans ("
        "id INTEGER PRIMARY KEY, product_type_id INTEGER, sub_level INTEGER, status TEXT, "
        "source_mother_ids TEXT, demand INTEGER, group_number INTEGER, runs INTEGER, parallels INTEGER)"
    )
    conn.execute("INSERT INTO production_plans VALUES (10, 2003, 1, 'in_progress', '1', 50, 1, 5, 1)")
    updates: list[tuple[int, dict]] = []

    class _FakeRepo:
        def update(self, pid: int, **kwargs):
            updates.append((pid, kwargs))

        def delete_many(self, _ids):
            return None

    class _FakeDB:
        def connect(self, *_names: str):
            class _Ctx:
                def __enter__(self_inner):
                    return conn

                def __exit__(self_inner, *_a):
                    return False

            return _Ctx()

    monkeypatch.setattr(plan_rebuild, "get_container", lambda: SimpleNamespace(db=_FakeDB(), plan_repo=_FakeRepo()))
    plan_rebuild.rebuild_children(create=False, prune=True)
    assert updates == []
    conn.close()


def test_workbench_import_wallet_items_accumulates_total_cost(monkeypatch) -> None:
    """Bug 7: workbench.import_procurement_wallet 传 body.items 时应正确累加 total_cost。"""
    from api.routes.industry import workbench
    from api.routes.industry.schemas import ProcurementWalletImportRequest

    monkeypatch.setattr(workbench, "_snapshot_hangar_items", lambda _hid: ({}, {}))
    monkeypatch.setattr(
        "services.storage.inventory_manager.apply_inventory_import",
        lambda _hid, data, _mode: (len(data), 0),
    )
    monkeypatch.setattr(
        workbench,
        "get_event_bus",
        lambda: SimpleNamespace(publish=lambda *_a, **_k: None),
    )

    body = ProcurementWalletImportRequest(
        hangar_id=1,
        items=[
            {"type_id": 34, "qty": 100, "unit_price": 5.5, "selected": True},
            {"type_id": 35, "qty": 20, "unit_price": 10.0, "selected": True},
            {"type_id": 36, "qty": 50, "unit_price": 99.0, "selected": False},
        ],
    )
    res = workbench.import_procurement_wallet(body)
    assert res["added"] == 2
    assert res["total_cost"] == pytest.approx(750.0)


def test_hauling_cache_is_thread_safe_under_eviction() -> None:
    """Bug 8: _HAULING_CACHE 在多线程并发写入与淘汰时不得抛 RuntimeError。"""
    hauling._HAULING_CACHE.clear()
    errors: list[Exception] = []

    def worker(tid: int) -> None:
        try:
            for i in range(120):
                hauling._put_hauling_cache((tid, i), {"t": tid}, [{"i": i}])
                with hauling._HAULING_CACHE_LOCK:
                    _ = hauling._HAULING_CACHE.get((tid, i))
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    assert len(hauling._HAULING_CACHE) <= hauling._HAULING_CACHE_MAX
