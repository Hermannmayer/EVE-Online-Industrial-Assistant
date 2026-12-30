"""plan_service 测试 — 共享「加入制造规划」落库"""

import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

import services.industry.research_calculator as rc
from domain.research import te_percent_to_level
from services.industry import plan_execution, plan_service
from services.industry.hangar_industry_config import resolve_rig_multipliers
from services.industry.plan_aggregator import (
    aggregate_procurement,
    calculate_output_with_overflow,
    check_inventory,
    collect_direct_materials,
    get_market_prices,
)
from services.industry.plan_execution import cancel_plan
from services.industry.plan_rebuild import compute_child_forest
from services.industry.research_calculator import research_costs_batch
from services.market.multibuy_helper import estimate_hauling, format_multibuy
from services.repositories.plan_repository import PlanRepository
from services.storage import inventory_manager


def _build_user(db_manager):
    with db_manager.connect("user") as conn:
        conn.execute(
            "CREATE TABLE production_plans (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "product_type_id INTEGER, product_name TEXT, runs INTEGER, parallels INTEGER, "
            "me_level INTEGER, te_level INTEGER, mat_hub TEXT, sell_hub TEXT, facility TEXT, "
            "char_name TEXT, status TEXT, profit REAL, margin REAL, score REAL, iskph REAL, "
            "material_cost REAL, calculated_time REAL, daily_output REAL, created_at TEXT, "
            "deposit_hangar_id INTEGER, mat_hangar_id INTEGER, solar_system_id INTEGER, "
            "materials_ready INTEGER DEFAULT 0, assigned_blueprint_id INTEGER DEFAULT NULL)"
        )
        # 自动绑定/释放读取的关联表（schema v7 迁移产物），测试库补齐
        conn.execute(
            "CREATE TABLE IF NOT EXISTS plan_blueprint_bindings ("
            "plan_id INTEGER NOT NULL, blueprint_id INTEGER NOT NULL, runs_used INTEGER DEFAULT 0, "
            "PRIMARY KEY (plan_id, blueprint_id))"
        )
    return db_manager


class _StubScoring:
    """容器里 `scoring_service()` 的最小替身：只认 `manufacturing_unit_costs`。

    默认「什么都算不出」= 空 dict（对应无制造蓝图/科研行产物/反应产物），
    界面据此显示 `—`；`calls` 记下每次问的 (type_ids, 参数)，供分组口径断言。
    """

    def __init__(self, unit_costs: dict[int, float] | None = None) -> None:
        self.unit_costs = unit_costs or {}
        self.calls: list[tuple[list[int], dict]] = []

    def manufacturing_unit_costs(self, type_ids, **kw) -> dict[int, float]:
        self.calls.append((sorted(int(t) for t in type_ids), kw))
        return {int(t): self.unit_costs[int(t)] for t in type_ids if int(t) in self.unit_costs}


def _patch_container(db_manager, monkeypatch, scoring=None):
    container = SimpleNamespace(
        db=db_manager,
        plan_repo=PlanRepository(db_manager),
        scoring_service=lambda: scoring or _StubScoring(),
    )
    from services.industry import plan_service_enrich

    monkeypatch.setattr(plan_service, "get_container", lambda: container)
    monkeypatch.setattr(plan_service_enrich, "_get_container", lambda: container)
    # insert_plan/insert_plans_batch 内部自动绑定走 plan_execution._container，也指向临时库
    monkeypatch.setattr(plan_execution, "_container", lambda: container)


def test_enrich_icon_type_id_uses_the_blueprint_product_for_science_rows():
    """科研行的图标 type_id 取「这张蓝图造出来的物品」。

    回归（2026-10-06 用户报）：科研行的 `product_type_id` 是**蓝图**，而图标缓存里只有
    物品（没有蓝图 png）—— 拿它去查必然没有图标，产线小助手的行首于是只剩类别首字
    「科」。制造行不受影响（产物本身就是物品）。
    """
    enrich = {
        "owned_bp": set(),
        "prod_to_bp": {},
        "bp_to_prod": {3009: 2002},
        "hangar_names": {},
        "binding_map": {},
        "need_map": {},
        "bp_level": {},
        "cap_map": {},
    }
    rows = plan_service._enrich_rows(
        [
            {"id": 1, "product_type_id": 2001, "activity": "manufacturing"},
            {"id": 2, "product_type_id": 3009, "activity": "invention"},
            {"id": 3, "product_type_id": 3008, "activity": "copying"},  # 蓝图没查到产物 → 0
        ],
        enrich,
    )

    assert [r["icon_type_id"] for r in rows] == [2001, 2002, 0]


