"""AI 指标层 —— 盘点 / 可开工 / 投资打分的**纯函数**。

口径见 `docs/dev/ai-plan.md` 第 3 节。本模块**不碰 DB、不碰 Qt**：
输入是已经查好的行，输出是可直接下发到 UI 表格或工具层信封的结构。

三条口径不变量（改之前先读 `docs/dev/feature-inventory.md` 第 8.2 节）：

1. **卖价可信度只消费不判定**：`AppraisalRow.reliable` 是
   `domain.market_depth.sell_price_reliable` 的三态结果（`None` 没卖价 / `False` 立不住 /
   `True` 可信）。本模块只按它分流，**不自己判薄单** —— 否则同一个机库会在仓库页与
   AI 抽屉里给出两个估值。
2. **缺口按 ME 折算后的单次用量算**，不拿基础用量（`apply_me`）。
3. **「没有数据」是 `None`，不是 0**：0 表示「确实没有」，`None` 表示「不知道」。
   两者在文案与统计里必须分开（`_shares` 不会把 `None` 计进 `market_total`）。

本模块的方法名与字段名被 `services/ai_tools.py` 的 `analytics.*` 工具直接透出给模型，
**改名要同步改系统提示词里的字段说明**。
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

#: 死钱判据：近 7 日成交均量低于该值 **且** 卖单挂单量低于 `DEAD_SELL_VOLUME`
DEAD_DAY_VOLUME = 1.0
DEAD_SELL_VOLUME = 50.0

#: 投资建议三态（与 `services.market_advice_service` 的 verdict 文案不同：
#: 那边是「挂单还是吃单」，这边是「建仓 / 持有 / 清仓」）
VERDICT_BUILD = "build"
VERDICT_HOLD = "hold"
VERDICT_DUMP = "dump"

#: 竞争度阈值：挂单量 ÷ 日成交量 ≥ 该值 → 排队的人远多于买盘
CROWDED_ORDER_RATIO = 10.0

#: 建仓门槛
BUILD_MIN_MARGIN = 0.15
BUILD_MIN_DAY_VOLUME = 20.0
BUILD_MAX_ORDER_RATIO = 5.0


# --------------------------------------------------------------------------- #
# 盘点
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class AppraisalRow:
    """库存里的一行（已按 `type_id` 合并过同物品多行）。

    `unit_price` / `market_total` / `day_volume` / `sell_volume` 为 `None` 表示
    **该维度没有数据**，调用方不得当成 0。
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
        """按卖单价的总额；没卖价 → `None`（不是 0）。"""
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
    """盘点结果 —— 抽屉摘要条与分类表都读它。"""

    market_total: float
    #: 卖价不可信（`reliable is False`）的金额与条数，**不计入** `market_total`
    unreliable_total: float
    unreliable_count: int
    by_category: tuple[CategoryShare, ...]
    #: 死钱金额与占比（分母是 `market_total`；为 0 时占比取 0 而不是除零）
    dead_money_total: float
    dead_money_share: float
    #: 成本价高于卖价的条数（买了就亏）
    cost_inversion_count: int
    item_count: int
    #: 完全没有卖价的条数（`unit_price is None`）—— 这既不算可信也不算不可信
    no_price_count: int = 0

    def summary_pairs(self) -> list[dict[str, object]]:
        """摘要条的 5 个格子（QML 直接 Repeater 渲染）。"""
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
    """ISK 金额的可读化（工具与 QML 共用，**不要各自实现一套**）。"""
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
    # 金额降序；金额相同时按分类名稳定排序，保证同一次数据下结果可复现
    out.sort(key=lambda share: (-share.total, share.category))
    return tuple(out)


def is_dead_money(
    day_volume: float | None,
    sell_volume: float | None,
    *,
    max_day_volume: float = DEAD_DAY_VOLUME,
    max_sell_volume: float = DEAD_SELL_VOLUME,
) -> bool:
    """死钱判据：**两侧都必须有数据**才判。

    任一侧缺数据一律 `False` —— 把「不知道」算成死钱会让报表整天报假警
    （`docs/dev/ai-plan.md` 第 7.4 节「不拿 0 冒充」的同一原则）。
    """
    if day_volume is None or sell_volume is None:
        return False
    return float(day_volume) < max_day_volume and float(sell_volume) < max_sell_volume


