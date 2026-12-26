"""大盘指数的纯计算：加权中位数、权重封顶、逐日点位与增量补点。"""

from __future__ import annotations

from collections.abc import Hashable, Iterable, Mapping, Sequence
from datetime import date, timedelta
from typing import NamedTuple

from services.market import market_index_service as _pkg

from .constants import (
    BASE_VALUE,
    MIN_COVERED_DAYS,
    MIN_TURNOVER_ISK,
    REBALANCE_DAYS,
    RETURN_CLAMP,
    RETURN_GAP_DAYS,
    WEIGHT_CAP,
)


class _IndexPoints(NamedTuple):
    """一条指数的计算结果：逐日点位 + 最后一个指数日的成分权重。"""

    points: list[dict]
    weights: dict[int, tuple[float, bool]]


def clamp_return(value: float | None) -> float | None:
    """单成分日收益去极值：超过 :data:`RETURN_CLAMP`（±20%）按 ±20% 计。"""
    if value is None:
        return None
    if value > RETURN_CLAMP:
        return RETURN_CLAMP
    if value < -RETURN_CLAMP:
        return -RETURN_CLAMP
    return value


def weighted_median(values: Sequence[float], weights: Sequence[float]) -> float | None:
    """成交量加权中位数（权重非正的样本不参与）。

    - 升序累加权重，取首个「累计权重 ≥ 合计一半」的样本值（统计上的加权中位数）；
    - 累计权重**恰好**落在两样本交界处（偶数个等权时必然如此）→ 取两者算术平均，
      于是等权退化为标准中位数（`[1, 2, 3, 4]` → `2.5`）；
    - 没有正权重样本 → `None`（**不用 0 冒充**）。
    """
    pairs = sorted((float(v), float(w)) for v, w in zip(values, weights, strict=True) if w > 0)
    if not pairs:
        return None
    total = sum(w for _v, w in pairs)
    if total <= 0:  # pragma: no cover - pairs 里 w>0 时不可能为真，留作除零护栏
        return None
    half = total / 2.0
    tolerance = 1e-12 * max(1.0, total)
    cum = 0.0
    for i, (value, weight) in enumerate(pairs):
        cum += weight
        if cum > half + tolerance:
            return value
        if abs(cum - half) <= tolerance:
            nxt = pairs[i + 1][0] if i + 1 < len(pairs) else value
            return (value + nxt) / 2.0
    return pairs[-1][0]


def cap_weights[K: Hashable](raw: Mapping[K, float]) -> dict[K, tuple[float, bool]]:
    """成交额权重：单成分上限 :data:`WEIGHT_CAP`（25%）后按合计归一化。

    返回 `{key: (归一化权重, 是否触顶)}`；上限 = `WEIGHT_CAP × 原始合计`，原始值超过即
    `capped=True`。权重合计 ≤ 0（或没有正权重）→ `{}`（调用方按「当日无可算收益」处理）。

    ⚠️ 触顶成员归一化后可能**再次**超过 25%（上限是「先夹后归一」的一次性口径，不是迭代上限）：
    多成员同时触顶时各自按夹后的合计分摊。只有一个成员时它也必然记为 `capped=True`（原始值
    100% > 25% 的上限），这是该口径的字面结果。
    """
    positive = {key: float(weight) for key, weight in raw.items() if weight > 0}
    total = sum(positive.values())
    if total <= 0:
        return {}
    cap = WEIGHT_CAP * total
    clipped = {key: min(weight, cap) for key, weight in positive.items()}
    clipped_total = sum(clipped.values())
    if clipped_total <= 0:  # pragma: no cover - 正权重夹后不可能为 0，除零护栏
        return {}
    return {key: (weight / clipped_total, positive[key] > cap) for key, weight in clipped.items()}