def test_insert_plan(db_manager, monkeypatch):
    _build_user(db_manager)
    _patch_container(db_manager, monkeypatch)
    pid = plan_service.insert_plan(
        2001,
        "渡鸦级",
        {"runs": 2, "parallels": 1, "me": 0, "te": 0, "char": "甲"},
        metrics={"profit": 1.0, "margin": 2.0, "score": 3.0, "iskph": 4.0, "material_cost": 5.0},
    )
    assert pid > 0
    with db_manager.connect("user") as conn:
        row = conn.execute("SELECT * FROM production_plans WHERE id=?", (pid,)).fetchone()
        assert row["product_type_id"] == 2001
        assert row["runs"] == 2
        assert row["profit"] == 1.0
        assert row["status"] == "pending"


def test_insert_plan_defaults(db_manager, monkeypatch):
    _build_user(db_manager)
    _patch_container(db_manager, monkeypatch)
    pid = plan_service.insert_plan(2001, "渡鸦级", {})
    assert pid > 0
    with db_manager.connect("user") as conn:
        row = conn.execute("SELECT * FROM production_plans WHERE id=?", (pid,)).fetchone()
        assert row["runs"] == 1
        assert row["me_level"] == 0


def test_insert_plans_batch(db_manager, monkeypatch):
    """批量插入多行（一次连接），返回对应 plan_id 列表"""
    _build_user(db_manager)
    _patch_container(db_manager, monkeypatch)
    rows = [
        {
            "type_id": 2001,
            "product_name": "渡鸦级",
            "data": {"runs": 2, "parallels": 3, "me": 0, "te": 0},
            "metrics": {"profit": 1.0, "material_cost": 5.0},
        },
        {
            "type_id": 2002,
            "product_name": "无人机",
            "data": {"runs": 1, "parallels": 1, "me": 0, "te": 0},
            "metrics": {"profit": 2.0},
        },
    ]
    ids = plan_service.insert_plans_batch(rows)
    assert len(ids) == 2 and all(i > 0 for i in ids)
    with db_manager.connect("user") as conn:
        cnt = conn.execute("SELECT COUNT(*) FROM production_plans").fetchone()[0]
        assert cnt == 2
        r1 = conn.execute("SELECT * FROM production_plans WHERE id=?", (ids[0],)).fetchone()
        assert r1["parallels"] == 3
        assert r1["profit"] == 1.0


def test_insert_plans_batch_empty(db_manager, monkeypatch):
    _build_user(db_manager)
    _patch_container(db_manager, monkeypatch)
    assert plan_service.insert_plans_batch([]) == []


def test_insert_plan_sets_materials_ready(db_manager, monkeypatch):
    """新加入产线自动勾选备料 → insert_plan 写入 materials_ready=1"""
    _build_user(db_manager)
    _patch_container(db_manager, monkeypatch)
    pid = plan_service.insert_plan(2001, "渡鸦级", {"runs": 1, "parallels": 1, "me": 0, "te": 0})
    assert pid > 0
    with db_manager.connect("user") as conn:
        row = conn.execute("SELECT materials_ready FROM production_plans WHERE id=?", (pid,)).fetchone()
        assert row["materials_ready"] == 1


def test_insert_plans_batch_sets_materials_ready(db_manager, monkeypatch):
    """批量加入制造规划同样自动勾选备料 → 每条 materials_ready=1"""
    _build_user(db_manager)
    _patch_container(db_manager, monkeypatch)
    rows = [
        {"type_id": 2001, "product_name": "渡鸦级", "data": {"runs": 1, "parallels": 1}},
        {"type_id": 2002, "product_name": "无人机", "data": {"runs": 2, "parallels": 1}},
    ]
    ids = plan_service.insert_plans_batch(rows)
    assert len(ids) == 2
    with db_manager.connect("user") as conn:
        for pid in ids:
            row = conn.execute("SELECT materials_ready FROM production_plans WHERE id=?", (pid,)).fetchone()
            assert row["materials_ready"] == 1


# ══════════════════════════════════════
#  enrich_plan_hangar_names — 设施/输出列显示补全
# ══════════════════════════════════════


