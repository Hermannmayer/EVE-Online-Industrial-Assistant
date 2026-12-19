"""工业计划辅助逻辑测试 — 类别推导、倒计时列、甘特图排期、活动契约、研究收益与精炼价值。"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest
from PySide6.QtCore import Qt

from domain.research_value import best_target, me_saving, research_steps
from services import plan_job_kinds as pk
from services.char_capacity import (
    CAPACITY_LINE_MANUFACTURING,
    CAPACITY_LINE_RESEARCH,
    capacity_line_for_category,
)
from services.plan_category import (
    CATEGORY_COPYING,
    CATEGORY_INVENTION,
    CATEGORY_MANUFACTURING,
    CATEGORY_RESEARCH,
    category_for_activity,
    category_symbol,
    load_category_map,
)
from services.plan_gantt import (
    AXIS_GRANULARITY,
    axis_start_ms,
    build_rows,
    end_time_text,
    max_hours,
)
from services.refining_service import RefiningService
from services.research_plans import invention_base_runs, resolve_invention_source
from ui_qml.models.industry_models import PlanTableModel

_COL_TIME = 11
_COL_BLUEPRINT = 10

_KNOWN_ACTIVITIES = (
    "manufacturing",
    "copying",
    "invention",
    "researching_material_efficiency",
    "researching_time_efficiency",
    "reaction",
)


# ── 辅助函数与替身 ──


def _build_ref(db_manager):
    with db_manager.connect("ref") as conn:
        conn.execute("CREATE TABLE blueprint_activities (blueprint_type_id INTEGER, activity TEXT, time INTEGER)")
        conn.execute("INSERT INTO blueprint_activities VALUES (3001,'manufacturing',3600)")
        conn.execute("INSERT INTO blueprint_activities VALUES (3001,'copying',4800)")
        conn.execute("INSERT INTO blueprint_activities VALUES (3002,'manufacturing',3600)")
        conn.execute("INSERT INTO blueprint_activities VALUES (3002,'reaction',1800)")
        conn.execute("INSERT INTO blueprint_activities VALUES (3003,'manufacturing',7200)")
        conn.execute(
            "CREATE TABLE blueprint_products (blueprint_type_id INTEGER, activity TEXT, "
            "product_type_id INTEGER, quantity INTEGER, probability REAL)"
        )
        conn.execute("INSERT INTO blueprint_products VALUES (3001,'manufacturing',2001,1,NULL)")
        conn.execute("INSERT INTO blueprint_products VALUES (3002,'manufacturing',2002,1,NULL)")
        conn.execute("INSERT INTO blueprint_products VALUES (3003,'manufacturing',2003,1,NULL)")
        conn.execute("INSERT INTO blueprint_products VALUES (3004,'invention',3001,1,0.3)")
    return db_manager


def _countdown_plan(**overrides) -> dict:
    data = {
        "id": 1,
        "product_type_id": 2001,
        "product_name": "渡鸦级",
        "status": "pending",
        "runs": 1,
        "parallels": 1,
        "me_level": 0,
        "te_level": 0,
        "calculated_time": 7200,
        "started_at": None,
        "has_image": False,
        "assigned_blueprint_id": None,
    }
    data.update(overrides)
    return data


def _started(seconds_ago: int) -> str:
    return (datetime.now(UTC) - timedelta(seconds=seconds_ago)).strftime("%Y-%m-%d %H:%M:%S")


def _gantt_plan(
    plan_id: int,
    *,
    name: str = "部件",
    tid: int = 2001,
    group: int = 0,
    level: int = 0,
    hours: float = 2,
    parent_tid: int | None = None,
    status: str = "pending",
    started_at: str | None = None,
) -> dict:
    return {
        "id": plan_id,
        "product_type_id": tid,
        "product_name": name,
        "group_number": group,
        "sub_level": level,
        "calculated_time": hours * 3600,
        "runs": 1,
        "parallels": 1,
        "status": status,
        "started_at": started_at,
        "component_parent_type_id": parent_tid,
    }


def _starts(plans: list[dict]) -> dict[str, float]:
    return {r["name"]: r["start"] for r in build_rows(plans)}


def _research_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE blueprint_products (
            blueprint_type_id INTEGER, activity TEXT, product_type_id INTEGER,
            probability REAL, quantity INTEGER
        );
        CREATE TABLE blueprint_activities (
            blueprint_type_id INTEGER, activity TEXT, time INTEGER, max_production_limit INTEGER
        );
        CREATE TABLE item (type_id INTEGER PRIMARY KEY, zh_name TEXT, en_name TEXT);
        INSERT INTO blueprint_products VALUES (821, 'invention', 2890, 0.34, 10);
        INSERT INTO blueprint_products VALUES (821, 'invention', 2891, 0.30, 10);
        INSERT INTO blueprint_activities VALUES (821, 'invention', 63900, 30);
        INSERT INTO blueprint_activities VALUES (821, 'copying', 4800, 200);
        INSERT INTO item VALUES (821, '200mm自动加农炮蓝图 I', '200mm AutoCannon Blueprint I');
        INSERT INTO item VALUES (2890, '200mm自动加农炮蓝图 II', '200mm AutoCannon Blueprint II');
        INSERT INTO item VALUES (2891, '另一张 T2 蓝图', 'Another T2 Blueprint');
        """
    )
    return conn