def _build_index(obs: Mapping[int, Sequence[tuple[str, float, int]]], members: Iterable[int]) -> _IndexPoints:
    """把「成员 → 逐日 `(date, average, volume)`」链式累乘成指数。

    `obs` 的每个成员序列必须按日期升序。算法见模块 docstring 第 1~5 条；
    只有「当日有成交均价 + 参考价可用 + 通过准入」的成员参与当日加权中位数。
    """
    member_ids = sorted({int(m) for m in members})
    #: 日期串 → ordinal 缓存：一轮里同一日期被 N 个成员重复解析（14,218 个 CPI 成员 × ~150 行），
    #: 而不同日期串只有 ~220 个；实测 `date.fromisoformat` 调用从 ~2M 次降到 ~220 次。
    ordinal_cache: dict[str, int] = {}
    day_rows: dict[str, list[tuple[int, int]]] = {}
    turnovers: dict[int, list[float]] = {}
    returns: dict[int, list[float | None]] = {}
    windows: dict[int, tuple[list[float], list[int]]] = {}
    #: 该成员**完全没有成交量**（全服统一价品种）→ 只按覆盖天数准入、权重等权
    price_only: dict[int, bool] = {}

    for tid in member_ids:
        rows = list(obs.get(tid) or [])
        if len(rows) < 2:
            continue  # 单点算不出收益，也无法构成指数
        ords: list[int] = []
        for row in rows:
            ordinal = ordinal_cache.get(row[0])
            if ordinal is None:
                ordinal = date.fromisoformat(row[0]).toordinal()
                ordinal_cache[row[0]] = ordinal
            ords.append(ordinal)
        avgs = [float(row[1]) for row in rows]
        turns = [float(row[1]) * float(row[2]) for row in rows]

        member_returns: list[float | None] = [None]
        for i in range(1, len(rows)):
            gap_ok = ords[i] - ords[i - 1] <= RETURN_GAP_DAYS
            base = avgs[i - 1]
            member_returns.append(_pkg.clamp_return(avgs[i] / base - 1.0) if gap_ok and base > 0 else None)

        # 每行的「往前 REBALANCE_DAYS 个日历天（含当日）」成交额与覆盖天数：双指针 + 前缀和
        prefix = [0.0]
        for turn in turns:
            prefix.append(prefix[-1] + turn)
        win_turn = [0.0] * len(rows)
        win_cov = [0] * len(rows)
        left = 0
        for i in range(len(rows)):
            while ords[i] - ords[left] >= REBALANCE_DAYS:
                left += 1
            win_turn[i] = prefix[i + 1] - prefix[left]
            win_cov[i] = i + 1 - left

        turnovers[tid] = turns
        returns[tid] = member_returns
        windows[tid] = (win_turn, win_cov)
        # 整条序列**没有任何成交量**的品种（当前只有 PLEX 走 `global_price_daily` 兜底时会这样：
        # 那张表只有价、没有成交）→ 成交额权重恒为 0，会被下面的「成交额门槛」整条筛掉。
        # 它本身就是**固定锚**，不是「按交易活跃度加权」的对象：只按覆盖天数准入、权重按等权给。
        # PLEX 的正常路径（`PLEX_REGION_ID` 的成交历史）是带 `volume` 的，不走这一支。
        price_only[tid] = not any(turns)
        for i, row in enumerate(rows):
            day_rows.setdefault(row[0], []).append((tid, i))

    points: list[dict] = []
    level: float | None = None
    last_weights: dict[int, tuple[float, bool]] = {}

    for day in sorted(day_rows):
        day_turnover = 0.0
        day_returns: dict[int, float] = {}
        raw_weights: dict[int, float] = {}
        for tid, i in day_rows[day]:
            day_turnover += turnovers[tid][i]
            ret = returns[tid][i]
            if ret is None:
                continue
            win_turn, win_cov = windows[tid]
            if price_only.get(tid):
                if win_cov[i] < MIN_COVERED_DAYS:
                    continue
                day_returns[tid] = ret
                raw_weights[tid] = 1.0
                continue
            if win_turn[i] <= MIN_TURNOVER_ISK or win_cov[i] < MIN_COVERED_DAYS:
                continue
            day_returns[tid] = ret
            raw_weights[tid] = win_turn[i]

        weights = _pkg.cap_weights(raw_weights)
        if not weights:
            continue
        aggregate = _pkg.weighted_median(
            [day_returns[tid] for tid in weights],
            [weight for weight, _capped in weights.values()],
        )
        if aggregate is None:
            continue

        # 首个可算日就是基期（100），当日收益从**下一个**指数日开始计入
        level = BASE_VALUE if level is None else level * (1.0 + aggregate)
        points.append({"date": day, "value": level, "volume": int(round(day_turnover))})
        # `weights` 每天都是新 dict、之后不再修改 → 直接留引用，避免再拷贝一份（214 天 × ~4k 项）。
        last_weights = weights

    return _IndexPoints(points=points, weights=last_weights)


def _price_change(rows: Sequence[tuple[str, float, int]], days: int) -> float | None:
    """成员自身近 `days` 个日历天的成交均价涨幅（%）—— 数据不足 → `None`。

    日期是 `YYYY-MM-DD` 的 ISO 串，**字典序即时间序**，直接比字符串（不逐行 `fromisoformat`）。
    """
    if len(rows) < 2:
        return None
    cutoff = (date.fromisoformat(rows[-1][0]) - timedelta(days=days)).isoformat()
    base: float | None = None
    for item in rows:
        if item[0] > cutoff:
            break
        base = float(item[1])
    if base is None or base <= 0:
        return None
    return (float(rows[-1][1]) / base - 1.0) * 100.0


def _last_price(rows: Sequence[tuple[str, float, int]], anchor: date | None) -> float | None:
    """成员在 `anchor` 日（含）之前**最近一次**成交均价；没有可用观测 → `None`（不用 0 冒充）。

    `rows` 按日期升序，日期是 ISO 串 → 直接比字符串（不逐行解析）。
    """
    if anchor is None:
        return None
    limit = anchor.isoformat()
    last: float | None = None
    for day, average, _volume in rows:
        if day > limit:
            break
        last = float(average)
    return last