class TestEnrichPlanHangarNames:
    def test_facility_filled_from_material_hangar(self):
        """空 facility + 有材料机库 → 填材料机库名称"""
        rows = [{"mat_hangar_id": 3, "facility": "", "deposit_hangar_id": None}]
        out = plan_service.enrich_plan_hangar_names(rows, {3: "材料仓库A"})
        assert out[0]["facility"] == "材料仓库A"

    def test_explicit_facility_preserved(self):
        """显式 facility 不被覆盖"""
        rows = [{"mat_hangar_id": 3, "facility": "自定义设施", "deposit_hangar_id": None}]
        out = plan_service.enrich_plan_hangar_names(rows, {3: "材料仓库A"})
        assert out[0]["facility"] == "自定义设施"

    def test_no_mat_hangar_unchanged(self):
        """无材料机库 → facility 保持空"""
        rows = [{"mat_hangar_id": None, "facility": "", "deposit_hangar_id": None}]
        out = plan_service.enrich_plan_hangar_names(rows, {})
        assert out[0]["facility"] == ""

    def test_unknown_hangar_id_unchanged(self):
        """机库 id 不在映射中 → facility 保持空"""
        rows = [{"mat_hangar_id": 99, "facility": "", "deposit_hangar_id": None}]
        out = plan_service.enrich_plan_hangar_names(rows, {3: "材料仓库A"})
        assert out[0]["facility"] == ""

    def test_output_hangar_from_deposit(self):
        """输出列显示输出机库：output_hangar 来自 deposit_hangar_id（不是输出数量）"""
        rows = [{"mat_hangar_id": None, "facility": "", "deposit_hangar_id": 7}]
        out = plan_service.enrich_plan_hangar_names(rows, {7: "成品仓库"})
        assert out[0]["output_hangar"] == "成品仓库"

    def test_no_deposit_output_empty(self):
        """无输出机库 → output_hangar 为空"""
        rows = [{"mat_hangar_id": None, "facility": "", "deposit_hangar_id": None}]
        out = plan_service.enrich_plan_hangar_names(rows, {7: "成品仓库"})
        assert out[0]["output_hangar"] == ""

    def test_returns_same_list(self):
        """原地修改并返回同一列表（与 load_plans 现有补全风格一致）"""
        rows = [{"mat_hangar_id": 1, "facility": "", "deposit_hangar_id": 2}]
        assert plan_service.enrich_plan_hangar_names(rows, {1: "A", 2: "B"}) is rows


# ══════════════════════════════════════════
#  group_and_sort_plans — 母项在前树状排序
# ══════════════════════════════════════════


class TestGroupAndSortPlans:
    def test_parent_first_children_after(self):
        plans = [
            {"id": 1, "group_id": 10, "child_level": 0, "status": "pending"},
            {"id": 3, "group_id": 10, "child_level": 2, "status": "pending"},
            {"id": 2, "group_id": 10, "child_level": 1, "status": "pending"},
            {"id": 9, "group_id": 0, "child_level": 0, "status": "pending"},
        ]
        ordered = plan_service.group_and_sort_plans(plans)
        assert [p["id"] for p in ordered] == [1, 2, 3, 9]

    def test_pending_children_attached_to_parent(self):
        plans = [
            {"id": 1, "group_id": 10, "child_level": 0, "status": "pending"},
            {"id": 2, "group_id": 10, "child_level": 1, "status": "pending"},
            {"id": 3, "group_id": 10, "child_level": 1, "status": "in_progress"},
            {"id": 4, "group_id": 10, "child_level": 1, "status": "completed"},
        ]
        ordered = plan_service.group_and_sort_plans(plans)
        assert ordered[0]["_pending_children"] == 2  # 完成态不计

    def test_multiple_groups_then_standalone(self):
        plans = [
            {"id": 9, "group_id": 0, "child_level": 0, "status": "pending"},
            {"id": 5, "group_id": 20, "child_level": 0, "status": "pending"},
            {"id": 6, "group_id": 20, "child_level": 1, "status": "pending"},
            {"id": 1, "group_id": 10, "child_level": 0, "status": "pending"},
            {"id": 2, "group_id": 10, "child_level": 1, "status": "pending"},
        ]
        ordered = plan_service.group_and_sort_plans(plans)
        ids = [p["id"] for p in ordered]
        assert ids == [1, 2, 5, 6, 9]  # 组 10 → 组 20 → 独立计划殿后

    def test_no_pending_children_key_on_standalone(self):
        plans = [{"id": 9, "group_id": 0, "child_level": 0, "status": "pending"}]
        ordered = plan_service.group_and_sort_plans(plans)
        assert "_pending_children" not in ordered[0]

    def test_shared_children_lifted_to_synthetic_root(self):
        """跨 ≥2 母项引用的子行提升到「共享组件」合成根（group_id=-1），殿后于各母项组。"""
        plans = [
            {"id": 1, "group_id": 10, "child_level": 0, "status": "pending"},
            {"id": 2, "group_id": 10, "child_level": 1, "status": "pending"},
            {"id": 5, "group_id": 20, "child_level": 0, "status": "pending"},
            {"id": 3, "group_id": 20, "child_level": 1, "source_mother_ids": "1,5", "status": "pending"},
        ]
        ordered = plan_service.group_and_sort_plans(plans)
        assert [p["id"] for p in ordered] == [1, 2, 5, None, 3]  # 合成根 id=None
        assert ordered[3]["_synthetic"] is True
        assert ordered[3]["group_id"] == -1
        assert ordered[3]["product_name"] == "共享组件"

    def test_single_source_child_stays_in_mother_group(self):
        """仅被一个母项引用的子行保留在原组（不提升共享区）。"""
        plans = [
            {"id": 1, "group_id": 10, "child_level": 0, "status": "pending"},
            {"id": 2, "group_id": 10, "child_level": 1, "source_mother_ids": "1", "status": "pending"},
        ]
        ordered = plan_service.group_and_sort_plans(plans)
        assert [p["id"] for p in ordered] == [1, 2]  # 不插入合成根


