"""domain.estimate_parser.resolve_discount 边界与异常值回归测试。"""

from __future__ import annotations

import math

import pytest

from domain.estimate_parser import empty_estimate_response, resolve_discount


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, 1.0),
        ("", 1.0),
        (True, 1.0),
        (False, 1.0),
        ("abc", 1.0),
        (float("nan"), 1.0),
        (float("inf"), 1.0),
        (float("-inf"), 1.0),
        ("nan", 1.0),
        ("inf", 1.0),
        ("-inf", 1.0),
        (-5.0, 0.01),
        (0.0, 0.01),
        (0.005, 0.01),
        (0.01, 0.01),
        (0.85, 0.85),
        (1.0, 1.0),
        (10.0, 10.0),
        (99.0, 10.0),
        ("1.25", 1.25),
    ],
)
def test_resolve_discount_decimal_multiplier(raw: object, expected: float) -> None:
    """验证小数倍率规整区间 [0.01, 10.0] 及 NaN/Inf/非法输入安全回退 1.0。"""
    got = resolve_discount(raw)
    assert math.isfinite(got)
    assert got == pytest.approx(expected)


def test_empty_estimate_response_uses_normalized_discount() -> None:
    """验证空估价响应结构与折扣倍率规整结果一致。"""
    resp = empty_estimate_response("Jita", float("nan"))
    assert resp["hub"] == "Jita"
    assert resp["discount"] == pytest.approx(1.0)
    assert resp["rows"] == []
    assert resp["unknown"] == []
