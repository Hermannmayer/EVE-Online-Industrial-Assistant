"""`domain/ai_metrics.py` 的回归用例。

按 `docs/dev/testing.md` 的口径：纯计算 / 有分支与数值写成测试。这里只覆盖
「算错了看不出来」的部分，不测 dataclass 的 `repr` 这类框架行为。

重点守三条口径不变量（模块 docstring 里写了）：
1. 卖价不可信的行**不进** `market_total`，但金额单独累计
2. 缺口按 ME 折算后的用量算
3. 「没有数据」是 `None` 不是 0
"""

from __future__ import annotations

import pytest

from domain.ai_metrics import (
    VERDICT_BUILD,
    VERDICT_DUMP,
    VERDICT_HOLD,
    AppraisalRow,
    MaterialNeed,
    apply_me,
    appraise,
    competitiveness,
    is_dead_money,
    runs_possible,
    score_investment,
)

pytestmark = pytest.mark.fast


# ── ME 折算 ──


@pytest.mark.parametrize(
    ("per_run", "me", "expected"),
    [
        (100, 0, 100),
        (100, 10, 90),
        (38, 10, 35),  # 38 * 0.9 = 34.2 → ceil 35
        (1, 10, 1),  # 不会被减到 0
        (0, 10, 0),
        (-5, 5, 0),
        (100, 99, 90),  # 越界按 10 钳制
        (100, -3, 100),  # 越界按 0 钳制
    ],
)
def test_apply_me_clamps_and_ceils(per_run: int, me: int, expected: int) -> None:
    assert apply_me(per_run, me) == expected


# ── 可跑次数 ──


def test_runs_possible_takes_min_across_materials() -> None:
    stock = {38: 1000, 133: 25}
    needs = [MaterialNeed(38, 100), MaterialNeed(133, 10)]
    # 38: 1000 // 100 = 10；133: 25 // 10 = 2 → 2
    assert runs_possible(stock, needs) == 2


def test_runs_possible_zero_when_any_material_missing() -> None:
    assert runs_possible({38: 1000}, [MaterialNeed(38, 100), MaterialNeed(133, 1)]) == 0


def test_runs_possible_empty_needs_is_zero_not_infinite() -> None:
    """没有材料需求（研究类）返回 0 —— 不能拿 `inf` 当可开工。"""
    assert runs_possible({38: 1000}, []) == 0


def test_runs_possible_applies_me() -> None:
    # ME 10 时 38 需 35 个：1000 // 35 = 28（不是 1000 // 38 = 26）
    assert runs_possible({38: 1000}, [MaterialNeed(38, 38)], me_level=10) == 28


# ── 死钱 ──


@pytest.mark.parametrize(
    ("day_volume", "sell_volume", "expected"),
    [
        (0.0, 10.0, True),
        (0.5, 49.0, True),
        (2.0, 10.0, False),  # 有成交
        (0.0, 500.0, False),  # 卖单厚
        (None, 0.0, False),  # 缺数据 → 不判死钱
        (0.0, None, False),
    ],
)
def test_is_dead_money_needs_both_sides(day_volume: float | None, sell_volume: float | None, expected: bool) -> None:
    assert is_dead_money(day_volume, sell_volume) is expected


# ── 盘点 ──


def _row(
    type_id: int,
    *,
    qty: int = 1,
    price: float | None = 1000.0,
    reliable: bool | None = True,
    cost: float | None = None,
    day: float | None = 10.0,
    sell: float | None = 100.0,
) -> AppraisalRow:
    return AppraisalRow(
        type_id=type_id,
        name=f"item-{type_id}",
        quantity=qty,
        unit_price=price,
        reliable=reliable,
        category="成品",
        cost_price=cost,
        day_volume=day,
        sell_volume=sell,
    )


def test_appraise_excludes_unreliable_but_reports_it() -> None:
    rows = [_row(1, price=1000.0, reliable=True), _row(2, qty=10, price=500.0, reliable=False)]
    result = appraise(rows)
    assert result.market_total == 1000.0
    assert result.unreliable_total == 5000.0
    assert result.unreliable_count == 1


def test_appraise_skips_rows_without_price_entirely() -> None:
    """没卖价的行既不算可信也不算不可信（否则基础矿物会把「未计入」刷爆）。"""
    result = appraise([_row(1, price=None, reliable=None)])
    assert result.market_total == 0.0
    assert result.unreliable_total == 0.0
    assert result.no_price_count == 1


def test_appraise_counts_cost_inversion() -> None:
    result = appraise([_row(1, price=100.0, cost=150.0), _row(2, price=100.0, cost=50.0)])
    assert result.cost_inversion_count == 1


def test_appraise_dead_money_share_is_zero_when_total_is_zero() -> None:
    """总额为 0 时不能除零（历史上这类地方最容易抛 ZeroDivisionError）。"""
    result = appraise([])
    assert result.dead_money_share == 0.0
    assert result.market_total == 0.0


def test_appraise_summary_pairs_shape() -> None:
    pairs = appraise([_row(1)]).summary_pairs()
    assert len(pairs) == 5
    assert {item["label"] for item in pairs} >= {"总资产", "死钱"}


# ── 竞争度 / 投资判定 ──


@pytest.mark.parametrize(
    ("order", "day", "expected"),
    [(30.0, 10.0, 3.0), (None, 10.0, None), (10.0, None, None), (10.0, 0.0, None)],
)
def test_competitiveness_requires_both_sides(order: float | None, day: float | None, expected: float | None) -> None:
    assert competitiveness(order, day) == expected


def test_score_investment_dumps_when_liquidity_is_thin() -> None:
    score = score_investment(margin_pct=0.5, day_volume=2.0, order_volume=5.0)
    assert score.verdict == VERDICT_DUMP
    assert any("日成交" in reason for reason in score.reasons)


def test_score_investment_dumps_when_crowded() -> None:
    score = score_investment(margin_pct=0.5, day_volume=6.0, order_volume=108.0)
    assert score.verdict == VERDICT_DUMP
    assert any("倍" in reason for reason in score.reasons)


def test_score_investment_builds_when_everything_lines_up() -> None:
    score = score_investment(margin_pct=0.2, day_volume=37.0, order_volume=30.0, not_caught_up=0.05)
    assert score.verdict == VERDICT_BUILD
    assert score.label == "建仓"
    assert any("未跟涨" in reason for reason in score.reasons)


def test_score_investment_holds_when_margin_below_threshold() -> None:
    assert score_investment(margin_pct=0.05, day_volume=100.0, order_volume=10.0).verdict == VERDICT_HOLD


def test_score_investment_without_margin_never_builds() -> None:
    """没利润率数据不能给「建仓」—— 那是拿 `None` 当利好。"""
    assert score_investment(margin_pct=None, day_volume=100.0, order_volume=10.0).verdict == VERDICT_HOLD