# ══════════════════════════════════════════
#  load_plans_for_wizard — 非完成计划数据源
# ══════════════════════════════════════════


class TestLoadPlansForWizard:
    def test_excludes_completed_and_enriches(self, temp_db, monkeypatch):
        _build_user(temp_db)
        with temp_db.connect("user") as conn:
            conn.execute("CREATE TABLE hangars (id INTEGER PRIMARY KEY, name TEXT, solar_system_id INTEGER)")
            conn.execute(
                "CREATE TABLE user_blueprints (id INTEGER PRIMARY KEY, blueprint_type_id INTEGER,"
                " hangar_id INTEGER, is_bpo INTEGER, me_level INTEGER, te_level INTEGER,"
                " runs INTEGER, quantity INTEGER, notes TEXT)"
            )
            for i, status in enumerate(["pending", "in_progress", "completed", "done"], start=1):
                conn.execute(
                    "INSERT INTO production_plans (id, product_type_id, product_name, status) VALUES (?,?,?,?)",
                    (i, 2001, f"计划{i}", status),
                )
        _patch_container(temp_db, monkeypatch)
        rows = plan_service.load_plans_for_wizard()
        statuses = [r["status"] for r in rows]
        assert "completed" not in statuses
        assert "done" not in statuses
        assert len(rows) == 2
        assert all("category" in r for r in rows)
        assert all("has_image" in r for r in rows)
        assert all("group_id" in r for r in rows)


class TestLineLevels:
    """逐线 ME/TE 列表 —— 并行产线各按绑定蓝图结算。"""

    def test_all_bound(self):
        from services.industry.plan_service import _line_levels

        assert _line_levels([10, 11], 2, {10: (5, 10), 11: (8, 20)}) == [(5, 10), (8, 20)]

    def test_unbound_lines_take_worst_bound(self):
        """未绑的线取已绑里最差那张：ME 与 TE **分别**取最小值（各自保守界）。"""
        from services.industry.plan_service import _line_levels

        assert _line_levels([10, 11], 3, {10: (5, 20), 11: (8, 10)}) == [(5, 20), (8, 10), (5, 10)]

    def test_no_binding_returns_empty(self):
        """一张没绑 → 空列表，由 calculate_plan_metrics 回退计划级。"""
        from services.industry.plan_service import _line_levels

        assert _line_levels([], 2, {10: (5, 10)}) == []

    def test_unknown_blueprint_ids_ignored(self):
        from services.industry.plan_service import _line_levels

        assert _line_levels([999], 1, {10: (5, 10)}) == []

    def test_more_bound_than_need_truncates(self):
        from services.industry.plan_service import _line_levels

        assert _line_levels([10, 11, 12], 2, {10: (5, 10), 11: (6, 11), 12: (7, 12)}) == [(5, 10), (6, 11)]


def test_attach_make_costs_groups_by_hub_and_hangar_and_keeps_none(monkeypatch):
    """「自制成本/件」补数：按（材料 Hub, 材料机库）分组批量问，**算不出的保持 None**。

    helper 不返回的 type（无制造蓝图 / 取不到价 / 科研行产物是蓝图 / 反应产物）不能填 0
    —— 界面靠 `None` 显示 `—`，0 会被读成「自己造不要钱」。
    """
    stub = _StubScoring({2001: 1234.5})
    _patch_container(None, monkeypatch, stub)

    rows = plan_service._attach_make_costs(
        [
            {"id": 1, "product_type_id": 2001, "mat_hub": "Jita", "mat_hangar_id": 5},
            {"id": 2, "product_type_id": 3009, "mat_hub": "Jita", "mat_hangar_id": 5},
            {"id": 3, "product_type_id": 2002, "mat_hub": "Amarr", "mat_hangar_id": None},
            {"id": 4, "product_type_id": None},
        ]
    )

    assert [r["make_cost"] for r in rows] == [1234.5, None, None, None]
    assert [(tids, kw["mat_hub"], kw["hangar_id"]) for tids, kw in stub.calls] == [
        ([2001, 3009], "Jita", 5),
        ([2002], "Amarr", None),
    ]