class _RefiningFakeDB:
    """最小 DatabaseManager 替身：connect("ref") 返回内存连接（含 reprocessing_materials）"""

    def __init__(self):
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
                (12195, "凡晶石处理技术", "Veldspar Processing", 0.0, 16, "Resource Processing"),
                (74533, "杜希石", "Ducinium", 0.1, 25, "Ducinium"),
            ],
        )
        self._conn.commit()

    def connect(self, *_names):
        return self._conn


class _RefiningFakePricing:
    """价格替身：固定返回"""

    def __init__(self, prices: dict[int, float]):
        self._prices = prices

    def get_price(self, type_id: int, *_args, **_kwargs) -> float | None:
        return self._prices.get(type_id)


def _make_refining_service():
    db = _RefiningFakeDB()
    db._conn.executemany(
        "INSERT INTO reprocessing_materials (type_id, material_type_id, quantity) VALUES (?, ?, ?)",
        [(1230, 34, 100.0)],
    )
    db._conn.commit()
    return RefiningService(db, pricing_service=_RefiningFakePricing({34: 5.0, 1230: 100.0}))


# ════════════════════════════════════════════════════════════════
#  1. 计划类别推导（services/plan_category.py）
# ════════════════════════════════════════════════════════════════


class TestLoadCategoryMap:
    def test_reaction(self, db_manager):
        _build_ref(db_manager)
        with db_manager.connect("ref") as conn:
            assert load_category_map(conn, [3002]) == {3002: "reaction"}

    def test_invention_t2(self, db_manager):
        _build_ref(db_manager)
        with db_manager.connect("ref") as conn:
            assert load_category_map(conn, [3001]) == {3001: "invention"}

    def test_copying(self, db_manager):
        _build_ref(db_manager)
        with db_manager.connect("ref") as conn:
            conn.execute("INSERT INTO blueprint_activities VALUES (3005,'copying',4800)")
            assert load_category_map(conn, [3005]) == {3005: "copying"}

    def test_manufacturable_blueprint_is_not_copying(self, db_manager):
        _build_ref(db_manager)
        with db_manager.connect("ref") as conn:
            conn.execute("INSERT INTO blueprint_activities VALUES (3006,'manufacturing',3600)")
            conn.execute("INSERT INTO blueprint_activities VALUES (3006,'copying',4800)")
            assert load_category_map(conn, [3006]) == {3006: "manufacturing"}

    def test_manufacturing_default(self, db_manager):
        _build_ref(db_manager)
        with db_manager.connect("ref") as conn:
            assert load_category_map(conn, [3003]) == {3003: "manufacturing"}

    def test_priority_reaction_over_invention(self, db_manager):
        _build_ref(db_manager)
        with db_manager.connect("ref") as conn:
            conn.execute("INSERT INTO blueprint_products VALUES (3005,'invention',3002,1,0.5)")
            assert load_category_map(conn, [3002]) == {3002: "reaction"}


class TestSymbolsAndColors:
    def test_symbols(self):
        assert category_symbol("manufacturing") == "⚙"
        assert category_symbol("copying") == "📋"
        assert category_symbol("invention") == "💡"
        assert category_symbol("reaction") == "⚗"


