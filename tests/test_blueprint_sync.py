"""蓝图同步纯逻辑测试 —— 属性归一 / 组内配对 / 目标张数调整。

覆盖「流程数变化不得删旧插新」「原图归一是不动点」「quantity>1 不整行误删」
这三条与数据丢失直接相关的契约。
"""

import pytest

from domain.blueprint_sync import normalize_clipboard_attr, plan_group_sync, target_units

pytestmark = pytest.mark.fast


def _row(row_id: int, runs: int = 1004, quantity: int = 1, notes: str = "") -> dict:
    return {"id": row_id, "runs": runs, "quantity": quantity, "notes": notes}


class TestNormalizeClipboardAttr:
    @pytest.mark.parametrize(
        ("text", "runs", "is_bpo", "out_runs"),
        [
            ("原图", -1, True, 0),
            ("原本", -1, True, 0),
            ("Original", -1, True, 0),
            ("Blueprint Original", -1, True, 0),
            ("", -1, True, 0),  # 判词失配时由负数兜底
            ("拷贝", 10, False, 10),
            ("Copy", 10, False, 10),
            ("", 10, False, 10),
            ("原图", 10, True, 0),  # 原图一律归 0（不变量：is_bpo=1 ⇒ runs=0）
        ],
    )
    def test_normalize(self, text, runs, is_bpo, out_runs):
        assert normalize_clipboard_attr(text, runs) == (is_bpo, out_runs)

    def test_negative_runs_never_leaks(self):
        """归一是 0 值不动点：同一份剪贴板再解析一次结果不变。"""
        assert normalize_clipboard_attr("原图", -1) == normalize_clipboard_attr("原图", 0) == (True, 0)


class TestPlanGroupSync:
    def test_same_runs_is_noop(self):
        """流程数未变 → 零操作（重复粘贴的幂等路径）。"""
        assert plan_group_sync([_row(1)], [1004]) == []

    def test_noop_ignores_row_order_differences_only(self):
        """同规格多行、流程数各异：按同值配对，不产生无谓改写。"""
        rows = [_row(10, runs=2996), _row(11, runs=1004)]
        assert plan_group_sync(rows, [1004, 2996]) == []

    def test_runs_change_updates_in_place_and_deletes_surplus(self):
        """现有 3 张 → 剪贴板 2 张：原地改写 2 行、删 1 行，保存 2 个 id。"""
        rows = [_row(1), _row(2), _row(3)]
        ops = plan_group_sync(rows, [996, 996])
        assert ops == [
            {"op": "update", "id": 1, "runs": 996, "quantity": 1},
            {"op": "update", "id": 2, "runs": 996, "quantity": 1},
            {"op": "delete", "id": 3},
        ]

    def test_quantity_block_keeps_id_and_quantity(self):
        """一行 quantity=3（拷贝产出的合并行）→ 剪贴板 3 张同值：单条 update，张数不变。"""
        ops = plan_group_sync([_row(1, quantity=3)], [996, 996, 996])
        assert ops == [{"op": "update", "id": 1, "runs": 996, "quantity": 3}]

    def test_quantity_reduced_does_not_delete_row(self):
        """容量用不完只缩减张数，绝不整行删除（回归：审计指出的 quantity 缺口）。"""
        ops = plan_group_sync([_row(1, quantity=3)], [996, 996])
        assert ops == [{"op": "update", "id": 1, "runs": 996, "quantity": 2}]

    def test_quantity_exhausted_then_inserts(self):
        ops = plan_group_sync([_row(1, quantity=3)], [996] * 5)
        assert ops == [
            {"op": "update", "id": 1, "runs": 996, "quantity": 3},
            {"op": "insert", "runs": 996},
            {"op": "insert", "runs": 996},
        ]

    def test_empty_clipboard_deletes_all(self):
        ops = plan_group_sync([_row(1), _row(2, quantity=3)], [])
        assert ops == [{"op": "delete", "id": 1}, {"op": "delete", "id": 2}]

    def test_empty_existing_inserts_all(self):
        assert plan_group_sync([], [1004, 1004]) == [
            {"op": "insert", "runs": 1004},
            {"op": "insert", "runs": 1004},
        ]

    def test_noted_row_survives_over_anonymous(self):
        """容量不足时保留带备注的行、删除无备注的行。"""
        rows = [_row(1, notes=""), _row(2, notes="主力图")]
        ops = plan_group_sync(rows, [1004])
        assert ops == [{"op": "delete", "id": 1}]

    def test_heterogeneous_runs_split_keeps_id_for_majority(self):
        """一行 quantity=2 被分到两个不同流程数：保 id 给多数份额，其余转新增。"""
        ops = plan_group_sync([_row(1, quantity=2)], [1004, 996])
        assert ops == [
            {"op": "update", "id": 1, "runs": 996, "quantity": 1},
            {"op": "insert", "runs": 1004},
        ]

    def test_incremental_target_never_deletes(self):
        """增量模式传入「现有 + 剪贴板」作为目标 → 不产生任何 delete。"""
        rows = [_row(1, runs=1004), _row(2, runs=2996)]
        ops = plan_group_sync(rows, [1004, 2996, 1004])
        assert ops == [{"op": "insert", "runs": 1004}]

    def test_result_is_deterministic(self):
        rows = [_row(3), _row(1, notes="n"), _row(2)]
        assert plan_group_sync(rows, [996, 996]) == plan_group_sync(list(reversed(rows)), [996, 996])