def test_attach_make_costs_folds_group_subitem_make_cost(temp_db, monkeypatch):
    """拆解母项的「自制成本/件」按同组更深子项的**自制单件成本**折算。

    回归：只看当前 filter 的 rows 会让被筛掉的子项按**市价**算 —— 母项成本虚高
    （真库 383 灼烧 XL：1,423,889.99 市价口径 → 959,435 自制口径）。子项行必须
    直接从 user.db 按 `group_number` 查。
    """
    from core.cache import TtlLRUCache
    from services.market.scoring_service import ScoringService

    with temp_db.connect("user") as conn:
        conn.execute(
            "CREATE TABLE production_plans (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "product_type_id INTEGER, group_number INTEGER DEFAULT 0, sub_level INTEGER DEFAULT 0, "
            "runs INTEGER DEFAULT 1, parallels INTEGER DEFAULT 1, mat_hub TEXT, mat_hangar_id INTEGER)"
        )
        conn.execute(
            "INSERT INTO production_plans (id, product_type_id, group_number, sub_level, runs, parallels, mat_hub) "
            "VALUES (1, 2001, 7, 0, 1, 1, 'Jita'), (2, 2002, 7, 1, 1, 1, 'Jita')"
        )
    # 渡鸦级(2001) 多要 2 个无人机(2002)：同组另有一条 2002 的自制产线
    with temp_db.connect("bp") as conn:
        conn.execute("INSERT INTO blueprint_materials VALUES (3001, 'manufacturing', 2002, 2, 10)")

    svc = ScoringService(temp_db, TtlLRUCache(max_size=10))
    _patch_container(temp_db, monkeypatch, svc)

    sub_cost = svc.manufacturing_unit_costs([2002], mat_hub="Jita", price_type_mat="sell")[2002]
    plain = svc.manufacturing_unit_costs([2001], mat_hub="Jita", price_type_mat="sell")[2001]
    expected = svc.manufacturing_unit_costs(
        [2001], mat_hub="Jita", price_type_mat="sell", cost_overrides={2002: sub_cost}
    )[2001]

    rows = plan_service._attach_make_costs(
        [{"id": 1, "product_type_id": 2001, "group_number": 7, "sub_level": 0, "mat_hub": "Jita"}]
    )

    assert expected < plain, "自制件比市价便宜，折算后必须更低（否则这个用例测不出折叠）"
    assert rows[0]["make_cost"] == pytest.approx(expected, abs=0.01)


def test_attach_make_costs_uses_snapshot_after_child_removed(temp_db, monkeypatch):
    """03-11 回归：子项行删除后，母项「自制成本/件」用删除前固化的 snapshot。

    用户实测：有母项的子项跑完被删除后，母项「该子项成本」回退**买入市价**、偏高，
    本来赚钱的母项变不赚钱。修复：子项删除前把单件自制成本写进母项
    `subitem_cost_snapshot`；这里只剩母项一行（模拟已删除），折算仍须用 snapshot 的自制价。
    """
    import json

    from core.cache import TtlLRUCache
    from services.market.scoring_service import ScoringService

    with temp_db.connect("bp") as conn:
        # 渡鸦级(2001) 多要 2 个无人机(2002)
        conn.execute("INSERT INTO blueprint_materials VALUES (3001, 'manufacturing', 2002, 2, 10)")

    svc = ScoringService(temp_db, TtlLRUCache(max_size=10))
    _patch_container(temp_db, monkeypatch, svc)

    # 子项 2002 的自制单件成本（= 删除前固化的值）
    sub_cost = svc.manufacturing_unit_costs([2002], mat_hub="Jita", price_type_mat="sell")[2002]
    plain = svc.manufacturing_unit_costs([2001], mat_hub="Jita", price_type_mat="sell")[2001]
    expected = svc.manufacturing_unit_costs(
        [2001], mat_hub="Jita", price_type_mat="sell", cost_overrides={2002: sub_cost}
    )[2001]

    with temp_db.connect("user") as conn:
        conn.execute(
            "CREATE TABLE production_plans (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "product_type_id INTEGER, group_number INTEGER DEFAULT 0, sub_level INTEGER DEFAULT 0, "
            "runs INTEGER DEFAULT 1, parallels INTEGER DEFAULT 1, mat_hub TEXT, mat_hangar_id INTEGER, "
            "subitem_cost_snapshot TEXT DEFAULT '')"
        )
        snapshot = json.dumps({"2002": {"unit_cost": sub_cost, "covered_qty": 2.0}})
        conn.execute(
            "INSERT INTO production_plans "
            "(id, product_type_id, group_number, sub_level, runs, parallels, mat_hub, subitem_cost_snapshot) "
            "VALUES (1, 2001, 7, 0, 1, 1, 'Jita', ?)",
            (snapshot,),
        )

    # 生产路径里 rows 来自 `_fetch_rows`（SELECT *，必带 snapshot 列）→ 模拟同一形状
    rows = plan_service._attach_make_costs(
        [
            {
                "id": 1,
                "product_type_id": 2001,
                "group_number": 7,
                "sub_level": 0,
                "mat_hub": "Jita",
                "subitem_cost_snapshot": snapshot,
            }
        ]
    )

    assert expected < plain, "自制件比市价便宜，折算后必须更低（否则这个用例测不出回退）"
    assert rows[0]["make_cost"] == pytest.approx(expected, abs=0.01), "子项行已删，母项仍须按 snapshot 自制价折算"