class TestQmlCategoryIcons:
    def test_category_column_width_fits_header(self):
        from ui_qml.models.plan_table_constants import COL_CATEGORY, FIXED_WIDTHS

        assert FIXED_WIDTHS[COL_CATEGORY] >= 38

    @pytest.mark.ui
    def test_category_icons_available(self, qapp):
        from ui_qml.models.plan_qml_model import PlanQmlModel

        for cat in ("manufacturing", "copying", "invention", "reaction"):
            model = PlanQmlModel([{"category": cat, "product_name": "x"}])
            url = model.data(model.index(0, 1), Qt.ItemDataRole.UserRole + 4)
            assert url.startswith("image://phosphor/"), f"{cat} 应有图标，实得 {url!r}"

    @pytest.mark.ui
    def test_category_icon_unknown_is_empty(self, qapp):
        from ui_qml.models.plan_qml_model import PlanQmlModel

        model = PlanQmlModel([{"category": "not_a_category", "product_name": "x"}])
        assert model.data(model.index(0, 1), Qt.ItemDataRole.UserRole + 4) == ""

    @pytest.mark.ui
    def test_level_icon_available(self, qapp):
        from ui_qml.models.plan_qml_model import PlanQmlModel

        model = PlanQmlModel([{"product_name": "x", "child_level": 1}])
        url = model.data(model.index(0, 3), Qt.ItemDataRole.UserRole + 4)
        assert "caret-right" in url


# ════════════════════════════════════════════════════════════════
#  2. 倒计时与蓝图列渲染（PlanTableModel）
# ════════════════════════════════════════════════════════════════


@pytest.mark.ui
class TestTimeColumn:
    def test_pending_shows_total_duration(self):
        m = PlanTableModel([_countdown_plan(status="pending", calculated_time=7200)])
        assert m.data(m.index(0, _COL_TIME), Qt.ItemDataRole.DisplayRole) == "2h0m"

    def test_in_progress_shows_countdown(self, qapp):
        m = PlanTableModel([_countdown_plan(status="in_progress", started_at=_started(3600), calculated_time=7200)])
        text = m.data(m.index(0, _COL_TIME), Qt.ItemDataRole.DisplayRole)
        assert text.startswith("剩余 ")

    def test_in_progress_overdue_shows_expired(self, qapp):
        m = PlanTableModel([_countdown_plan(status="in_progress", started_at=_started(10000), calculated_time=7200)])
        assert m.data(m.index(0, _COL_TIME), Qt.ItemDataRole.DisplayRole) == "已超时"

    def test_ready_shows_offline(self):
        m = PlanTableModel([_countdown_plan(status="ready")])
        assert m.data(m.index(0, _COL_TIME), Qt.ItemDataRole.DisplayRole) == "待下线"

    def test_completed_shows_done(self):
        m = PlanTableModel([_countdown_plan(status="completed")])
        assert m.data(m.index(0, _COL_TIME), Qt.ItemDataRole.DisplayRole) == "已完成"


@pytest.mark.ui
class TestBlueprintColumn:
    def test_shows_has_image(self):
        m = PlanTableModel([_countdown_plan(has_image=True)])
        assert "[有图]" in m.data(m.index(0, _COL_BLUEPRINT), Qt.ItemDataRole.DisplayRole)

    def test_shows_no_image(self):
        m = PlanTableModel([_countdown_plan(has_image=False)])
        assert "[没图]" in m.data(m.index(0, _COL_BLUEPRINT), Qt.ItemDataRole.DisplayRole)

    def test_bound_blueprint_marker(self):
        m = PlanTableModel([_countdown_plan(has_image=True, assigned_blueprint_id=5)])
        assert m.data(m.index(0, _COL_BLUEPRINT), Qt.ItemDataRole.DisplayRole).endswith("[有图] ✔1/1")

    def test_short_blueprint_marker(self):
        m = PlanTableModel([_countdown_plan(has_image=True, need_blueprints=3)])
        assert m.data(m.index(0, _COL_BLUEPRINT), Qt.ItemDataRole.DisplayRole).endswith("[有图] 差3张")

    def test_stacked_row_counts_as_capacity(self):
        m = PlanTableModel(
            [_countdown_plan(has_image=True, bound_blueprint_ids=[5], bound_capacity=3, need_blueprints=3)]
        )
        assert m.data(m.index(0, _COL_BLUEPRINT), Qt.ItemDataRole.DisplayRole).endswith("[有图] ✔3/3")