class TestTargetUnits:
    def test_truncates(self):
        assert target_units([1004, 996, 1004], 2) == [1004, 996]

    def test_pads_with_most_common(self):
        assert target_units([1004, 1004, 996], 5) == [1004, 1004, 996, 1004, 1004]

    def test_empty_pads_with_zero(self):
        assert target_units([], 3) == [0, 0, 0]

    def test_zero_target_clears(self):
        assert target_units([1004], 0) == []

    def test_negative_target_clamped(self):
        assert target_units([1004], -5) == []


def test_parse_blueprint_clipboard_industrial_window_format():
    """工业窗口 8 列 Tab 格式（后缀「蓝图*」、第 5 列为正整数数量）应正确反查并累加。"""
    import sqlite3

    from services.infra.ui_data_service import parse_blueprint_clipboard

    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE item (
            type_id INTEGER PRIMARY KEY,
            zh_name TEXT,
            en_name TEXT,
            zh_group_name TEXT,
            en_group_name TEXT
        );
        CREATE TABLE blueprint_products (
            blueprint_type_id INTEGER,
            product_type_id INTEGER,
            activity TEXT
        );
        INSERT INTO item VALUES
            (41516, '旗舰级弯曲护盾增强器 I', 'Capital Flex Shield Hardener I', '弯曲护盾增强器', 'Flex Shield Hardener'),
            (41662, '旗舰级弯曲护盾增强器蓝图 I', 'Capital Flex Shield Hardener I Blueprint', '弯曲护盾增强器蓝图', 'Flex Shield Hardener Blueprint'),
            (31366, '中型辅助电源路由器 II', 'Medium Ancillary Current Router II', '改装件核心', 'Rig Core'),
            (31367, '中型辅助电源路由器蓝图 II', 'Medium Ancillary Current Router II Blueprint', '改装件蓝图', 'Rig Blueprint');
        INSERT INTO blueprint_products VALUES
            (41662, 41516, 'manufacturing'),
            (31367, 31366, 'manufacturing');
        """
    )
    raw = "\n".join(
        [
            "旗舰级弯曲护盾增强器 I 蓝图*\t0\t0\t4\t1\t新加达里 II\tT1蓝图copy\t弯曲护盾增强器*",
            "中型辅助电源路由器 II 蓝图*\t0\t0\t2\t1\t新加达里 II\tT2蓝图copy\t改装件核心*",
            "旗舰级弯曲护盾增强器 I 蓝图*\t10\t20\t-1\t2\t新加达里 II\tT1蓝图orig\t弯曲护盾增强器*",
        ]
    )
    rows, filtered, unresolved = parse_blueprint_clipboard(raw, conn.cursor())
    assert filtered == 0
    assert unresolved == 0
    by_key = {(r["blueprint_type_id"], r["is_bpo"], r["me"], r["te"], r["runs"]): r["qty"] for r in rows}
    assert by_key == {
        (41662, False, 0, 0, 4): 1,
        (31367, False, 0, 0, 2): 1,
        (41662, True, 10, 20, 0): 2,
    }


def test_apply_blueprint_diff_protects_running_only_and_clears_pending():
    """全量覆盖仅拦截运行中/待下线产线绑定的蓝图，未运行(pending)绑定的蓝图正常删除并解绑。"""
    import sqlite3
    from contextlib import contextmanager

    from services.infra.ui_data_service import apply_blueprint_diff

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE user_blueprints (
            id INTEGER PRIMARY KEY,
            hangar_id INTEGER,
            blueprint_type_id INTEGER,
            is_bpo INTEGER,
            me_level INTEGER,
            te_level INTEGER,
            runs INTEGER,
            quantity INTEGER,
            notes TEXT DEFAULT '',
            cost_per_run REAL DEFAULT 0
        );
        CREATE TABLE production_plans (
            id INTEGER PRIMARY KEY,
            status TEXT,
            assigned_blueprint_id INTEGER
        );
        CREATE TABLE plan_blueprint_bindings (
            plan_id INTEGER,
            blueprint_id INTEGER
        );
        INSERT INTO user_blueprints (id, hangar_id, blueprint_type_id, is_bpo, me_level, te_level, runs, quantity)
        VALUES
            (1, 1, 787, 0, 10, 20, 5, 1),
            (2, 1, 787, 0, 10, 20, 5, 1),
            (3, 1, 787, 0, 10, 20, 5, 1);
        INSERT INTO production_plans (id, status, assigned_blueprint_id)
        VALUES
            (101, 'in_progress', 1),
            (102, 'pending', 2);
        INSERT INTO plan_blueprint_bindings (plan_id, blueprint_id)
        VALUES
            (101, 1),
            (102, 2);
        """
    )

    class _StubDb:
        @contextmanager
        def connect(self, *_args):
            yield conn

    diff_rows = [
        {
            "blueprint_type_id": 787,
            "is_bpo": False,
            "me": 10,
            "te": 20,
            "clip_runs": [],
            "existing_rows": [
                {"id": 1, "runs": 5, "quantity": 1, "notes": ""},
                {"id": 2, "runs": 5, "quantity": 1, "notes": ""},
                {"id": 3, "runs": 5, "quantity": 1, "notes": ""},
            ],
            "target_qty": 0,
        }
    ]
    added, removed, blocked = apply_blueprint_diff(diff_rows, hangar_id=1, mode="full", db=_StubDb())
    assert (added, removed, blocked) == (0, 2, 1)

    remaining_ids = [r[0] for r in conn.execute("SELECT id FROM user_blueprints ORDER BY id").fetchall()]
    assert remaining_ids == [1]

    bindings = [tuple(r) for r in conn.execute("SELECT plan_id, blueprint_id FROM plan_blueprint_bindings").fetchall()]
    assert bindings == [(101, 1)]

    plan_rows = {r[0]: r[1] for r in conn.execute("SELECT id, assigned_blueprint_id FROM production_plans").fetchall()}
    assert plan_rows == {101: 1, 102: None}


