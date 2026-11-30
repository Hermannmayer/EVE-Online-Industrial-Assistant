"""`domain/research_value.py` 的回归用例 —— 研究边际收益。

纯计算，按测试判定表必须写。
"""

from __future__ import annotations

import pytest

from domain.research_value import best_target, me_saving, research_steps

pytestmark = pytest.mark.fast


@pytest.mark.parametrize(
    ("from_me", "to_me", "expected"),
    [(0, 10, 10), (0, 0, 0), (10, 0, 0), (5, 10, 5)],
)
def test_me_saving_never_negative(from_me: int, to_me: int, expected: int) -> None:
    assert me_saving(100, from_me, to_me) == expected


def test_research_steps_saving_drops_with_level() -> None:
    """ME 越高每级省得越少 —— 这是「研究到满级几乎不划算」的根因。"""
    steps = research_steps(base_qty=1000, unit_price=10.0, hours_per_level=1.0)
    savings = [step.saved_qty for step in steps]
    assert savings[0] >= savings[-1]
    assert sum(savings) == me_saving(1000, 0, 10)


def test_research_steps_empty_when_base_qty_invalid() -> None:
    assert research_steps(base_qty=0, unit_price=10.0, hours_per_level=1.0) == ()
    assert research_steps(base_qty=-1, unit_price=10.0, hours_per_level=1.0) == ()


def test_research_steps_empty_when_range_inverted() -> None:
    assert research_steps(base_qty=100, unit_price=10.0, hours_per_level=1.0, from_level=8, to_level=3) == ()


def test_research_steps_without_price_reports_none() -> None:
    steps = research_steps(base_qty=100, unit_price=None, hours_per_level=1.0)
    assert steps
    assert all(step.saved_isk is None for step in steps)
    assert all(step.isk_per_hour is None for step in steps)


def test_research_steps_without_hours_reports_none() -> None:
    steps = research_steps(base_qty=100, unit_price=10.0, hours_per_level=0)
    assert all(step.isk_per_hour is None for step in steps)


def test_best_target_returns_none_when_below_threshold() -> None:
    steps = research_steps(base_qty=10, unit_price=1.0, hours_per_level=100.0)
    assert best_target(steps, threshold=1_000_000.0) is None


def test_best_target_is_last_level_meeting_threshold() -> None:
    """返回**最后**一个边际收益达标的等级（「研究到这里就够」），不是第一个。"""
    steps = research_steps(base_qty=10_000, unit_price=1_000.0, hours_per_level=1.0)
    assert best_target(steps, threshold=0.0) == steps[-1].level
    assert best_target(steps, threshold=float("inf")) is None


def test_best_target_empty_sequence_is_none() -> None:
    assert best_target([], threshold=0.0) is None