def appraise(rows: Iterable[AppraisalRow]) -> AppraisalResult:
    """盘点：总估值 / 不可信剔除 / 分类占比 / 死钱 / 成本倒挂。

    单条卖价不可信的行**不进** `market_total`，但金额单独累计到 `unreliable_total`
    —— 界面必须把这个差额说出来，否则用户看到表里几行上亿、总额却小得多会以为算错了。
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
            # reliable 为 True **或** None（没做可信判定）都计入：
            # 只有明确「立不住」才剔除，避免把没判过的行静默算丢。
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


# --------------------------------------------------------------------------- #
# 可开工（库存 → 蓝图 反查）
# --------------------------------------------------------------------------- #


@dataclass(frozen=True, slots=True)
class MaterialNeed:
    """单个产物**单次运行**的材料需求（`per_run` 是 ME 折算前的原始用量）。"""

    type_id: int
    per_run: int


def applied_quantity(per_run: int, me_level: int) -> int:
    """按 ME 折算单次材料用量（`apply_me` 的同义别名，供工具层按名调用）。"""
    return apply_me(per_run, me_level)


def apply_me(per_run: int, me_level: int) -> int:
    """按 ME 折算单次材料用量。

    EVE 的 ME 是**百分比减免**（0–10 级）：`ceil(base × (100 − ME) / 100)`，
    且结果至少 1（除数是正数时不会被减到 0）。
    `me_level` 越界（负数 / >10）按边界钳制，不抛异常 —— 数据来自可手改的库。
    """
    base = int(per_run)
    if base <= 0:
        return 0
    me = max(0, min(10, int(me_level)))
    if me == 0:
        return base
    return max(1, math.ceil(base * (100 - me) / 100))


def runs_possible(stock: Mapping[int, int], needs: Sequence[MaterialNeed], *, me_level: int = 0) -> int:
    """库存能撑几次运行。

    取所有材料 `floor(库存 ÷ 单次用量)` 的**最小值**；任一材料库存为 0 → 0。
    没有材料需求的产物（研究类）返回 0 —— 那不是「无限次」，调用方不该拿它当可开工。
    """
    if not needs:
        return 0
    best: int | None = None
    for need in needs:
        per_run = apply_me(need.per_run, me_level)
        if per_run <= 0:
            # 用量为 0 的材料不构成约束（脏数据兜底）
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
    #: 缺口清单 `(type_id, 缺多少)`；无缺口时为空元组
    missing: tuple[tuple[int, int], ...] = ()
    material_cost: float | None = None
    output_value: float | None = None
    hours_per_run: float | None = None

    @property
    def profit(self) -> float | None:
        """单件毛利；任一金额缺失 → `None`。"""
        if self.material_cost is None or self.output_value is None:
            return None
        return float(self.output_value) - float(self.material_cost)

    @property
    def isk_per_hour(self) -> float | None:
        """毛利 ÷ 单次运行小时数；小时数缺失或非正 → `None`。"""
        profit = self.profit
        if profit is None or not self.hours_per_run or self.hours_per_run <= 0:
            return None
        return profit / float(self.hours_per_run)

    @property
    def shortfall_count(self) -> int:
        return len(self.missing)

    def as_dict(self) -> dict[str, object]:
        """工具层信封里的一项（字段名与系统提示词里的一致，改这里要同步改提示词）。"""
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


# --------------------------------------------------------------------------- #
# 投资建议
# --------------------------------------------------------------------------- #


def competitiveness(
    order_volume: float | None,
    day_volume: float | None,
) -> float | None:
    """竞争度 = 卖单挂单量 ÷ 日成交量。

    `>10` 说明排队的人远多于买盘，进场就是接盘。**任一侧缺数据 → `None`**
    （不拿 0 当「没人竞争」，那会让所有无数据品种都变成「建仓」）。
    """
    if order_volume is None or day_volume is None:
        return None
    if float(day_volume) <= 0:
        return None
    return float(order_volume) / float(day_volume)


@dataclass(frozen=True, slots=True)
class InvestmentScore:
    """一条投资建议 + 它的依据（依据必须能点回字段）。"""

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
    """按规则给「建仓 / 持有 / 清仓」，并列出触发的依据。

    判定顺序（先否后肯，与 `services.market_advice_service` 的 no_data 优先同构）：
    1. **流动性不足** → 清仓（`day_volume` 有值且 < 5）
    2. **排队过多** → 清仓（竞争度 ≥ 10）
    3. **利润率达标 + 成交稳定 + 不拥挤** → 建仓
    4. 其余 → 持有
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
        and float(margin_pct) >= BUILD_MIN_MARGIN
        and (day_volume is None or float(day_volume) >= BUILD_MIN_DAY_VOLUME)
        and (ratio is None or ratio < BUILD_MAX_ORDER_RATIO)
    ):
        reasons.append(f"利润率 {float(margin_pct) * 100:.1f}%，成交稳定")
        if not_caught_up is not None and not_caught_up > 0:
            reasons.append(f"成本未跟涨（残差 +{not_caught_up * 100:.1f}%），利润窗口还在")
        return InvestmentScore(verdict=VERDICT_BUILD, reasons=reasons)

    if margin_pct is not None:
        reasons.append(f"利润率 {float(margin_pct) * 100:.1f}%，未达建仓门槛")
    else:
        reasons.append("缺少利润率数据")
    return InvestmentScore(verdict=VERDICT_HOLD, reasons=reasons)