@pytest.mark.ui
class TestTick:
    def test_tick_flips_expired_to_ready(self, qapp):
        p = _countdown_plan(id=7, status="in_progress", started_at=_started(10000), calculated_time=7200)
        m = PlanTableModel([p])
        assert m.tick() == [7]
        assert p["status"] == "ready"

    def test_tick_keeps_not_expired(self, qapp):
        p = _countdown_plan(id=8, status="in_progress", started_at=_started(-3600), calculated_time=7200)
        m = PlanTableModel([p])
        assert m.tick() == []
        assert p["status"] == "in_progress"

    def test_tick_ignores_pending(self, qapp):
        p = _countdown_plan(id=9, status="pending")
        m = PlanTableModel([p])
        assert m.tick() == []
        assert p["status"] == "pending"

    def test_tick_emits_data_changed(self, qapp):
        p = _countdown_plan(id=10, status="in_progress", started_at=_started(-3600), calculated_time=7200)
        m = PlanTableModel([p])
        spy = Mock()
        m.dataChanged.connect(spy)
        m.tick()
        assert spy.called


# ════════════════════════════════════════════════════════════════
#  3. 甘特图排期（services/plan_gantt.py）
# ════════════════════════════════════════════════════════════════


@pytest.mark.fast
class TestGanttScheduling:
    def test_children_run_first_mother_after(self):
        mother = _gantt_plan(1, name="母项", tid=2001, group=7, hours=4)
        c1 = _gantt_plan(2, name="子项A", tid=3001, group=7, level=1, hours=3, parent_tid=2001)
        c2 = _gantt_plan(3, name="子项B", tid=3002, group=7, level=1, hours=5, parent_tid=2001)

        starts = _starts([mother, c1, c2])
        assert starts["子项A"] == 0
        assert starts["子项B"] == 0
        assert starts["母项"] == 5

    def test_standalone_plans_start_at_zero(self):
        rows = build_rows(
            [_gantt_plan(1, name="独立A", tid=2001, hours=3), _gantt_plan(2, name="独立B", tid=2002, hours=9)]
        )
        assert [r["start"] for r in rows] == [0, 0]

    def test_groups_do_not_chain(self):
        m1 = _gantt_plan(1, name="母项1", tid=2001, group=7, hours=1)
        c1 = _gantt_plan(2, name="子1", tid=3001, group=7, level=1, hours=8, parent_tid=2001)
        m2 = _gantt_plan(3, name="母项2", tid=4001, group=8, hours=1)
        c2 = _gantt_plan(4, name="子2", tid=5001, group=8, level=1, hours=2, parent_tid=4001)

        starts = _starts([m1, c1, m2, c2])
        assert starts["母项1"] == 8
        assert starts["母项2"] == 2

    def test_multi_level_bom_pushes_layer_by_layer(self):
        mother = _gantt_plan(1, name="母项", tid=2001, group=7, hours=1)
        mid = _gantt_plan(2, name="中间件", tid=3001, group=7, level=1, hours=2, parent_tid=2001)
        leaf = _gantt_plan(3, name="原料件", tid=4001, group=7, level=2, hours=6, parent_tid=3001)

        starts = _starts([mother, mid, leaf])
        assert starts["原料件"] == 0
        assert starts["中间件"] == 6
        assert starts["母项"] == 8

    def test_row_order_is_tree_order(self):
        mother = _gantt_plan(1, name="母项", tid=2001, group=7)
        child = _gantt_plan(2, name="子项", tid=3001, group=7, level=1, parent_tid=2001)
        standalone = _gantt_plan(9, name="独立", tid=9001)

        rows = build_rows([standalone, child, mother])
        assert [r["name"] for r in rows] == ["母项", "子项", "独立"]

    def test_synthetic_root_not_drawn(self):
        shared = _gantt_plan(2, name="共享件", tid=3001, group=7, level=1, parent_tid=2001)
        shared["source_mother_ids"] = "1,3"

        rows = build_rows([shared])
        assert [r["name"] for r in rows] == ["共享件"]

    def test_max_hours_covers_rightmost_bar(self):
        mother = _gantt_plan(1, name="母项", tid=2001, group=7, hours=4)
        child = _gantt_plan(2, name="子项", tid=3001, group=7, level=1, hours=30, parent_tid=2001)

        rows = build_rows([mother, child])
        assert max_hours(rows) >= 34
        assert max_hours(rows) % 12 == 0

    def test_missing_calculated_time_falls_back_to_run_estimate(self):
        plan = _gantt_plan(1, name="无时长", tid=2001, hours=0)
        plan["runs"] = 3
        plan["parallels"] = 2
        rows = build_rows([plan])
        assert rows[0]["duration"] == 12.0


