"""蓝图研究价值的纯函数 —— 「这张图研究到第几级就够」。

与 `services/research_calculator` 的分工：

- `research_calculator` 算**成本**（拷贝 / 发明要花多少 ISK）
- 本模块算**收益**（把 ME 提一级能省多少料、折合每小时多少钱）

两者都不碰 Qt；本模块**也不碰 DB** —— 基础用量与材料单价由调用方查好传入，
这样它能在没有数据库的单测里直接验证（`docs/dev/ai-plan.md` 第 9 节测试策略）。

**为什么需要它**：`research_calculator` 只回答「发明一次要多少钱」，
回答不了「我这 1,368 张图里，哪几张值得花研究时间」。后者要靠**边际收益**排序。

口径说明：

- ME 是**百分比减免**（0–10 级），单级节省在低等级时最多、越往上越少 ——
  所以「研究到满级」几乎永远不是最优，`best_target` 找的是**边际收益首次跌破门槛**的那一级。
- `hours_per_level` 是**升一级**的研究时长（不是总时长）。调用方按
  `blueprint_activities.time` × 技能减免算好传入。
- 金额为 `None`（没价）时不算收益，但**不报错** —— 只标 `None`，让上层决定是否展示。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from domain.ai_metrics import apply_me

__all__ = [
    "ResearchStep",
    "best_target",
    "me_saving",
    "research_steps",
]

#: 默认「值得研究」的门槛：每小时省下的 ISK 低于该值就不值得占研究槽
DEFAULT_ISK_PER_HOUR = 1_000_000.0

#: ME 上限（EVE 当前上限是 10）
MAX_ME_LEVEL = 10


@dataclass(frozen=True, slots=True)
class ResearchStep:
    """把 ME 从 `level - 1` 提到 `level` 的一级。"""

    level: int
    #: 这一级省下的材料数量（≥ 0）
    saved_qty: int
    #: 折合 ISK（没价 → None）
    saved_isk: float | None
    #: 每小时收益（时长缺失/非正、或没价 → None）
    isk_per_hour: float | None

    @property
    def worth_it(self) -> bool:
        """是否达到默认门槛（`None` 一律不算值得）。"""
        return self.isk_per_hour is not None and self.isk_per_hour >= DEFAULT_ISK_PER_HOUR


def me_saving(base_qty: int, from_me: int, to_me: int) -> int:
    """从 `from_me` 提到 `to_me` 省下的材料数量。

    `to_me` 不大于 `from_me` 时返回 0（不返回负数 —— 调用方拿它乘单价，
    负数会把「研究」算成「亏钱」）。
    """
    if int(to_me) <= int(from_me):
        return 0
    return max(0, apply_me(base_qty, from_me) - apply_me(base_qty, to_me))


def research_steps(
    *,
    base_qty: int,
    unit_price: float | None,
    hours_per_level: float | None,
    from_level: int = 0,
    to_level: int = MAX_ME_LEVEL,
) -> tuple[ResearchStep, ...]:
    """逐级算研究收益。

    `base_qty` 是**单次运行的原始材料用量**（ME 0 的量）；`unit_price` 是该材料的单价。
    `from_level` 以下不再计算（已经研究过的等级没有边际收益）。

    返回值按等级升序；`base_qty <= 0` 或 `to_level <= from_level` 时返回空元组。
    """
    base = int(base_qty)
    if base <= 0:
        return ()
    start = max(0, min(MAX_ME_LEVEL, int(from_level)))
    stop = max(0, min(MAX_ME_LEVEL, int(to_level)))
    if stop <= start:
        return ()

    hours = float(hours_per_level) if hours_per_level and hours_per_level > 0 else None
    price = float(unit_price) if unit_price is not None else None

    steps: list[ResearchStep] = []
    for level in range(start + 1, stop + 1):
        saved_qty = me_saving(base, level - 1, level)
        saved_isk = (saved_qty * price) if (price is not None and saved_qty) else (0.0 if price is not None else None)
        isk_per_hour = (saved_isk / hours) if (saved_isk is not None and hours) else None
        steps.append(
            ResearchStep(
                level=level,
                saved_qty=saved_qty,
                saved_isk=saved_isk,
                isk_per_hour=isk_per_hour,
            )
        )
    return tuple(steps)


def best_target(
    steps: Sequence[ResearchStep],
    *,
    threshold: float = DEFAULT_ISK_PER_HOUR,
) -> int | None:
    """值得研究到的**最高**等级。

    取最后一级「边际收益 ≥ 门槛」的等级；一级都不达标 → `None`（不值得研究）。
    第一级就不达标时返回 `None` 而不是 0 —— 0 会被误读成「已经是 0 级」。
    """
    target: int | None = None
    for step in steps:
        if step.isk_per_hour is None or step.isk_per_hour < threshold:
            continue
        target = step.level
    return target