def _weights_at(
    obs: Mapping[int, Sequence[tuple[str, float, int]]],
    members: Iterable[int],
    anchor: date,
) -> dict[int, tuple[float, bool]]:
    """以 `anchor` 为最后一天，算成员表用的 30 天成交额权重（准入 + 25% 上限 + 归一化）。

    `rows` 按日期升序、日期是 ISO 串 → 用字符串边界比较并提前 `break`（不逐行解析）。
    """
    last = anchor.isoformat()
    first = (anchor - timedelta(days=REBALANCE_DAYS - 1)).isoformat()
    raw: dict[int, float] = {}
    for tid in members:
        covered = 0
        turnover = 0.0
        for day, average, volume in obs.get(tid) or []:
            if day < first:
                continue
            if day > last:
                break
            covered += 1
            turnover += float(average) * float(volume)
        if turnover > MIN_TURNOVER_ISK and covered >= MIN_COVERED_DAYS:
            raw[tid] = turnover
    return _pkg.cap_weights(raw)


def _append_missing_days(
    points: list[dict],
    obs: Mapping[int, Sequence[tuple[str, float, int]]],
    members: Iterable[int],
    anchor: date,
) -> list[dict]:
    """在已物化点位后**只补缺失的指数日**（通常今天 1 个点），历史点位一棵不动。

    口径逐点对齐 :func:`_build_index`：成员日收益用「当日均价 ÷ 上一有效均价」（间隔
    > :data:`RETURN_GAP_DAYS` → 当日不参与）、权重用当日往前 :data:`REBALANCE_DAYS`
    天成交额（准入 + :data:`WEIGHT_CAP` 上限 + 归一化）、聚合用加权中位数、点位从
    `points[-1].value` 续乘。**不重跑 220 天窗口**：每成员只扫「最后点位日之前
    :data:`REBALANCE_DAYS` 天」起的行。

    `obs` 由调用方按需装载（必须覆盖到缺口的窗口，见 :func:`_resolve_points`）。
    """
    if not points:
        return list(points)
    last_date = str(points[-1]["date"])
    level = float(points[-1]["value"])
    window_start = (date.fromisoformat(last_date) - timedelta(days=REBALANCE_DAYS - 1)).isoformat()
    #: 缺失日 → [(tid, turn, ret, win_turn, win_cov, price_only)]
    day_rows: dict[str, list[tuple[int, float, float | None, float, int, bool]]] = {}
    ordinal_cache: dict[str, int] = {}
    for raw_tid in members:
        tid = int(raw_tid)
        rows = list(obs.get(tid) or [])
        if len(rows) < 2:
            continue
        turns = [float(row[1]) * float(row[2]) for row in rows]
        price_only = not any(turns)
        # 窗口起点所在行（再往前留一行做「上一观测」基数）
        start = len(rows)
        for idx, row in enumerate(rows):
            if row[0] >= window_start:
                start = idx
                break
        start = max(start - 1, 0)
        if start >= len(rows) - 1:
            continue
        window_rows = rows[start:]
        ords: list[int] = []
        for row in window_rows:
            ordinal = ordinal_cache.get(row[0])
            if ordinal is None:
                ordinal = date.fromisoformat(row[0]).toordinal()
                ordinal_cache[row[0]] = ordinal
            ords.append(ordinal)
        avgs = [float(row[1]) for row in window_rows]
        turns_w = turns[start:]
        prefix = [0.0]
        for turn in turns_w:
            prefix.append(prefix[-1] + turn)
        left = 0
        for i, row in enumerate(window_rows):
            while ords[i] - ords[left] >= REBALANCE_DAYS:
                left += 1
            if row[0] <= last_date:
                continue
            ret: float | None = None
            if i > 0 and ords[i] - ords[i - 1] <= RETURN_GAP_DAYS and avgs[i - 1] > 0:
                ret = _pkg.clamp_return(avgs[i] / avgs[i - 1] - 1.0)
            day_rows.setdefault(row[0], []).append(
                (tid, turns_w[i], ret, prefix[i + 1] - prefix[left], i + 1 - left, price_only)
            )

    appended: list[dict] = []
    for day in sorted(day_rows):
        day_turnover = 0.0
        day_returns: dict[int, float] = {}
        raw_weights: dict[int, float] = {}
        for tid, turn, ret, win_turn, win_cov, price_only in day_rows[day]:
            day_turnover += turn
            if ret is None:
                continue
            if price_only:
                if win_cov >= MIN_COVERED_DAYS:
                    day_returns[tid] = ret
                    raw_weights[tid] = 1.0
                continue
            if win_turn > MIN_TURNOVER_ISK and win_cov >= MIN_COVERED_DAYS:
                day_returns[tid] = ret
                raw_weights[tid] = win_turn
        weights = _pkg.cap_weights(raw_weights)
        if not weights:
            continue
        aggregate = _pkg.weighted_median(
            [day_returns[tid] for tid in weights],
            [weight for weight, _capped in weights.values()],
        )
        if aggregate is None:
            continue
        level = level * (1.0 + aggregate)
        appended.append({"date": day, "value": level, "volume": int(round(day_turnover))})
    return [*points, *appended]