@pytest.mark.fast
class TestGanttEndTime:
    def test_pending_plan_end_is_now_plus_offset(self):
        now = datetime(2026, 9, 14, 12, 0, tzinfo=UTC)
        plan = _gantt_plan(1)

        text = end_time_text(plan, 5, now)

        expected = (now.astimezone().replace(tzinfo=None) + timedelta(hours=5)).strftime("%m-%d %H:%M")
        assert text == expected

    def test_running_plan_uses_real_eta_ignoring_offset(self):
        now = datetime(2026, 9, 14, 12, 0, tzinfo=UTC)
        started = (now - timedelta(hours=2)).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")
        plan = _gantt_plan(1, status="in_progress", started_at=started, hours=5)

        text = end_time_text(plan, 999, now)

        assert text == (now + timedelta(hours=3)).astimezone().strftime("%m-%d %H:%M")

    def test_running_without_started_at_falls_back(self):
        now = datetime(2026, 9, 14, 12, 0, tzinfo=UTC)
        plan = _gantt_plan(1, status="in_progress", started_at=None)

        text = end_time_text(plan, 2, now)

        assert text == (now.astimezone().replace(tzinfo=None) + timedelta(hours=2)).strftime("%m-%d %H:%M")


@pytest.mark.fast
class TestGanttAxisFollowsTheClock:
    def test_finished_plans_do_not_take_horizontal_space(self):
        plans = [_gantt_plan(1, name="做完的", hours=5, status="completed"), _gantt_plan(2, name="待做的", hours=3)]
        assert [r["name"] for r in build_rows(plans)] == ["待做的"]

    def test_running_plan_draws_only_the_remaining_time(self):
        started = (datetime.now(UTC) - timedelta(hours=4)).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")
        rows = build_rows([_gantt_plan(1, name="在产", hours=6, status="in_progress", started_at=started)])

        assert len(rows) == 1
        assert 1.5 < rows[0]["duration"] < 2.5, rows[0]["duration"]

    def test_axis_is_rounded_to_whole_days(self):
        assert AXIS_GRANULARITY == 24, "日期刻度必须按整天取整"
        rounded = max_hours(build_rows([_gantt_plan(1, hours=30)]))
        assert rounded == 48, rounded
        assert rounded % 24 == 0

    def test_axis_start_is_an_absolute_instant(self):
        fixed = datetime(2026, 9, 28, 12, 0, tzinfo=UTC)
        assert axis_start_ms(fixed) == pytest.approx(fixed.timestamp() * 1000.0)


# ════════════════════════════════════════════════════════════════
#  4. 活动契约（services/plan_job_kinds.py）
# ════════════════════════════════════════════════════════════════


class TestNormalize:
    def test_known_activities_pass_through(self):
        for act in _KNOWN_ACTIVITIES:
            assert pk.normalize(act) == act, act

    def test_unknown_falls_back_to_manufacturing(self):
        for raw in (None, "", "   ", "unknown_activity", "COPYING"):
            assert pk.normalize(raw) == "manufacturing", raw


class TestInputBlueprintRule:
    def test_rule_table(self):
        expected = {
            "manufacturing": pk.RULE_BPO_OR_BPC,
            "reaction": pk.RULE_BPO_OR_BPC,
            "copying": pk.RULE_BPO_ONLY,
            "researching_material_efficiency": pk.RULE_BPO_ONLY,
            "researching_time_efficiency": pk.RULE_BPO_ONLY,
            "invention": pk.RULE_BPC_RUNS,
        }
        for act, rule in expected.items():
            assert pk.input_blueprint_rule(act) == rule, act
            assert pk.accepts_bpo(act) == (rule != pk.RULE_BPC_RUNS), act
            assert pk.accepts_bpc(act) == (rule != pk.RULE_BPO_ONLY), act
        assert pk.input_blueprint_rule("bogus") == pk.RULE_BPO_OR_BPC