# ── Merged from test_phase0_industry.py ──


def _clear_singleton_cache() -> None:
    from services.infra.database_manager import get_db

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


# ── Merged from test_phase1_industry_p1.py ──


def test_calculate_output_with_overflow_multiplies_per_run(temp_db):
    with temp_db.connect("bp") as conn:
        conn.execute("DELETE FROM blueprint_products WHERE blueprint_type_id=3001")
        conn.execute("INSERT INTO blueprint_products VALUES (3001, 'manufacturing', 2001, 10)")
    with temp_db.connect("mkt") as conn:
        conn.execute(
            "INSERT OR REPLACE INTO market_prices (type_id, region_id, sell_price, buy_price) VALUES (2001, 10000002, 12.5, 10.0)"
        )

    plan = {
        "product_type_id": 2001,
        "product_name": "弹药",
        "runs": 2,
        "parallels": 3,
        "me_level": 0,
        "sub_level": 0,
        "status": "pending",
    }
    with temp_db.connect("user", "ref", "bp", "mkt") as conn:
        out = calculate_output_with_overflow(conn, [plan])

    assert out[0]["total_qty"] == 60
    assert out[0]["plan_value"] == pytest.approx(60 * 12.5)


def test_reaction_plan_supported_in_procurement_and_direct_materials(temp_db):
    with temp_db.connect("ref") as conn:
        conn.execute(
            "INSERT OR REPLACE INTO item (type_id, zh_name, en_name, volume) VALUES (5001, '反应产物', 'Reaction Product', 1.0)"
        )
        conn.execute(
            "INSERT OR REPLACE INTO item (type_id, zh_name, en_name, volume) VALUES (5002, '反应原料', 'Reaction Input', 0.5)"
        )
    with temp_db.connect("bp") as conn:
        conn.execute("INSERT INTO blueprint_activities VALUES (5501, 'reaction', 3600)")
        conn.execute("INSERT INTO blueprint_products VALUES (5501, 'reaction', 5001, 4)")
        conn.execute("INSERT INTO blueprint_materials VALUES (5501, 'reaction', 5002, 25, 0)")
    with temp_db.connect("mkt") as conn:
        conn.execute(
            "INSERT OR REPLACE INTO market_prices (type_id, region_id, sell_price, buy_price) VALUES (5002, 10000002, 10.0, 8.0)"
        )

    plan = {"product_type_id": 5001, "runs": 3, "parallels": 2, "me_level": 10, "activity": "reaction"}
    with temp_db.connect("user", "ref", "bp", "mkt") as conn:
        rows, cost, vol = aggregate_procurement(conn, [plan], price_type="sell")
        mats = collect_direct_materials(conn, [plan])

    by_type = {r["type_id"]: r for r in rows}
    assert by_type[5002]["need"] == 150
    assert cost == pytest.approx(150 * 10.0)
    assert vol == pytest.approx(150 * 0.5)
    assert mats[5002]["total_qty"] == 150


