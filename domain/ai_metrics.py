"""AI 指标层：盘点 / 可开工 / 投资打分的纯函数，不碰 DB 与 Qt。

`AppraisalRow.reliable` 只消费不判定，取值来自 `domain.market_depth.sell_price_reliable`。
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

__all__ = [
    "AppraisalResult",
    "AppraisalRow",
    "CategoryShare",
    "InvestmentScore",
    "MaterialNeed",
    "StartableRow",
    "VERDICT_BUILD",
    "VERDICT_DUMP",
    "VERDICT_HOLD",
    "applied_quantity",
    "apply_me",
    "appraise",
    "competitiveness",
    "is_dead_money",
    "runs_possible",
    "score_investment",
]

DEAD_DAY_VOLUME = 1.0
DEAD_SELL_VOLUME = 50.0

VERDICT_BUILD = "build"
VERDICT_HOLD = "hold"
VERDICT_DUMP = "dump"

CROWDED_ORDER_RATIO = 10.0

BUILD_MIN_MARGIN = 0.15
BUILD_MIN_DAY_VOLUME = 20.0
BUILD_MAX_ORDER_RATIO = 5.0


@dataclass(frozen=True, slots=True)
class AppraisalRow:
    """库存中的一行，已按 type_id 合并。

    金额类字段为 None 表示该维度无数据，调用方不得当作 0。
    """

    type_id: int
    name: str
    quantity: int
    unit_price: float | None = None
    reliable: bool | None = None
    category: str = "其他"
    cost_price: float | None = None
    day_volume: float | None = None
    sell_volume: float | None = None

    @property
    def market_total(self) -> float | None:
        """按卖单价的总额；无卖价时返回 None。"""
        if self.unit_price is None:
            return None
        return float(self.unit_price) * int(self.quantity)


@dataclass(frozen=True, slots=True)
class CategoryShare:
    """按市场分类汇总的一行。"""

    category: str
    count: int
    total: float
    share: float


@dataclass(frozen=True, slots=True)
class AppraisalResult:
    """盘点结果。

    market_total 只含可信行；reliable 为 False 的金额单独计入 unreliable_total。
    reliable 为 None（未判定）的行计入 market_total，只有明确立不住才剔除。
    """

    market_total: float
    unreliable_total: float
    unreliable_count: int
    by_category: tuple[CategoryShare, ...]
    dead_money_total: float
    dead_money_share: float
    cost_inversion_count: int
    item_count: int
    no_price_count: int = field(default=0)

    def summary_pairs(self) -> list[dict[str, object]]:
        """摘要条的五个格子，供 QML Repeater 渲染。"""
        return [
            {"label": "总资产", "value": _isk(self.market_total), "tone": "neutral"},
            {
                "label": f"卖价不可信（{self.unreliable_count} 项）",
                "value": _isk(self.unreliable_total),
                "tone": "warn" if self.unreliable_count else "neutral",
            },
            {
                "label": "死钱",
                "value": f"{self.dead_money_share * 100:.0f}%",
                "tone": "warn" if self.dead_money_share >= 0.3 else "neutral",
            },
            {
                "label": "成本倒挂",
                "value": f"{self.cost_inversion_count} 项",
                "tone": "warn" if self.cost_inversion_count else "neutral",
            },
            {"label": "物品种类", "value": str(self.item_count), "tone": "neutral"},
        ]


def _isk(value: float | None) -> str:
    """ISK 金额可读化，None 返回长破折号。"""
    if value is None:
        return "—"
    amount = float(value)
    for unit, scale in (("T", 1e12), ("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if abs(amount) >= scale:
            return f"{amount / scale:,.2f}{unit}"
    return f"{amount:,.0f}"


def _shares(rows: Sequence[AppraisalRow], total: float) -> tuple[CategoryShare, ...]:
    buckets: dict[str, list[float]] = {}
    for row in rows:
        if row.reliable is False:
            continue
        amount = row.market_total
        if amount is None:
            continue
        bucket = buckets.setdefault(row.category or "其他", [0.0, 0.0])
        bucket[0] += 1
        bucket[1] += amount
    out = [
        CategoryShare(
            category=name,
            count=int(count),
            total=amount,
            share=(amount / total) if total else 0.0,
        )
        for name, (count, amount) in buckets.items()
    ]
    out.sort(key=lambda share: (-share.total, share.category))
    return tuple(out)


def is_dead_money(
    day_volume: float | None,
    sell_volume: float | None,
    *,
    max_day_volume: float = DEAD_DAY_VOLUME,
    max_sell_volume: float = DEAD_SELL_VOLUME,
) -> bool:
    """两侧成交数据都低于阈值时为死钱。

    任一侧为 None 一律返回 False：缺数据不等于死亡。
    """
    if day_volume is None or sell_volume is None:
        return False
    return float(day_volume) < max_day_volume and float(sell_volume) < max_sell_volume


def appraise(rows: Iterable[AppraisalRow]) -> AppraisalResult:
    """汇总总估值、不可信剔除额、分类占比、死钱与成本倒挂条数。

    无卖价的行既不计入 market_total，也不计入 unreliable_*，只累计 no_price_count。
    """
    items = list(rows)
    total = 0.0
    unreliable_total = 0.0
    unreliable_count = 0
    dead_total = 0.0
    inversion = 0
    no_price = 0

    for row in items:
        amount = row.market_total
        if amount is None:
            no_price += 1
        elif row.reliable is False:
            unreliable_count += 1
            unreliable_total += amount
        else:
            total += amount
            if is_dead_money(row.day_volume, row.sell_volume):
                dead_total += amount
        if (
            row.cost_price is not None
            and row.unit_price is not None
            and float(row.cost_price) > float(row.unit_price)
        ):
            inversion += 1

    return AppraisalResult(
        market_total=total,
        unreliable_total=unreliable_total,
        unreliable_count=unreliable_count,
        by_category=_shares(items, total),
        dead_money_total=dead_total,
        dead_money_share=(dead_total / total) if total else 0.0,
        cost_inversion_count=inversion,
        item_count=len(items),
        no_price_count=no_price,
    )


@dataclass(frozen=True, slots=True)
class MaterialNeed:
    """单次运行的材料需求，per_run 为 ME 折算前的原始用量。"""

    type_id: int
    per_run: int


def applied_quantity(per_run: int, me_level: int) -> int:
    """按 ME 折算单次材料用量，等价于 apply_me。"""
    return apply_me(per_run, me_level)


def apply_me(per_run: int, me_level: int) -> int:
    """按 ME 折算单次材料用量。

    ME 为百分比减免（0-10），结果为 ceil(base × (100 − ME) / 100)，且至少为 1。
    越界的 me_level 按边界钳制，不抛异常。
    """
    base = int(per_run)
    if base <= 0:
        return 0
    me = max(0, min(10, int(me_level)))
    if me == 0:
        return base
    return max(1, math.ceil(base * (100 - me) / 100))


def runs_possible(stock: Mapping[int, int], needs: Sequence[MaterialNeed], *, me_level: int = 0) -> int:
    """库存可支撑的运行次数。

    取各材料 floor(库存 ÷ 单次用量) 的最小值；任一材料不足一次即为 0。
    无材料需求时返回 0，不表示无限次。
    """
    if not needs:
        return 0
    best: int | None = None
    for need in needs:
        per_run = apply_me(need.per_run, me_level)
        if per_run <= 0:
            continue
        have = max(0, int(stock.get(need.type_id, 0)))
        runs = have // per_run
        best = runs if best is None else min(best, runs)
        if best == 0:
            return 0
    return 0 if best is None else best


@dataclass(frozen=True, slots=True)
class StartableRow:
    """可开工榜单的一行。"""

    product_type_id: int
    product_name: str
    blueprint_type_id: int
    runs: int
    missing: tuple[tuple[int, int], ...] = ()
    material_cost: float | None = None
    output_value: float | None = None
    hours_per_run: float | None = None

    @property
    def profit(self) -> float | None:
        """单件毛利；任一金额缺失时为 None。"""
        if self.material_cost is None or self.output_value is None:
            return None
        return float(self.output_value) - float(self.material_cost)

    @property
    def isk_per_hour(self) -> float | None:
        """毛利除以单次运行小时数；小时数缺失或非正时为 None。"""
        profit = self.profit
        if profit is None or not self.hours_per_run or self.hours_per_run <= 0:
            return None
        return profit / float(self.hours_per_run)

    @property
    def shortfall_count(self) -> int:
        return len(self.missing)

    def as_dict(self) -> dict[str, object]:
        """工具层信封中的一项，字段名与系统提示词一致。"""
        return {
            "product_type_id": self.product_type_id,
            "name": self.product_name,
            "blueprint_type_id": self.blueprint_type_id,
            "runs": self.runs,
            "missing": [{"type_id": tid, "short": short} for tid, short in self.missing],
            "material_cost": self.material_cost,
            "output_value": self.output_value,
            "profit": self.profit,
            "isk_per_hour": self.isk_per_hour,
        }


def competitiveness(
    order_volume: float | None,
    day_volume: float | None,
) -> float | None:
    """竞争度 = 卖单挂单量 ÷ 日成交量。

    任一侧缺数据，或日成交量非正时返回 None。
    """
    if order_volume is None or day_volume is None:
        return None
    if float(day_volume) <= 0:
        return None
    return float(order_volume) / float(day_volume)


@dataclass(frozen=True, slots=True)
class InvestmentScore:
    """投资建议与触发依据。"""

    verdict: str
    reasons: list[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        return {
            VERDICT_BUILD: "建仓",
            VERDICT_HOLD: "持有",
            VERDICT_DUMP: "清仓",
        }.get(self.verdict, "持有")


def score_investment(
    *,
    margin_pct: float | None,
    day_volume: float | None,
    order_volume: float | None,
    not_caught_up: float | None = None,
) -> InvestmentScore:
    """给出建仓 / 持有 / 清仓判定与依据。

    判定顺序：流动性不足或过度拥挤判清仓；利润率、成交与竞争度均达标判建仓；其余为持有。
    """
    reasons: list[str] = []
    ratio = competitiveness(order_volume, day_volume)

    if day_volume is not None and float(day_volume) < 5.0:
        reasons.append(f"日成交量仅 {float(day_volume):.0f}，卖不掉")
    if ratio is not None and ratio >= CROWDED_ORDER_RATIO:
        reasons.append(f"挂单量是日成交的 {ratio:.1f} 倍，排队远多于买盘")

    if reasons:
        return InvestmentScore(verdict=VERDICT_DUMP, reasons=reasons)

    if (
        margin_pct is not None
        and day_volume is not None
        and ratio is not None
        and float(margin_pct) >= BUILD_MIN_MARGIN
        and float(day_volume) >= BUILD_MIN_DAY_VOLUME
        and ratio < BUILD_MAX_ORDER_RATIO
    ):
        reasons.append(f"利润率 {float(margin_pct) * 100:.1f}%，成交稳定")
        if not_caught_up is not None and not_caught_up > 0:
            reasons.append(f"成本未跟涨（残差 +{not_caught_up * 100:.1f}%），利润窗口还在")
        return InvestmentScore(verdict=VERDICT_BUILD, reasons=reasons)

    if margin_pct is None:
        reasons.append("缺少利润率数据")
    elif day_volume is None or ratio is None:
        reasons.append("缺少成交量或竞争度数据，暂观望")
    else:
        reasons.append(f"利润率 {float(margin_pct) * 100:.1f}%，未达建仓门槛")
    return InvestmentScore(verdict=VERDICT_HOLD, reasons=reasons)