class TestOutputKind:
    def test_output_kind_table(self):
        expected = {
            "manufacturing": pk.OUTPUT_ITEM,
            "reaction": pk.OUTPUT_ITEM,
            "copying": pk.OUTPUT_BPC,
            "invention": pk.OUTPUT_BPC,
            "researching_material_efficiency": pk.OUTPUT_IMPROVED_BPO,
            "researching_time_efficiency": pk.OUTPUT_IMPROVED_BPO,
        }
        for act, kind in expected.items():
            assert pk.output_kind(act) == kind, act
            assert pk.product_is_blueprint(act) == (kind != pk.OUTPUT_ITEM), act


class TestIsScience:
    def test_science_classification(self):
        for act in ("copying", "invention", "researching_material_efficiency"):
            assert pk.is_science(act), act
        for act in ("manufacturing", "reaction", None, "", "bogus"):
            assert not pk.is_science(act), act


class TestHints:
    def test_manufacturing_hint_keeps_legacy_wording(self):
        assert pk.input_blueprint_hint("manufacturing") == "无可用蓝图"


class TestMaterialActivity:
    def test_research_uses_short_name_in_materials_table(self):
        assert pk.material_activity("researching_material_efficiency") == "research_material"
        assert pk.material_activity("researching_time_efficiency") == "research_time"
        assert pk.material_activity("manufacturing") == "manufacturing"


class TestCategoryMapping:
    def test_activity_maps_to_category(self):
        expected = {
            "manufacturing": CATEGORY_MANUFACTURING,
            "copying": CATEGORY_COPYING,
            "invention": CATEGORY_INVENTION,
            "researching_material_efficiency": CATEGORY_RESEARCH,
            "researching_time_efficiency": CATEGORY_RESEARCH,
        }
        for act, cat in expected.items():
            assert category_for_activity(act) == cat, act
        assert category_for_activity(None) == CATEGORY_MANUFACTURING
        assert category_for_activity("bogus") == CATEGORY_MANUFACTURING


class TestCapacityLine:
    def test_research_activities_occupy_research_line(self):
        for act in ("copying", "invention", "researching_material_efficiency", "researching_time_efficiency"):
            assert capacity_line_for_category(category_for_activity(act)) == CAPACITY_LINE_RESEARCH, act
        assert capacity_line_for_category(category_for_activity("manufacturing")) == CAPACITY_LINE_MANUFACTURING


# ════════════════════════════════════════════════════════════════
#  5. 研究计划与边际收益（research_plans / research_value）
# ════════════════════════════════════════════════════════════════


class TestResearchPlans:
    def test_invention_base_runs_reads_sde_quantity(self):
        assert invention_base_runs(_research_conn(), 2890, 821) == 10

    def test_invention_base_runs_falls_back_to_ten_when_missing(self):
        assert invention_base_runs(_research_conn(), 999999, 821) == 10

    def test_resolve_invention_source_returns_t1_and_all_outcomes(self):
        src = resolve_invention_source(_research_conn(), 2890)
        assert src is not None
        assert src["t1_blueprint_type_id"] == 821
        assert src["t1_name"] == "200mm自动加农炮蓝图 I"
        assert src["t1_copy_limit"] == 200
        assert [o["blueprint_type_id"] for o in src["outcomes"]] == [2890, 2891]
        assert src["outcomes"][0]["base_probability"] == 0.34

    def test_resolve_invention_source_none_for_non_invention_product(self):
        assert resolve_invention_source(_research_conn(), 821) is None


