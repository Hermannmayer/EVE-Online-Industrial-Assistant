"""导入纯函数测试 — services/inventory_import.py

覆盖:
  - compute_row_delta: 增量/全量 四象限（有库存/无库存/归零/负 delta）
  - compute_import_diff: 增/减/成本变化/无变化过滤
  - split_clipboard_lines: Tab/空格分隔、星号、千分位、体积字段、表头跳过
"""

import pytest

from services.storage.inventory_import import (
    compute_import_diff,
    compute_missing_in_hangar,
    compute_row_delta,
    merge_same_type_rows,
    split_clipboard_lines,
)

pytestmark = pytest.mark.fast

# ════════════════════════════════════════════════════════════════
#  compute_row_delta
# ════════════════════════════════════════════════════════════════


class TestComputeRowDelta:
    def test_incremental_with_stock(self):
        """增量模式：delta=qty，final=current+qty"""
        assert compute_row_delta("incremental", 100, 50) == (100, 150)

    def test_incremental_no_stock(self):
        """增量模式：机库无该物品"""
        assert compute_row_delta("incremental", 100, 0) == (100, 100)

    def test_full_with_stock(self):
        """全量模式：final=qty，delta=qty-current"""
        assert compute_row_delta("full", 100, 50) == (50, 100)

    def test_full_no_stock(self):
        """全量模式：机库无该物品"""
        assert compute_row_delta("full", 100, 0) == (100, 100)

    def test_full_zero_target_removes(self):
        """全量归零：delta 为负（qty-current）"""
        assert compute_row_delta("full", 0, 80) == (-80, 0)

    def test_incremental_negative_delta(self):
        """增量模式负 delta"""
        assert compute_row_delta("incremental", -30, 50) == (-30, 20)

    def test_full_equal_current_no_change(self):
        """全量模式与现有一致时 delta=0"""
        assert compute_row_delta("full", 80, 80) == (0, 80)


# ════════════════════════════════════════════════════════════════
#  compute_import_diff
# ════════════════════════════════════════════════════════════════


class TestComputeImportDiff:
    def test_increase_only(self):
        before = {1001: (100, 5.0)}
        after = {1001: (150, 5.0)}
        names = {1001: "三钛合金"}
        result = compute_import_diff(before, after, names, [1001])
        assert result == [
            {
                "type_id": 1001,
                "name": "三钛合金",
                "qty_before": 100,
                "qty_after": 150,
                "cost_before": 5.0,
                "cost_after": 5.0,
                "qty_delta": 50,
                "cost_delta": 0.0,
            }
        ]

    def test_decrease_and_removal(self):
        """全量归零删除：行从库存消失"""
        before = {1001: (100, 5.0)}
        after = {}
        names = {1001: "三钛合金"}
        result = compute_import_diff(before, after, names, [1001])
        assert len(result) == 1
        assert result[0]["qty_delta"] == -100
        assert result[0]["qty_after"] == 0
        assert result[0]["cost_after"] == 0.0

    def test_cost_change_only(self):
        """仅成本变化也计入"""
        before = {1001: (100, 5.0)}
        after = {1001: (100, 6.0)}
        names = {1001: "三钛合金"}
        result = compute_import_diff(before, after, names, [1001])
        assert len(result) == 1
        assert result[0]["cost_delta"] == 1.0
        assert result[0]["qty_delta"] == 0

    def test_no_change_filtered(self):
        """数量与成本均未变化 → 不返回"""
        before = {1001: (100, 5.0)}
        after = {1001: (100, 5.0)}
        names = {1001: "三钛合金"}
        assert compute_import_diff(before, after, names, [1001]) == []

    def test_new_item_treated_as_zero_before(self):
        """新物品：before 缺省按 0 处理"""
        before = {}
        after = {1001: (50, 3.0)}
        names = {1001: "三钛合金"}
        result = compute_import_diff(before, after, names, [1001])
        assert result[0]["qty_before"] == 0
        assert result[0]["qty_delta"] == 50

    def test_multi_item_partial_change(self):
        """多物品：只返回发生变化的行"""
        before = {1001: (100, 5.0), 1002: (200, 8.0)}
        after = {1001: (100, 5.0), 1002: (250, 8.0)}
        names = {1001: "三钛合金", 1002: "类银超金属"}
        result = compute_import_diff(before, after, names, [1001, 1002])
        assert len(result) == 1
        assert result[0]["type_id"] == 1002


# ════════════════════════════════════════════════════════════════
#  compute_missing_in_hangar
# ════════════════════════════════════════════════════════════════