def test_rig_multipliers_ignore_missing_rig_without_dropping_group_filter(temp_db):
    with temp_db.connect("ref") as conn:
        cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(item)")}
        if "group_id" not in cols:
            conn.execute("ALTER TABLE item ADD COLUMN group_id INTEGER")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS structure_rigs (type_id INTEGER PRIMARY KEY, mat_bonus REAL, time_bonus REAL)"
        )
        conn.execute("INSERT OR REPLACE INTO structure_rigs VALUES (43920, -2.0, 0.0)")
        conn.execute(
            "INSERT OR REPLACE INTO item (type_id, zh_name, en_name, group_id) VALUES (43920, '装备钻机', 'Rig', 1816)"
        )

    mat_mult, time_mult = resolve_rig_multipliers([43920, 999999], activity="invention", _db=temp_db)
    assert mat_mult == 1.0
    assert time_mult == 1.0


def test_cancel_ready_plan_returns_materials(db_manager):
    with db_manager.connect("user") as conn:
        conn.executescript(
            """
            CREATE TABLE hangars (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE);
            CREATE TABLE inventory_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT, hangar_id INTEGER, type_id INTEGER,
                quantity INTEGER, cost_price REAL, created_at TEXT
            );
            CREATE TABLE production_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT, product_type_id INTEGER, runs INTEGER,
                parallels INTEGER, status TEXT, mat_hangar_id INTEGER, started_at TEXT,
                material_short TEXT, deducted_materials TEXT, material_cost_snapshot TEXT,
                assigned_blueprint_id INTEGER, me_level INTEGER DEFAULT 0, te_level INTEGER DEFAULT 0,
                activity TEXT DEFAULT 'manufacturing', solar_system_id INTEGER, facility TEXT DEFAULT ''
            );
            CREATE TABLE plan_blueprint_bindings (plan_id INTEGER, blueprint_id INTEGER, runs_used INTEGER);
            INSERT INTO hangars (id, name) VALUES (1, '主库');
            INSERT INTO production_plans (
                id, product_type_id, runs, parallels, status, mat_hangar_id,
                started_at, deducted_materials, material_cost_snapshot
            ) VALUES (10, 2001, 1, 1, 'ready', 1, '2026-01-01 00:00:00', ?, ?);
            """
        )
        conn.execute(
            "UPDATE production_plans SET deducted_materials=?, material_cost_snapshot=? WHERE id=10",
            (json.dumps({"1001": 250}), json.dumps({"total": 1250.0, "unit": {"1001": 5.0}})),
        )

    res = cancel_plan({"id": 10, "status": "ready"})
    assert res["ok"] is True
    assert res["returned"] == 250
    with db_manager.connect("user") as conn:
        status = conn.execute("SELECT status FROM production_plans WHERE id=10").fetchone()[0]
        qty = conn.execute("SELECT quantity FROM inventory_items WHERE hangar_id=1 AND type_id=1001").fetchone()[0]
    assert status == "pending"
    assert qty == 250


def test_move_items_handles_null_cost_price(db_manager):
    with db_manager.connect("user") as conn:
        conn.executescript(
            """
            CREATE TABLE inventory_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT, hangar_id INTEGER, type_id INTEGER,
                quantity INTEGER, cost_price REAL, created_at TEXT
            );
            INSERT INTO inventory_items (id, hangar_id, type_id, quantity, cost_price, created_at)
            VALUES (1, 1, 1001, 100, NULL, '2026-01-01 00:00:00');
            INSERT INTO inventory_items (id, hangar_id, type_id, quantity, cost_price, created_at)
            VALUES (2, 2, 1001, 100, 10.0, '2026-01-01 00:00:00');
            """
        )

    inventory_manager.move_items([1], 2)
    with db_manager.connect("user") as conn:
        row = conn.execute(
            "SELECT quantity, cost_price FROM inventory_items WHERE hangar_id=2 AND type_id=1001"
        ).fetchone()
    assert tuple(row) == (200, 5.0)


def test_chunked_in_queries_handle_over_999_ids(temp_db):
    many_ids = list(range(10000, 11100))
    with temp_db.connect("user") as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS inventory_items (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "hangar_id INTEGER, type_id INTEGER, quantity INTEGER, cost_price REAL)"
        )
        conn.execute(
            "INSERT INTO inventory_items (hangar_id, type_id, quantity, cost_price) VALUES (1, 10005, 42, 1.0)"
        )

    with temp_db.connect("user", "ref", "bp", "mkt") as conn:
        inv = check_inventory(conn, set(many_ids))
        prices = get_market_prices(conn, set(many_ids))
    assert inv == {10005: 42}
    assert isinstance(prices, dict)

    mats = inventory_manager.get_blueprint_materials_batch(many_ids)
    assert len(mats) == len(many_ids)

    with temp_db.connect("bp") as bp_conn:
        costs = research_costs_batch(bp_conn, many_ids)
    assert len(costs) == len(many_ids)