def test_decryptor_bpc_runs_exceeding_max_production_limit_not_truncated(monkeypatch):
    """已有解密器 BPC 流程数大于 max_production_limit 时（如 19 > 10），不得截断为 10 而误报缺流程。"""
    import sqlite3
    from contextlib import contextmanager

    from services.industry import bp_flow_planner, industry_dialog_queries, plan_execution

    bp_ids = list(range(1, 8))
    user_conn = sqlite3.connect(":memory:")
    user_conn.execute(
        "CREATE TABLE user_blueprints (id INTEGER PRIMARY KEY, is_bpo INTEGER, quantity INTEGER, runs INTEGER)"
    )
    user_conn.executemany("INSERT INTO user_blueprints VALUES (?, 0, 1, 19)", [(i,) for i in bp_ids])

    bp_conn = sqlite3.connect(":memory:")
    bp_conn.execute(
        "CREATE TABLE blueprint_activities (blueprint_type_id INTEGER, activity TEXT, max_production_limit INTEGER)"
    )
    bp_conn.execute("INSERT INTO blueprint_activities VALUES (12566, 'manufacturing', 10)")

    class _StubDb:
        @contextmanager
        def connect(self, name, *_args):
            yield bp_conn if name == "bp" else user_conn

    monkeypatch.setattr(
        industry_dialog_queries,
        "get_blueprint_picker_data",
        lambda _db, _plan: {
            "type_id": 12566,
            "is_blueprint": True,
            "options": [{"id": i, "is_bpo": False, "me_level": 0, "te_level": 6, "available_runs": 19} for i in bp_ids],
        },
    )
    monkeypatch.setattr(plan_execution, "get_occupied_blueprint_ids", lambda _db, exclude_plan_id=None: set())

    plan = {"id": 613, "product_type_id": 12565, "activity": "manufacturing"}
    alloc = bp_flow_planner.plan_blueprint_flow_allocation(
        _StubDb(),
        plan,
        total_runs=133,
        unit_sec=2800.0,
        target_hours=24.0,
        strategy="slot_saver",
        ignore_tiny_scraps=True,
    )
    assert alloc["bound_runs"] == 133
    assert alloc["missing_runs"] == 0
    assert alloc["parallels"] == 7
    assert alloc["runs"] == 19

    new_p, max_line_runs, runs_by_bp = bp_flow_planner.allocate_runs_across_selected_blueprints(
        _StubDb(), plan, bp_ids, total_runs=133
    )
    assert new_p == 7
    assert max_line_runs == 19
    assert runs_by_bp == dict.fromkeys(bp_ids, 19)