@pytest.mark.fast
class TestResearchValue:
    @pytest.mark.parametrize(
        ("from_me", "to_me", "expected"),
        [(0, 10, 10), (0, 0, 0), (10, 0, 0), (5, 10, 5)],
    )
    def test_me_saving_never_negative(self, from_me: int, to_me: int, expected: int) -> None:
        assert me_saving(100, from_me, to_me) == expected

    def test_research_steps_saving_drops_with_level(self) -> None:
        steps = research_steps(base_qty=1000, unit_price=10.0, hours_per_level=1.0)
        savings = [step.saved_qty for step in steps]
        assert savings[0] >= savings[-1]
        assert sum(savings) == me_saving(1000, 0, 10)

    def test_research_steps_empty_when_base_qty_invalid(self) -> None:
        assert research_steps(base_qty=0, unit_price=10.0, hours_per_level=1.0) == ()
        assert research_steps(base_qty=-1, unit_price=10.0, hours_per_level=1.0) == ()

    def test_research_steps_empty_when_range_inverted(self) -> None:
        assert research_steps(base_qty=100, unit_price=10.0, hours_per_level=1.0, from_level=8, to_level=3) == ()

    def test_research_steps_without_price_reports_none(self) -> None:
        steps = research_steps(base_qty=100, unit_price=None, hours_per_level=1.0)
        assert steps
        assert all(step.saved_isk is None for step in steps)
        assert all(step.isk_per_hour is None for step in steps)

    def test_research_steps_without_hours_reports_none(self) -> None:
        steps = research_steps(base_qty=100, unit_price=10.0, hours_per_level=0)
        assert all(step.isk_per_hour is None for step in steps)

    def test_best_target_returns_none_when_below_threshold(self) -> None:
        steps = research_steps(base_qty=10, unit_price=1.0, hours_per_level=100.0)
        assert best_target(steps, threshold=1_000_000.0) is None

    def test_best_target_is_last_level_meeting_threshold(self) -> None:
        steps = research_steps(base_qty=10_000, unit_price=1_000.0, hours_per_level=1.0)
        assert best_target(steps, threshold=0.0) == steps[-1].level
        assert best_target(steps, threshold=float("inf")) is None

    def test_best_target_empty_sequence_is_none(self) -> None:
        assert best_target([], threshold=0.0) is None


# ════════════════════════════════════════════════════════════════
#  6. 精炼价值计算（services/refining_service.py）
# ════════════════════════════════════════════════════════════════


@pytest.mark.fast
class TestRefiningService:
    def test_calc_value_full_chain(self):
        svc = _make_refining_service()
        result = svc.calc_value(1230, quantity=10, skills={"提炼学概论": 5, "提炼效率理论": 5})

        assert result["output"], "应查询到 reprocessing_materials 材料"
        assert result["output"][0]["type_id"] == 34
        assert result["output"][0]["name"] == "三钛合金"
        assert result["output"][0]["price"] == 5.0

        yield_rate = result["yield_rate"]
        expected_qty = round(100.0 * yield_rate * 10, 2)
        assert result["output"][0]["qty"] == int(expected_qty)
        assert result["total_value"] == round(int(expected_qty) * 5.0, 2)
        assert result["input_value"] == 1000.0
        assert result["margin_pct"] == round((result["total_value"] - 1000.0) / 1000.0 * 100, 2)

    def test_uses_reprocessing_materials_table(self):
        svc = _make_refining_service()
        result = svc.calc_value(1230)
        assert result["output"], "reprocessing_materials 中存在材料但返回空"

    def test_no_materials_returns_empty(self):
        db = _RefiningFakeDB()
        svc = RefiningService(db, pricing_service=_RefiningFakePricing({34: 5.0, 1230: 100.0}))
        result = svc.calc_value(1230)
        assert result["output"] == []
        assert result["total_value"] == 0
        assert result["profit"] == 0

    def test_yield_rate_and_ore_skill(self):
        db = _RefiningFakeDB()
        svc = RefiningService(db, pricing_service=_RefiningFakePricing({34: 1.0, 1230: 1.0}))
        result = svc.calc_value(1230, ore_skill=5)
        assert result["yield_rate"] == pytest.approx(0.5 * 1.10, abs=1e-4)
        assert result["yield_rate"] <= 0.85


@pytest.mark.fast
class TestOreSkillInfo:
    def test_ore_maps_to_its_group_processing_skill(self):
        svc = RefiningService(_RefiningFakeDB(), pricing_service=_RefiningFakePricing({}))
        assert svc.ore_skill_info(1230) == (True, "凡晶石处理技术")

    def test_non_ore_has_no_specialization(self):
        svc = RefiningService(_RefiningFakeDB(), pricing_service=_RefiningFakePricing({}))
        assert svc.ore_skill_info(34) == (False, "")

    def test_unmapped_ore_is_still_an_ore(self):
        svc = RefiningService(_RefiningFakeDB(), pricing_service=_RefiningFakePricing({}))
        assert svc.ore_skill_info(74533) == (True, "")