# ── Merged from test_phase3_features.py (multibuy/hauling) ──


def test_format_multibuy_basic_and_filtering() -> None:
    text = format_multibuy(
        [
            {"name": "Tritanium", "quantity": 1000},
            {"name": " 三钛合金 ", "quantity": 250},
            {"name": "", "quantity": 10},
            {"name": "Pyerite", "quantity": 0},
            {"name": "Mexallon", "quantity": -5},
        ]
    )
    assert text == "Tritanium 1000\n三钛合金 250"
    assert format_multibuy([]) == ""


def test_estimate_hauling_with_real_sqlite(tmp_path: Path) -> None:
    ref_db = tmp_path / "reference.db"
    conn = sqlite3.connect(ref_db)
    conn.execute(
        """
        CREATE TABLE item (
            type_id INTEGER PRIMARY KEY,
            en_name TEXT,
            zh_name TEXT,
            volume REAL
        )
        """
    )
    conn.executemany(
        "INSERT INTO item (type_id, en_name, zh_name, volume) VALUES (?, ?, ?, ?)",
        [
            (34, "Tritanium", "三钛合金", 0.01),
            (587, "Rifter", "裂谷级", 27500.0),
        ],
    )
    conn.commit()
    conn.close()

    result = estimate_hauling(
        [
            {"type_id": 34, "name": "Tritanium", "quantity": 1000, "unit_price": 5.0},
            {"name": "裂谷级", "quantity": 2, "unit_price": 500000.0},
        ],
        db=ref_db,
        isk_per_m3=800.0,
        collateral_rate=0.01,
    )

    assert result["volume_m3"] == pytest.approx(55010.0)
    assert result["total_value"] == pytest.approx(1005000.0)
    expected_cost = 55010.0 * 800.0 + 1005000.0 * 0.01
    assert result["hauling_cost"] == pytest.approx(expected_cost)
    assert result["total_quantity"] == 1002
    assert result["unit_hauling_cost"] == pytest.approx(expected_cost / 1002)
    assert len(result["items"]) == 2
    assert result["items"][0]["unit_hauling_cost"] == pytest.approx(0.01 * 800.0 + 5.0 * 0.01)


# ── Merged from test_adversarial_audit_fixes.py (wave3c BPC split & gantt) ──


def test_wave3c_bpc_split_preserves_full_and_partial_rows(tmp_path):
    """W2: 多张 BPC 部分消耗时拆分为满流程副本 + 1 张剩余流程副本，不坍缩超上限。"""
    import sqlite3

    from services.industry.plan_bp_binding import consume_bpc_runs

    conn = sqlite3.connect(":memory:")
    conn.execute(
        "CREATE TABLE user_blueprints ("
        "id INTEGER PRIMARY KEY AUTOINCREMENT, hangar_id INTEGER, blueprint_type_id INTEGER, "
        "is_bpo INTEGER, me_level INTEGER, te_level INTEGER, runs INTEGER, quantity INTEGER, "
        "notes TEXT, cost_per_run REAL)"
    )
    conn.execute(
        "INSERT INTO user_blueprints (hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity, notes, cost_per_run) "
        "VALUES (1, 1001, 0, 10, 20, 10, 3, 'test', 500.0)"
    )
    conn.commit()
    res = consume_bpc_runs(conn, 1, 4)
    assert res["deleted"] is False
    assert res["new_quantity"] == 2
    assert res["new_runs"] == 10
    assert res["partial_runs"] == 6
    rows = conn.execute("SELECT quantity, runs FROM user_blueprints ORDER BY id").fetchall()
    assert rows == [(2, 10), (1, 6)]
    conn.close()


def test_wave3c_gantt_shared_source_mother_dependency():
    """W16: 跨组共享子项（source_mother_ids）推进所有引用母项的开始时间。"""
    from services.industry.plan_gantt import _apply_dependencies

    rows = [
        {"plan": {"id": 10, "group_number": 1, "sub_level": 0, "product_type_id": 100}, "start": 0.0, "duration": 2.0},
        {"plan": {"id": 20, "group_number": 2, "sub_level": 0, "product_type_id": 200}, "start": 0.0, "duration": 2.0},
        {
            "plan": {
                "id": 30,
                "group_number": 1,
                "sub_level": 1,
                "product_type_id": 300,
                "component_parent_type_id": 100,
                "source_mother_ids": "10,20",
            },
            "start": 0.0,
            "duration": 5.0,
        },
    ]
    _apply_dependencies(rows)
    assert rows[0]["start"] == 5.0
    assert rows[1]["start"] == 5.0