def test_normalize_blueprint_zh_name_game_searchable():
    """旧顺序蓝图中文名转为游戏内可搜索格式，不误改非蓝图或普通蓝图。"""
    from services.infra.name_resolver import normalize_blueprint_zh_name

    assert normalize_blueprint_zh_name("跃迁扰频器蓝图 I") == "跃迁扰频器 I 蓝图"
    assert normalize_blueprint_zh_name("双联650mm频射加农炮蓝图 I") == "双联650mm频射加农炮 I 蓝图"
    assert normalize_blueprint_zh_name("爆燃蓝图 S") == "爆燃 S 蓝图"
    assert normalize_blueprint_zh_name("屹立中型蓝图拷贝优化蓝图 II") == "屹立中型蓝图拷贝优化 II 蓝图"
    assert normalize_blueprint_zh_name("屹立大型蓝图拷贝优化 I") == "屹立大型蓝图拷贝优化 I"
    assert normalize_blueprint_zh_name("量子微处理器蓝图") == "量子微处理器蓝图"


def test_procurement_buy_order_net_save_threshold(monkeypatch):
    """智能分级下扣中介费净省不足率或金额的买单自动转拖卖单，达标的保留为挂买单。"""
    from api.routes import industry as industry_route
    from services.industry import industry_dialog_queries, procurement_service
    from services.infra import user_settings

    monkeypatch.setattr(user_settings, "get_buy_order_broker_pct", lambda hub="Jita": 2.0)
    monkeypatch.setattr(user_settings, "get_min_buy_net_save_pct", lambda: 2.0)
    monkeypatch.setattr(user_settings, "get_min_buy_net_save_isk", lambda: 5_000_000.0)
    monkeypatch.setattr(procurement_service, "load_procurement_context", lambda: ([], 1, "test"))
    monkeypatch.setattr(
        procurement_service,
        "compute_procurement_state",
        lambda *_args, **_kwargs: (
            [
                {
                    "type_id": 1,
                    "name": "低差价矿物",
                    "order_type": "buy",
                    "is_override": False,
                    "to_buy": 1000,
                    "buy_price": 99_000.0,
                    "sell_price": 100_000.0,
                    "price": 99_000.0,
                    "total": 99_000_000.0,
                },
                {
                    "type_id": 2,
                    "name": "小金额高差价料",
                    "order_type": "buy",
                    "is_override": False,
                    "to_buy": 100,
                    "buy_price": 9_000.0,
                    "sell_price": 10_000.0,
                    "price": 9_000.0,
                    "total": 900_000.0,
                },
                {
                    "type_id": 3,
                    "name": "高差价大宗料",
                    "order_type": "buy",
                    "is_override": False,
                    "to_buy": 1000,
                    "buy_price": 90_000.0,
                    "sell_price": 100_000.0,
                    "price": 90_000.0,
                    "total": 90_000_000.0,
                },
            ],
            "",
        ),
    )
    monkeypatch.setattr(industry_dialog_queries, "get_blueprint_requirements", lambda _db: {"needed": {}, "bp_inv": {}})

    res = industry_route.get_procurement(hub="Jita", price_type="tiered")
    assert [r["type_id"] for r in res["buy_order_items"]] == [3]
    assert {r["type_id"] for r in res["sell_order_items"]} == {1, 2}