class TestComputeMissingInHangar:
    """全量同步的反向差集：「库里有、剪贴板没有」= 待清零项。

    回归背景：原先 full 只对剪贴板里出现过的物品做 set，这类物品**永远不会被处理** ——
    用户修正库存后残留的 `41484 旗舰级电容器电池 I` 6 个一直挂在库里，计划表据此
    只排净缺口 12 个（真实为 0 时应排 18 个）。
    """

    def test_returns_rows_absent_from_clipboard(self):
        """剪贴板只覆盖了一部分 → 返回剩下那些（带现有数量，供预览显示）。"""
        assert compute_missing_in_hangar({1001: 10, 1002: 6}, {1001}) == {1002: 6}

    def test_empty_when_clipboard_covers_hangar(self):
        """剪贴板覆盖整库 → 没有待清零项。"""
        assert compute_missing_in_hangar({1001: 10}, {1001, 1002}) == {}
        assert compute_missing_in_hangar({}, {1001}) == {}

    def test_non_positive_quantities_skipped(self):
        """0/负数量的行本来就不在库里 → 不算待清零项（否则会多出一条假删除）。"""
        assert compute_missing_in_hangar({1001: 0, 1002: -3, 1003: 5}, set()) == {1003: 5}

    def test_sorted_by_type_id(self):
        """按 type_id 升序 → 预览与确认文案的顺序稳定。"""
        assert list(compute_missing_in_hangar({9: 1, 3: 2, 7: 3}, set())) == [3, 7, 9]


# ════════════════════════════════════════════════════════════════
#  split_clipboard_lines
# ════════════════════════════════════════════════════════════════


class TestSplitClipboardLines:
    def test_tab_separated(self):
        """Tab 分隔：名称 + 数量"""
        assert split_clipboard_lines("三钛合金\t1000\n") == [{"name": "三钛合金", "qty": 1000}]

    def test_space_separated(self):
        """多空格分隔（≥2 空格）"""
        assert split_clipboard_lines("三钛合金  1000\n") == [{"name": "三钛合金", "qty": 1000}]

    def test_name_asterisk_stripped(self):
        """物品名尾部 * 去除"""
        assert split_clipboard_lines("麦格纳原子*\t200\n") == [{"name": "麦格纳原子", "qty": 200}]

    def test_thousands_separator(self):
        """数量千分位解析"""
        assert split_clipboard_lines("三钛合金\t1,000\n")[0]["qty"] == 1000

    def test_volume_field_skipped(self):
        """体积字段（m3）不作为数量，回退为 1"""
        result = split_clipboard_lines("恒星骨架\t5,000 m3\t组件\n")
        assert result[0]["qty"] == 1

    def test_header_row_skipped(self):
        """表头行（名称/数量）跳过"""
        raw = "名称\t数量\n三钛合金\t100\n"
        assert split_clipboard_lines(raw) == [{"name": "三钛合金", "qty": 100}]

    def test_empty_and_blank_lines(self):
        """空行跳过，空输入返回空列表"""
        assert split_clipboard_lines("") == []
        assert split_clipboard_lines("\n\n三钛合金\t100\n\n") == [{"name": "三钛合金", "qty": 100}]


class TestMergeSameTypeRows:
    """同一 type_id 的多堆合并 —— 不合并就会被 full 模式的覆盖写吃掉（用户报障）。"""

    def test_stacks_are_summed(self):
        """莫尔石 2999 + 184 + 176 → 一行 3359，并记下每一堆便于核对。"""
        rows = merge_same_type_rows(
            [
                {"type_id": 11399, "qty": 2999},
                {"type_id": 11399, "qty": 184},
                {"type_id": 11399, "qty": 176},
            ]
        )
        assert len(rows) == 1
        assert rows[0]["qty"] == 3359
        assert rows[0]["merged"] == [2999, 184, 176]

    def test_order_is_first_seen_and_other_items_untouched(self):
        rows = merge_same_type_rows(
            [
                {"type_id": 34, "qty": 100},
                {"type_id": 11399, "qty": 5},
                {"type_id": 34, "qty": 1},
                {"type_id": 35, "qty": 7},
            ]
        )
        assert [r["type_id"] for r in rows] == [34, 11399, 35]
        assert [r["qty"] for r in rows] == [101, 5, 7]
        assert "merged" not in rows[1] and "merged" not in rows[2]

    def test_unmatched_rows_are_not_merged(self):
        """未匹配行没有 type_id —— 没有同一性判据，一律保留原样，别误合并。"""
        rows = merge_same_type_rows(
            [
                {"type_id": None, "raw_name": "认不出的东西", "qty": 1},
                {"type_id": None, "raw_name": "认不出的东西", "qty": 2},
            ]
        )
        assert len(rows) == 2
        assert [r["qty"] for r in rows] == [1, 2]
