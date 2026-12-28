"""蓝图研究收益的纯函数：把 ME 提一级省下的料折成每小时多少钱。

与 `services/research_calculator`（算成本）互补。基础用量与材料单价由调用方传入，
本模块不碰 DB 与 Qt。
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from domain.ai_metrics import apply_me
from domain.research import research_level_time_seconds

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


def _positive_finite(value: float | None) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    v = float(value)
    return v if (math.isfinite(v) and v > 0) else None


def research_steps(
    *,
    base_qty: int,
    unit_price: float | None,
    hours_per_level: float | None = None,
    hours_by_level: Mapping[int, float] | None = None,
    base_first_level_seconds: float | None = None,
    from_level: int = 0,
    to_level: int = MAX_ME_LEVEL,
) -> tuple[ResearchStep, ...]:
    """逐级算研究收益。

    `base_qty` 是**单次运行的原始材料用量**（ME 0 的量）；`unit_price` 是该材料的单价。
    `from_level` 以下不再计算（已经研究过的等级没有边际收益）。

    每级耗时优先级：`hours_by_level[level]` > `base_first_level_seconds`（按 CCP Crius
    指数表差分计算每级增量小时数）> `hours_per_level`（兼容等时长估算）。

    返回值按等级升序；`base_qty <= 0` 或 `to_level <= from_level` 时返回空元组。
    """
    base = int(base_qty)
    if base <= 0:
        return ()
    start = max(0, min(MAX_ME_LEVEL, int(from_level)))
    stop = max(0, min(MAX_ME_LEVEL, int(to_level)))
    if stop <= start:
        return ()

    flat_hours = _positive_finite(hours_per_level)
    first_sec = _positive_finite(base_first_level_seconds)
    price = (
        float(unit_price)
        if (unit_price is not None and not isinstance(unit_price, bool) and math.isfinite(float(unit_price)))
        else None
    )

    steps: list[ResearchStep] = []
    for level in range(start + 1, stop + 1):
        level_hours: float | None = None
        if hours_by_level is not None and level in hours_by_level:
            level_hours = _positive_finite(hours_by_level[level])
        elif first_sec is not None:
            sec = research_level_time_seconds(first_sec, target_level=level, current_level=level - 1)
            level_hours = _positive_finite(sec / 3600.0)
        else:
            level_hours = flat_hours
        saved_qty = me_saving(base, level - 1, level)
        saved_isk = (saved_qty * price) if (price is not None and saved_qty) else (0.0 if price is not None else None)
        isk_per_hour = (saved_isk / level_hours) if (saved_isk is not None and level_hours) else None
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
