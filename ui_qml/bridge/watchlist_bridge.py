"""关注（价格监控）Tab 的 bridge —— QML 与 `services.watchlist_manager` 之间的唯一通道。

完整说明见 docs/dev/module-notes.md 的 ui_qml/bridge/watchlist_bridge.py 一节。
"""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot

from core.constants import HUB_NAMES, TRADE_HUB_IDS
from ui_qml.models.watchlist_qml_model import DASH, WatchlistQmlModel
from ui_qml.theme import registry as theme

__all__ = [
    "DEFAULT_RANGE_INDEX",
    "HISTORY_OFFSETS",
    "MAX_MATERIAL_SERIES",
    "RANGE_LABELS",
    "RANGE_OPTIONS",
    "SORT_MODES",
    "WatchlistBridge",
    "bom_nodes",
    "chart_points",
    "comparison_rows",
    "load_materials",
    "nearest_price",
    "read_history",
    "read_snapshots",
    "rise_pct",
    "sort_rows",
]

#: 价格变化的轮询间隔（对齐 Widgets 版的 60s）
CHECK_INTERVAL_MS = 60_000

_HUBS = list(TRADE_HUB_IDS.keys())

#: 左侧列表的排序模式（`sortIndex` 的取值，QML 直接显示）
SORT_MODES = ("添加时间", "涨幅", "阈值触发")

#: 右侧对比表的历史档位（**日历天**；不做「1 年前」——写入按 180 天裁剪）
HISTORY_OFFSETS = (30, 90, 180)

#: 档位取数容差：目标日 ± 这么多天内有记录才算「那天前后有价」。
#: 冷门物品几个月没成交时，不拿更早的记录冒充「30 天前」——那会算出一个假跌幅。
HISTORY_TOLERANCE_DAYS = 15

#: 折线窗口（天）
CHART_DAYS = 180

#: 折线图的时间粒度（`rangeIndex` 的下标）。与大盘页（`market_pulse_bridge`）同构，
#: 但**本桥自己持有**这份状态，不 import 它的常量 —— 两个页面的粒度互不影响。
#: 切粒度只切已装配好的点，不重读 DB、不发 ESI。
RANGE_OPTIONS: tuple[int, ...] = (7, 30, 90, CHART_DAYS)
RANGE_LABELS: tuple[str, ...] = ("近 7 天", "近 30 天", "近 90 天", "近 180 天")
#: 默认 180 天（与 `CHART_DAYS` 的加载窗口一致）
DEFAULT_RANGE_INDEX = 3

#: BOM 逐级展开的默认层级（0 = 本物品，1 = 直接材料，2 = 二级材料）
MATERIAL_DEPTH = 2

#: 材料折线最多画几条（表里不受限，折线多了读不出来）
MAX_MATERIAL_SERIES = 8

#: 材料折线调色板 —— 只从 theme registry 取（铁律：颜色不许写字面量）
_SERIES_TOKENS = (
    "ACCENT_ORANGE",
    "ACCENT_GREEN",
    "ACCENT_PURPLE",
    "ACCENT_RED",
    "ACCENT_YELLOW",
    "ACCENT_CYAN",
)

#: 一次 SQL 里 `IN (...)` 的参数个数上限（SQLite 变量上限的保守取值，与 price_history 同口径）
_SQL_PARAM_CHUNK = 900


# ════════════════════════════════════════════════════════════
#  纯函数（排序 / 对比表 / 折线取点）—— 无 DB、无 Qt，可直接测
# ════════════════════════════════════════════════════════════


def _num(value: Any) -> float | None:
    """价格取数：None / 非数 / ≤0 都算「没有」。

    挂单价 0 的含义是**没有挂单**，不是「卖 0 ISK」，所以按缺失处理（显示 `—`）。
    """
    if value is None:
        return None
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out > 0 else None


def _fmt_price(value: float | None) -> str:
    return DASH if value is None else f"{value:,.2f}"


def _fmt_delta(value: float | None) -> str:
    return DASH if value is None else f"{value:+,.2f}"


def _fmt_pct(value: float | None) -> str:
    return DASH if value is None else f"{value:+.1f}%"


def _tid(row: dict[str, Any]) -> int:
    try:
        return int(row.get("type_id") or 0)
    except (TypeError, ValueError):
        return 0


def rise_pct(row: dict[str, Any]) -> float | None:
    """「加入以来涨幅」（%）：当前卖挂单价相对 `added_price` 的变化。

    任一缺失 → None（显示 `—`）。`added_price` 是 WP1 迁移加的列；迁移还没跑、
    或加入时价格库里没有该物品 → 该键为 None，**不拿 0 冒充**。
    """
    cur = _num(row.get("sell_price"))
    base = _num(row.get("added_price"))
    if cur is None or base is None:
        return None
    return (cur - base) / base * 100.0


def _triggered(row: dict[str, Any]) -> bool:
    """阈值是否触发（与模型行底色、状态栏计数同口径）。"""
    buy_thresh = row.get("buy_threshold")
    sell_thresh = row.get("sell_threshold")
    buy_price = row.get("buy_price")
    sell_price = row.get("sell_price")
    return bool(
        (buy_thresh is not None and buy_price and buy_price <= buy_thresh)
        or (sell_thresh is not None and sell_price and sell_price >= sell_thresh)
    )


def _short_date(value: str) -> str:
    """`2026-10-05` → `10-05`（K 线横轴标签）。"""
    return value[5:] if len(value) >= 10 and value[4] == "-" else value


def _empty_kline() -> dict[str, Any]:
    return {
        "typeId": 0,
        "name": "",
        "dates": [],
        "candles": [],
        "xLabels": [],
        "refLines": [],
        "sellPriceText": DASH,
        "buyPriceText": DASH,
        "addedPriceText": DASH,
        "chgFromAddedText": DASH,
        "chgFromAddedToken": "",
        "buyThresholdText": DASH,
        "sellThresholdText": DASH,
        "buyThresholdVal": 0.0,
        "sellThresholdVal": 0.0,
    }


def _dist_to_buy_text(buy_price: float | None, buy_thresh: float | None) -> str:
    """距离进料买价提醒线的文案（如 `-3.2% 触发` 或 `已触及`）。"""
    if buy_thresh is None or buy_price is None:
        return ""
    if buy_price <= buy_thresh:
        return "已触及"
    pct = (buy_thresh - buy_price) / buy_price * 100.0
    return f"{pct:+.1f}% 触发"


def _dist_to_sell_text(sell_price: float | None, sell_thresh: float | None) -> str:
    """距离出货止盈卖价线的文案（如 `+5.4% 触发` 或 `已触及`）。"""
    if sell_thresh is None or sell_price is None:
        return ""
    if sell_price >= sell_thresh:
        return "已触及"
    pct = (sell_thresh - sell_price) / sell_price * 100.0
    return f"{pct:+.1f}% 触发"


def sort_rows(
    rows: list[dict[str, Any]],
    mode: int,
    rise: dict[int, float | None] | None = None,
) -> list[dict[str, Any]]:
    """左列表的三种排序；**稳定排序**，键缺失的一律排最后并保持原有相对顺序。

    - `0` 添加时间（新 → 旧；`created_at` 缺失视为最早）
    - `1` 涨幅（高 → 低；涨幅来自 `rise` = `{type_id: pct}`，算不出排最后）
    - `2` 阈值触发（触发的在前，组内按添加时间新 → 旧）
    """
    items = list(rows)
    index = int(mode)
    if index == 1:
        table = rise or {}

        def _rise_key(row: dict[str, Any]) -> tuple[bool, float]:
            value = table.get(_tid(row))
            return (value is None, -(value if value is not None else 0.0))

        return sorted(items, key=_rise_key)
    if index == 2:
        # 两趟稳定排序：先按时间新→旧，再把触发的整组提到前面（组内保持时间序）
        by_time = sorted(items, key=lambda r: str(r.get("created_at") or ""), reverse=True)
        return sorted(by_time, key=lambda r: not _triggered(r))
    return sorted(items, key=lambda r: str(r.get("created_at") or ""), reverse=True)


def nearest_price(
    points: Iterable[tuple[str, float]],
    offset: int,
    today: date | None = None,
) -> float | None:
    """序列里「`offset` 天前 ± `HISTORY_TOLERANCE_DAYS` 天」内**离目标最近**的一条价。

    窗口里没有记录 → None（显示 `—`）。
    """
    target = (today or date.today()) - timedelta(days=int(offset))
    best: tuple[int, float] | None = None
    for day, value in points:
        try:
            day_date = date.fromisoformat(str(day)[:10])
        except ValueError:
            continue
        gap = abs((day_date - target).days)
        if gap <= HISTORY_TOLERANCE_DAYS and (best is None or gap < best[0]):
            best = (gap, float(value))
    return best[1] if best else None


def history_anchors(
    points: list[tuple[str, float, int]],
    today: date | None = None,
) -> dict[int, float | None]:
    """`{档位: 该档位的成交均价}` —— 取 `price_history` 里各档位的最近记录。

    查不到 → None（`—`）。
    """
    pairs = [(str(day), float(average)) for day, average, _volume in points]
    return {offset: nearest_price(pairs, offset, today) for offset in HISTORY_OFFSETS}


def comparison_rows(
    cur: float | None,
    added: float | None,
    ago: dict[int, float | None],
) -> list[dict[str, Any]]:
    """价格对比表的 5 行：当前 / 加入时 / 30 / 90 / 180 天前。

    每行给 `text`（价格）+ `deltaText`（相对**当前**的绝对值）+ `pctText`（相对当前的 %）。
    「当前」行自身、以及任一缺失的单元格一律 `—`（**不用 0 冒充**）。
    """
    items: list[dict[str, Any]] = [
        {"label": "当前", "caliber": "挂单价", "price": cur},
        {"label": "加入时", "caliber": "挂单价", "price": added},
    ]
    items += [
        {"label": f"{offset} 天前", "caliber": "成交均价", "price": ago.get(offset)} for offset in HISTORY_OFFSETS
    ]
    rows: list[dict[str, Any]] = []
    for item in items:
        price = item["price"]
        delta: float | None = None
        pct: float | None = None
        if price is not None and cur is not None and price != cur:
            delta = cur - price
            pct = delta / price * 100.0
        rows.append(
            {
                **item,
                "text": _fmt_price(price),
                "deltaText": _fmt_delta(delta),
                "pctText": _fmt_pct(pct),
                # 数值一并给 QML：涨跌染色要判正负（字符串判号是坏味道）
                "delta": delta,
                "pct": pct,
            }
        )
    return rows


def _points_view(
    rows: Iterable[tuple[str, float, int]],
) -> tuple[list[str], list[dict[str, float]], list[dict[str, float]]]:
    """`(横轴日期, 成交均价点, 成交量点)` —— 同一批记录，两条线共用一个横轴。

    `x` 是序号：`FLineChart` 按序号均匀铺开（不看 x 的值）。
    """
    labels: list[str] = []
    price: list[dict[str, float]] = []
    volume: list[dict[str, float]] = []
    for day, average, vol in rows:
        index = len(labels)
        labels.append(str(day)[:10])
        price.append({"x": index, "y": float(average)})
        volume.append({"x": index, "y": float(vol or 0)})
    return labels, price, volume


def chart_points(
    points: list[tuple[str, float, int]],
    days: int = CHART_DAYS,
    today: date | None = None,
) -> tuple[list[str], list[dict[str, float]], list[dict[str, float]]]:
    """`(横轴日期, 成交均价点, 成交量点)` —— 同一批记录，两条线共用一个横轴。

    两段窗口，**顺序不能反**：

    1. 先按 `CHART_DAYS` 天（**日历天**）裁掉更早的记录 —— 折线的加载窗口；
    2. 再取最后 `days` 个**交易日**（= 有记录的日子）—— 时间粒度「近 7/30/90/180 天」的口径。

    第 2 步按点数、不按日历天：冷门物品几个月才有一条记录，按日历天切会把「近 7 天」
    切成 0~1 个点，图上看不出走势（材料快照更是只有「更新价格」那天才有）。
    """
    end = today or date.today()
    start = (end - timedelta(days=CHART_DAYS - 1)).isoformat()
    stop = end.isoformat()
    window = [row for row in points if start <= str(row[0])[:10] <= stop]
    return _points_view(window[-max(1, int(days)) :])


def bom_nodes(tree: Any, max_depth: int = MATERIAL_DEPTH) -> list[dict[str, Any]]:
    """`services.bom_expander.expand_bom` 的树 → `[{typeId, name, level, qty}]`（广序）。

    `level`：0 = 本物品本身，1 = 直接材料，2 = 二级材料。

    BOM 是 DAG（同一物品在多个父项/层级下出现），这里**按 typeId 合并**：
    取最浅的层级、数量求和 —— 表格与折线都按物品聚合，不按出现次数重复。
    """
    if tree is None:
        return []
    merged: dict[int, dict[str, Any]] = {}
    order: list[int] = []
    queue: deque[Any] = deque([tree])
    while queue:
        node = queue.popleft()
        level = int(getattr(node, "depth", 0) or 0)
        if level > int(max_depth):
            continue
        type_id = int(getattr(node, "type_id", 0) or 0)
        quantity = float(getattr(node, "quantity", 0.0) or 0.0)
        if type_id:
            item = merged.get(type_id)
            if item is None:
                merged[type_id] = {
                    "typeId": type_id,
                    "name": str(getattr(node, "name", "") or ""),
                    "level": level,
                    "qty": quantity,
                }
                order.append(type_id)
            else:
                item["level"] = min(int(item["level"]), level)
                item["qty"] = float(item["qty"]) + quantity
        for child in getattr(node, "children", None) or []:
            queue.append(child)
    return [merged[tid] for tid in order]


# ════════════════════════════════════════════════════════════
#  读库（market.db 只读；表不存在 / 查不到一律 `[]`）
# ════════════════════════════════════════════════════════════


def _market_db():
    from core.container import get_container

    return get_container().db


def read_history(type_id: int, region_id: int) -> list[tuple[str, float, int]]:
    """`price_history` 的 `(date, average, volume)` 升序；表不存在 / 查不到 → `[]`。

    实现已抽到 `services.price_history.read_history`（供后续大盘桥复用同一份 SQL），
    这里保留同名包装：本文件的调用点与测试都按 `watchlist_bridge.read_history` 引用/打桩。
    函数内惰性 import，不改变本模块的模块级 import 图。
    """
    from services.price_history import read_history as _read

    return _read(type_id, region_id)


def read_snapshots(
    type_ids: Iterable[int],
    region_id: int,
    days: int = CHART_DAYS,
    today: date | None = None,
) -> dict[int, list[tuple[str, float]]]:
    """`{type_id: [(date, 挂单价)]}` —— 来自 `market_volume_snapshots`（升序，仅保留 > 0）。"""
    from services.bridge_queries import read_market_snapshots

    return read_market_snapshots(
        _market_db(),
        type_ids,
        region_id,
        days=days,
        today=today,
        chunk_size=_SQL_PARAM_CHUNK,
    )


def load_materials(
    type_id: int,
    region_id: int,
    max_depth: int = MATERIAL_DEPTH,
    today: date | None = None,
) -> dict[str, Any]:
    """BOM 逐级展开（默认 2 级）+ 材料挂单价 → 材料表与归一化折线的载荷。

    返回 `{"rows": [...], "series": [...], "hint": str}`：

    - `rows`：**全部**节点（本物品 + 各级材料），供右侧表格显示绝对值；
    - `series`：最多 `MAX_MATERIAL_SERIES` 条，供 `FLineChart` 以 `normalize: true` 叠加
      （归一化在组件里做，见 `FLineChart.valuesOf`），排序为「本物品在前，其余按用量 × 挂单价降序」；
    - 每个 `series[i].points[k]` 的 `y` 是**绝对值挂单价**（基期 100 由组件算），`x` 是序号。

    ⚠️ **有意同步执行**：2 级展开只有几十个节点，`expand_bom` 的定价查询很轻；
    真正贵的「拉历史」不在页面里做（在「更新价格」流程里）。
    """
    from services.bom_expander import expand_bom

    expanded = expand_bom(
        type_id=int(type_id),
        quantity=1,
        bp_me=0,
        # `expand_bom` 要的是贸易中心名（不是 region_id）；查不到就退回列表第一个（Jita）
        price_hub=HUB_NAMES.get(int(region_id), _HUBS[0]),
        price_type="sell",
        max_depth=max(1, int(max_depth)),
    )
    nodes = bom_nodes(expanded.get("tree"), max_depth)
    snaps = read_snapshots([node["typeId"] for node in nodes], region_id, today=today)

    picked: list[dict[str, Any]] = []
    for node in nodes:
        points = snaps.get(int(node["typeId"])) or []
        price = points[-1][1] if points else None
        picked.append(
            {
                "node": node,
                "points": points,
                "price": price,
                "ago": nearest_price(points, 30, today),
            }
        )

    rows: list[dict[str, Any]] = []
    for item in picked:
        price = item["price"]
        ago = item["ago"]
        pct = (price - ago) / ago * 100.0 if price is not None and ago else None
        rows.append(
            {
                "name": item["node"]["name"],
                "typeId": int(item["node"]["typeId"]),
                "level": int(item["node"]["level"]),
                "indent": int(item["node"]["level"]) * 12,
                "qtyText": f"{float(item['node']['qty']):,.0f}",
                "priceText": _fmt_price(price),
                "agoText": _fmt_price(ago),
                "pctText": _fmt_pct(pct),
                "pct": pct,
                "caliber": "挂单价",
            }
        )

    chartable = [item for item in picked if item["points"]]
    # 本物品先（level 0），其余按「用量 × 挂单价」降序：钱最多的先画
    chartable.sort(
        key=lambda item: (
            int(item["node"]["level"]) != 0,
            -float(item["price"] or 0.0) * float(item["node"]["qty"]),
        )
    )
    shown = chartable[:MAX_MATERIAL_SERIES]
    series: list[dict[str, Any]] = []
    for index, item in enumerate(shown):
        token = "PRIMARY" if int(item["node"]["level"]) == 0 else _SERIES_TOKENS[(index - 1) % len(_SERIES_TOKENS)]
        series.append(
            {
                "label": str(item["node"]["name"]),
                "color": theme.token_color(token),
                "points": [{"x": k, "y": float(value)} for k, (_day, value) in enumerate(item["points"])],
            }
        )

    omitted = len(chartable) - len(shown)
    hint = f"口径：挂单价（market_volume_snapshots 当日快照）。BOM 逐级展开 {int(max_depth)} 级，共 {len(rows)} 项"
    if omitted > 0:
        hint += f"；折线只画 {len(shown)} 条（用量 × 挂单价前 {MAX_MATERIAL_SERIES}），其余 {omitted} 项见下表"
    if not chartable:
        hint += "；本地还没有这些物品的挂单快照（先「更新价格」）"
    return {"rows": rows, "series": series, "hint": hint}


# ════════════════════════════════════════════════════════════
#  桥
# ════════════════════════════════════════════════════════════


class WatchlistBridge(QObject):
    """关注（价格监控）Tab 的 QML 后端。"""

    rowsChanged = Signal()
    suggestChanged = Signal()
    editorChanged = Signal()  # 顶部「搜索物品 / 备注 / 区域」这一组
    detailChanged = Signal()  # 右侧详情（选中行 + 对比表 + 主物品折线）
    materialsChanged = Signal()  # 右侧「显示制造材料」的表与归一化折线
    sortChanged = Signal()
    rangeChanged = Signal()  # 折线图时间粒度（近 7/30/90/180 天）
    alertsChanged = Signal()
    alertTriggered = Signal(str, str)  # (title, message)
    klineChanged = Signal()

    def __init__(self, shell: object | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        from services.watchlist_manager import init_db

        init_db()
        self._shell = shell
        self._model = WatchlistQmlModel()
        self._price_changes: dict[tuple[int, int], dict] = {}
        self._triggered_alerts: list[dict[str, Any]] = []

        self._search_text = ""
        self._suggestions: list[dict] = []
        self._selected_type_id: int | None = None
        self._selected_name = ""
        self._region_index = 0
        self._note = ""

        # ── 右详情侧状态 ──
        self._sort_index = 0
        self._selected_row = -1
        #: 选中项的 `watchlist_items.id` —— 刷新/排序后按它重新定位（行号会变）
        self._selected_id: int | None = None
        self._detail: dict[str, Any] = {"valid": False, "rows": []}
        self._selected_kline: dict[str, Any] = _empty_kline()
        self._kline_range_days: int = 180
        self._kline_raw_cache: dict[tuple[int, int], tuple[float, dict[str, Any]]] = {}
        self._last_cache_gen: int = -1
        self._history_cache: dict[tuple[int, int], tuple[float, list[tuple[str, float, int]]]] = {}
        self._chart_labels: list[str] = []
        self._price_series: list[dict] = []
        self._volume_series: list[dict] = []
        #: 折线图时间粒度（下标进 `RANGE_OPTIONS`）+ **已装配好的**历史点
        #: （切粒度只在这上面切尾，不重读 `price_history`）
        self._range_index = DEFAULT_RANGE_INDEX
        self._history_points: list[tuple[str, float, int]] = []
        self._base_note = ""
        self._show_materials = False
        self._material_rows: list[dict] = []
        self._material_series: list[dict] = []
        #: 材料序列的原始（绝对值）形态 —— 切粒度只切它，不重跑 BOM 展开/取价
        self._material_series_raw: list[dict] = []
        self._material_base_note = ""
        self._material_hint = ""

        self._suggest_worker: QObject | None = None
        self._suggest_gen = 0
        self._suggest_timer = QTimer(self)
        self._suggest_timer.setSingleShot(True)
        self._suggest_timer.setInterval(150)
        self._suggest_timer.timeout.connect(self._fire_suggest_worker)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.checkPriceChanges)
        #: 页面是否处于前台可见态；仅前台或显式刷新时才跑 60s 价格变化检测
        self._is_active = False
        #: 关机收尾标记（见 `shutdown`）：已排队的 timeout 事件可能还会到，到了就跳过
        self._shutting_down = False

        self._remove_theme_listener = theme.add_theme_listener(self._on_theme_changed)
        # 归属：页面 bridge 没有 QObject 父对象，外壳 `deleteLater()` 带不走它 —— 把
        # 「外壳析构」也接成收尾触发点。两条都要接：`build_qml_page` 接的是**页面 Item**
        # 销毁，而外壳析构时子对象的销毁顺序并不保证在 bridge 死之前
        # （2026-10-05 整档实测：外壳的 `ShellWindowBridge` 已析构、本桥还在轮询）。
        if isinstance(shell, QObject):
            shell.destroyed.connect(self.shutdown)
        self.refresh()

    # ── 关机收尾 ──────────────────────────────────────────────

    def shutdown(self) -> None:
        """页面/外壳销毁时收尾 —— **必须有**，否则本桥的常驻定时器会打已销毁的外壳。

        为什么会有这个坑：页面 bridge 是 `registry.build_qml_page` 造出来直接塞进 QML
        context 的，**没有 QObject 父对象**（context property 不接管所有权，同
        `PageHost` 里那段说明）。于是外壳被 `deleteLater()` 掉时它不会跟着死，而
        `self._timer` 每 60 秒就会 `checkPriceChanges → refresh → _push_status` →
        `shell.set_status(...)` —— 外壳的 `ShellWindowBridge` 已经随窗口析构了，于是：

            RuntimeError: Signal source has been deleted   （随后访问违例）

        2026-10-05 整档 `-m ui` 就是这么崩的。触发点由 `build_qml_page` 统一接在
        页面 Item 的 `destroyed` 上（`ShellWindow.closeEvent` 那条路只覆盖「关窗」，
        覆盖不到 `deleteLater()`）。
        """
        self._shutting_down = True
        self._timer.stop()
        remover = getattr(self, "_remove_theme_listener", None)
        if callable(remover):
            remover()
            self._remove_theme_listener = None
        worker = self._suggest_worker
        if worker is not None:
            from ui_qml.workers.lifecycle import drop_worker

            drop_worker(worker)
            self._suggest_worker = None

    def set_active(self, active: bool) -> None:
        """前台可见时才启用 60s 价格变化轮询，切离后暂停以省去无效全库查询。"""
        if self._shutting_down:
            return
        self._is_active = bool(active)
        if self._is_active:
            if not self._timer.isActive():
                self._timer.start(CHECK_INTERVAL_MS)
        else:
            if self._timer.isActive():
                self._timer.stop()

    # ── 列表 ──────────────────────────────────────────────────

    model = Property(QObject, lambda self: self._model, constant=True)

    @Property(list, constant=True)
    def columns(self) -> list[dict]:
        """列定义（标题 + 宽度）—— 单一来源在 `watchlist_view.COLUMNS`。"""
        from ui_qml.models.watchlist_models import COLUMNS

        return [{"title": title, "width": width} for title, width in COLUMNS]

    countText = Property(str, lambda self: f"共 {self._model.rowCount()} 项", notify=rowsChanged)

    #: 左侧窄列表的行卡片（`ListView` 用 JS 数组模型 —— 本仓既有做法）；
    #: 每次求值现算，`rowsChanged`（刷新/排序/换主题）一响 QML 就会重读
    listRows = Property(list, lambda self: self._model.list_rows(), notify=rowsChanged)

    @Property(list, constant=True)
    def sortOptions(self) -> list[str]:
        return list(SORT_MODES)

    sortIndex = Property(int, lambda self: self._sort_index, notify=sortChanged)

    def _row(self, row: int) -> dict[str, Any] | None:
        items = self._model._rows
        if not 0 <= int(row) < len(items):
            return None
        return items[int(row)]

    @Slot()
    def refresh(self) -> None:
        from services.watchlist_manager import get_watchlist

        self._kline_raw_cache.clear()
        self._history_cache.clear()
        rows = get_watchlist()
        # 涨幅按 `added_price` 算好塞进行里：左列表的「涨幅」列与排序共用同一份，不两处各算
        rise = {_tid(row): rise_pct(row) for row in rows}
        for row in rows:
            row["rise_text"] = _fmt_pct(rise.get(_tid(row)))
            buy_p = _num(row.get("buy_price"))
            sell_p = _num(row.get("sell_price"))
            buy_t = _num(row.get("price_threshold_buy") if "price_threshold_buy" in row else row.get("buy_threshold"))
            sell_t = _num(
                row.get("price_threshold_sell") if "price_threshold_sell" in row else row.get("sell_threshold")
            )
            row["distToBuyText"] = _dist_to_buy_text(buy_p, buy_t)
            row["distToSellText"] = _dist_to_sell_text(sell_p, sell_t)
            try:
                raw_spread = row.get("min_net_spread_pct")
                row["minNetSpreadPct"] = float(raw_spread) if raw_spread not in (None, "") else 0.0
            except (TypeError, ValueError):
                row["minNetSpreadPct"] = 0.0
        self._model.set_rows(sort_rows(rows, self._sort_index, rise))
        self.rowsChanged.emit()
        self._reselect()
        self.detailChanged.emit()
        # 若当前已加载某物品 K 线，刷新后同步更新其参考线与实时价
        cur_tid = int(self._selected_kline.get("typeId") or 0)
        if cur_tid > 0:
            self.loadItemKlineByTypeId(cur_tid)
        self._push_status()

    def _reselect(self) -> None:
        """刷新（含 60 秒轮询、排序、增删）后按 watch id 重新定位选中行。

        **按 id 不按行号**：排序一换、轮询一刷，行号就变了。
        """
        row = -1
        if self._selected_id is not None:
            for index, item in enumerate(self._model._rows):
                if item.get("id") == self._selected_id:
                    row = index
                    break
        self._selected_row = row
        if row < 0:
            self._selected_id = None
            self._clear_detail()
        else:
            self._load_detail()

    @Slot(int)
    def selectRow(self, row: int) -> None:
        """选中左列表某一行 → 加载右侧详情（对比表 + 主物品折线）。"""
        item = self._row(row)
        self._selected_row = -1 if item is None else int(row)
        self._selected_id = None if item is None else int(item.get("id") or 0)
        self._load_detail()
        # 勾着「显示制造材料」时换物品要跟着换材料；没勾就什么都不做（省一次 BOM 展开）
        self._load_materials()
        self.detailChanged.emit()

    @Slot(int)
    def setSortIndex(self, index: int) -> None:
        index = int(index)
        if not 0 <= index < len(SORT_MODES) or index == self._sort_index:
            return
        self._sort_index = index
        self.sortChanged.emit()
        self.refresh()

    def _push_status(self) -> None:
        # 已收尾（页面/外壳销毁）就什么都不做：排队的 timeout 可能比 `stop()` 晚到
        if self._shutting_down:
            return
        setter = getattr(self._shell, "set_status", None)
        if not callable(setter):
            return
        count = self._model.rowCount()
        triggered = 0
        for row in self._model._rows:
            buy_thresh = row.get("buy_threshold")
            sell_thresh = row.get("sell_threshold")
            buy_price = row.get("buy_price")
            sell_price = row.get("sell_price")
            if buy_thresh is not None and buy_price and buy_price <= buy_thresh:
                triggered += 1
            elif sell_thresh is not None and sell_price and sell_price >= sell_thresh:
                triggered += 1
        msg = f"关注列表: {count} 项"
        if triggered:
            msg += f", {triggered} 项触发提醒"
        if self._price_changes:
            msg += f", {len(self._price_changes)} 项价格变化"
        setter(msg)

    # ── 顶部编辑器 ────────────────────────────────────────────

    searchText = Property(str, lambda self: self._search_text, notify=editorChanged)
    selectedName = Property(str, lambda self: self._selected_name, notify=editorChanged)
    regions = Property(list, lambda self: list(_HUBS), constant=True)
    regionIndex = Property(int, lambda self: self._region_index, notify=editorChanged)
    note = Property(str, lambda self: self._note, notify=editorChanged)
    suggestions = Property(list, lambda self: self._suggestions, notify=suggestChanged)

    @Slot(str)
    def onSearchChanged(self, text: str) -> None:
        self._search_text = str(text)
        self._suggest_gen += 1
        if len(text) < 1:
            self._suggest_timer.stop()
            self._suggestions = []
            self.suggestChanged.emit()
            return
        self._suggest_timer.start()

    def _fire_suggest_worker(self) -> None:
        if self._shutting_down or not self._search_text:
            return
        prev = self._suggest_worker
        if prev is not None and getattr(prev, "isRunning", lambda: False)():
            try:
                if hasattr(prev, "requestInterruption"):
                    prev.requestInterruption()  # type: ignore[attr-defined]
            except Exception:
                from core.logger import log

                log.debug("关注物品问 AI 调用失败", exc_info=True)
        from ui_qml.workers.watchlist_workers import SuggestionWorker

        gen = self._suggest_gen
        worker = SuggestionWorker(self._search_text, self)
        self._suggest_worker = worker
        worker.finished_signal.connect(lambda items, g=gen: self._on_suggestions(items, g))
        worker.start()

    def _on_suggestions(self, items: list, gen: int | None = None) -> None:
        if self._shutting_down or (gen is not None and gen != self._suggest_gen):
            return
        self._suggestions = [{"typeId": int(tid), "text": str(display)} for tid, display in items or []]
        self.suggestChanged.emit()

    @Slot(int)
    def pickSuggestion(self, index: int) -> None:
        if not 0 <= index < len(self._suggestions):
            return
        item = self._suggestions[index]
        self._selected_type_id = int(item["typeId"])
        self._selected_name = str(item["text"])
        self._search_text = self._selected_name
        self._suggestions = []
        self.suggestChanged.emit()
        self.editorChanged.emit()

    @Slot(int)
    def setRegionIndex(self, index: int) -> None:
        if 0 <= index < len(_HUBS) and index != self._region_index:
            self._region_index = index
            self.editorChanged.emit()

    @Slot(str)
    def setNote(self, text: str) -> None:
        self._note = str(text)

    @Slot(result=bool)
    def add(self) -> bool:
        """添加关注。没选物品时返回 False，由 QML 提示（与 Widgets 版的 warning 对应）。"""
        if self._selected_type_id is None:
            return False
        from services.watchlist_manager import add_to_watchlist

        result = add_to_watchlist(
            type_id=self._selected_type_id,
            region_id=TRADE_HUB_IDS[_HUBS[self._region_index]],
            note=self._note.strip(),
        )
        if result <= 0:
            return False

        self._search_text = ""
        self._selected_type_id = None
        self._selected_name = ""
        self._note = ""
        self._suggestions = []
        self.suggestChanged.emit()
        self.editorChanged.emit()
        self.refresh()
        return True

    # ── 删除 / 阈值 / 备注 ────────────────────────────────────

    @Slot(int)
    def removeRow(self, row: int) -> None:
        from services.watchlist_manager import remove_from_watchlist

        item = self._row(row)
        if item is None:
            return
        item_id = int(item.get("id") or 0)
        if item_id == self._selected_id:
            self._selected_row = -1
            self._selected_id = None
        remove_from_watchlist(item_id)
        self.refresh()

    @Slot(int, str, float)
    def setThreshold(self, row: int, kind: str, value: float) -> None:
        """设置买/卖价阈值；value ≤ 0 表示清除（与原版一致）。"""
        from services.watchlist_manager import update_watchlist_item

        item = self._row(row)
        if item is None:
            return
        threshold = value if value > 0 else None
        if kind == "buy":
            update_watchlist_item(item["id"], buy_threshold=threshold)
        else:
            update_watchlist_item(item["id"], sell_threshold=threshold)
        self.refresh()

    @Slot(str)
    def setRowNote(self, text: str) -> None:
        """改**选中项**的备注。

        原版只能在「添加关注」时写备注（`setNote` 那条路），事后改不了；
        右详情面板给了一个编辑框，这里补上写库。
        """
        from services.watchlist_manager import update_watchlist_item

        item = self._row(self._selected_row)
        if item is None:
            return
        update_watchlist_item(int(item.get("id") or 0), note=str(text))
        self.refresh()

    @Slot(int, result=dict)
    def rowInfo(self, row: int) -> dict:
        """给阈值弹层/右键菜单/右详情用的行信息。"""
        item = self._row(row)
        if item is None:
            return {"valid": False}
        return {
            "valid": True,
            "name": item.get("zh_name") or item.get("en_name") or "",
            "buyThreshold": item.get("buy_threshold") or 0.0,
            "sellThreshold": item.get("sell_threshold") or 0.0,
            "minNetSpreadPct": float(item.get("min_net_spread_pct") or 0.0),
            "typeId": _tid(item),
            "note": item.get("note") or "",
        }

    # ── 右详情：价格对比表 + 主物品折线 ───────────────────────

    selectedRow = Property(int, lambda self: self._selected_row, notify=detailChanged)
    detail = Property(dict, lambda self: self._detail, notify=detailChanged)
    chartLabels = Property(list, lambda self: self._chart_labels, notify=detailChanged)
    priceSeries = Property(list, lambda self: self._price_series, notify=detailChanged)
    volumeSeries = Property(list, lambda self: self._volume_series, notify=detailChanged)
    #: 折线图时间粒度：`rangeLabels` 给 QML 画分段按钮，`rangeIndex` 是当前选项
    rangeLabels = Property(list, lambda self: list(RANGE_LABELS), constant=True)
    rangeIndex = Property(int, lambda self: self._range_index, notify=rangeChanged)
    #: 图上写出来的口径 + 粒度说明（主物品这两条线是**绝对值**，材料叠加图才归一化）
    baseNote = Property(str, lambda self: self._base_note, notify=detailChanged)
    selectedKline = Property("QVariantMap", lambda self: dict(self._selected_kline), notify=klineChanged)  # type: ignore[arg-type]
    klineRangeDays = Property(int, lambda self: self._kline_range_days, notify=klineChanged)

    @Slot(int)
    def setKlineRangeDays(self, days: int) -> None:
        """切换 K 线显示窗口（30 / 90 / 180 天），纯内存切片不重查 SQLite。"""
        val = int(days or 180)
        if val not in (30, 90, 180) or val == self._kline_range_days:
            return
        self._kline_range_days = val
        item = self._row(self._selected_row)
        if item is not None:
            self._load_kline_for_item(item)
        else:
            self.klineChanged.emit()

    @Slot(int)
    def askAiItem(self, row: int) -> None:
        """把当前选中关注物品的 K 线区间、买卖价与进料/出货参考线打包发给 AI 助手分析。"""
        item = self._row(row)
        if item is None:
            return
        name = str(item.get("zh_name") or item.get("en_name") or _tid(item))
        tid = _tid(item)
        kl = self._selected_kline or {}
        sell_txt = str(kl.get("sellPriceText") or _fmt_price(_num(item.get("sell_price"))))
        buy_txt = str(kl.get("buyPriceText") or _fmt_price(_num(item.get("buy_price"))))
        added_txt = str(kl.get("addedPriceText") or _fmt_price(_num(item.get("added_price"))))
        chg_txt = str(kl.get("chgFromAddedText") or "—")
        buy_line = str(kl.get("buyThresholdText") or "未设置")
        sell_line = str(kl.get("sellThresholdText") or "未设置")
        candles = list(kl.get("candles") or [])
        span_note = f"近 {self._kline_range_days} 天（有效 {len(candles)} 个交易日）"
        hi_txt = lo_txt = "—"
        if candles:
            highs = [float(c.get("high") or c.get("close") or 0) for c in candles if c.get("high") or c.get("close")]
            lows = [float(c.get("low") or c.get("close") or 0) for c in candles if c.get("low") or c.get("close")]
            if highs:
                hi_txt = _fmt_price(max(highs))
            if lows:
                lo_txt = _fmt_price(min(lows))
        prompt = (
            f"请结合以下我当前关注的物品行情与 K 线参考线，给出进料建仓、挂单止盈与风险判断：\n"
            f"- 物品：{name} (TypeID {tid})\n"
            f"- 当前吉他卖一：{sell_txt} ISK，买一：{buy_txt} ISK\n"
            f"- 加入关注时参考价：{added_txt} ISK（较加入 {chg_txt}）\n"
            f"- 已划参考线：进料提醒线 {buy_line} / 出货止盈线 {sell_line}\n"
            f"- K 线窗口：{span_note}，区间最高 {hi_txt} / 最低 {lo_txt} ISK\n"
            f"请判断当前处于区间什么分位、我划的进料/出货线是否合理，以及具体挂单建议。"
        )
        ai_bridge = getattr(self._shell, "_ai_bridge", None)
        if ai_bridge is not None:
            if hasattr(ai_bridge, "askWithContext"):
                try:
                    ai_bridge.askWithContext(prompt, f"关注物品：{name} (TypeID {tid})")
                    return
                except Exception:
                    pass
            if hasattr(ai_bridge, "askStrategyPrompt"):
                try:
                    ai_bridge.askStrategyPrompt(prompt)
                    return
                except Exception:
                    pass
        ask_fn = getattr(self._shell, "ask_ai", None) or getattr(self._shell, "askAi", None)
        if callable(ask_fn):
            try:
                ask_fn(prompt)
                return
            except Exception:
                from core.logger import log

                log.debug("关注物品问 AI 调用失败", exc_info=True)
        ai = getattr(self._shell, "ai", None)
        if ai is not None and hasattr(ai, "sendPrompt"):
            try:
                ai.sendPrompt(prompt)
            except Exception:
                from core.logger import log

                log.debug("关注物品问 AI 调用失败", exc_info=True)

    @Slot(int)
    def loadItemKline(self, row: int) -> None:
        """按行号加载该关注物品的 180 日 K 线与锚点/阈值参考线。"""
        item = self._row(row)
        if item is None:
            self._selected_kline = _empty_kline()
            self.klineChanged.emit()
            return
        self._load_kline_for_item(item)

    @Slot(int)
    def loadItemKlineByTypeId(self, type_id: int) -> None:
        """按 type_id 查找关注物品并加载 180 日 K 线与锚点/阈值参考线。"""
        tid = int(type_id or 0)
        if tid <= 0:
            self._selected_kline = _empty_kline()
            self.klineChanged.emit()
            return
        target = next((r for r in self._model._rows if _tid(r) == tid), None)
        if target is None:
            self._selected_kline = _empty_kline()
            self.klineChanged.emit()
            return
        self._load_kline_for_item(target)

    def _load_kline_for_item(self, item: dict[str, Any]) -> None:
        type_id = _tid(item)
        region_id = int(item.get("region_id") or 0)
        try:
            from services.data_sync_service import get_cache_generation

            cur_gen = int(get_cache_generation())
            if cur_gen != self._last_cache_gen:
                self._kline_raw_cache.clear()
                self._history_cache.clear()
                self._last_cache_gen = cur_gen
        except Exception:
            pass
        cache_key = (type_id, region_id)
        now = time.monotonic()
        cached = self._kline_raw_cache.get(cache_key)
        if cached is not None and (now - cached[0]) < 300.0:
            raw = cached[1]
        else:
            raw = {}
            try:
                from services import market_chain_service

                fn = getattr(market_chain_service, "get_item_kline", None)
                if callable(fn):
                    try:
                        raw = dict(fn(type_id, region_id, days=180) or {})
                    except TypeError:
                        try:
                            raw = dict(fn(type_id, region_id=region_id, days=180) or {})
                        except TypeError:
                            raw = dict(fn(type_id, region_id) or {})
            except Exception:
                from core.logger import log

                log.exception("读取关注物品 K 线失败 type_id=%s", type_id)
                raw = {}
            if len(self._kline_raw_cache) >= 64 and cache_key not in self._kline_raw_cache:
                oldest = next(iter(self._kline_raw_cache))
                self._kline_raw_cache.pop(oldest, None)
            self._kline_raw_cache[cache_key] = (now, raw)

        all_candles = list(raw.get("candles") or [])
        all_dates = [str(d) for d in (raw.get("dates") or [c.get("date", "") for c in all_candles])]
        days = int(self._kline_range_days or 180)
        candles = all_candles[-days:] if len(all_candles) > days else all_candles
        dates = all_dates[-days:] if len(all_dates) > days else all_dates
        x_labels = [_short_date(d) for d in dates]

        buy_price = _num(item.get("buy_price"))
        sell_price = _num(item.get("sell_price"))
        added_price = _num(item.get("added_price"))
        buy_thresh = _num(
            item.get("price_threshold_buy") if "price_threshold_buy" in item else item.get("buy_threshold")
        )
        sell_thresh = _num(
            item.get("price_threshold_sell") if "price_threshold_sell" in item else item.get("sell_threshold")
        )

        # FLineChart.qml refLines 契约：[{value: real, label: string, color: color}]
        ref_lines: list[dict[str, Any]] = []
        if added_price is not None and added_price > 0:
            ref_lines.append(
                {"value": float(added_price), "label": "加入锚点", "color": theme.token_color("TEXT_SECONDARY")}
            )
        if buy_thresh is not None and buy_thresh > 0:
            ref_lines.append(
                {"value": float(buy_thresh), "label": "进料提醒线", "color": theme.token_color("ACCENT_GREEN")}
            )
        if sell_thresh is not None and sell_thresh > 0:
            ref_lines.append(
                {"value": float(sell_thresh), "label": "出货止盈线", "color": theme.token_color("ACCENT_RED")}
            )

        chg_val: float | None = None
        if sell_price is not None and added_price is not None and added_price > 0:
            chg_val = (sell_price - added_price) / added_price * 100.0
        elif candles and added_price is not None and added_price > 0:
            last_close = _num(candles[-1].get("close"))
            if last_close is not None:
                chg_val = (last_close - added_price) / added_price * 100.0

        chg_token = "" if chg_val is None or chg_val == 0 else ("ACCENT_GREEN" if chg_val > 0 else "ACCENT_RED")

        self._selected_kline = {
            "typeId": type_id,
            "name": str(item.get("zh_name") or item.get("en_name") or raw.get("name") or type_id),
            "dates": dates,
            "candles": candles,
            "xLabels": x_labels,
            "refLines": ref_lines,
            "sellPriceText": _fmt_price(sell_price),
            "buyPriceText": _fmt_price(buy_price),
            "addedPriceText": _fmt_price(added_price),
            "chgFromAddedText": _fmt_pct(chg_val),
            "chgFromAddedToken": chg_token,
            "buyThresholdText": _fmt_price(buy_thresh),
            "sellThresholdText": _fmt_price(sell_thresh),
            "buyThresholdVal": float(buy_thresh) if buy_thresh is not None else 0.0,
            "sellThresholdVal": float(sell_thresh) if sell_thresh is not None else 0.0,
        }
        self.klineChanged.emit()

    @Slot(int)
    def setRangeIndex(self, index: int) -> None:
        """切折线图的时间粒度（近 7/30/90/180 天）—— **只切已装配好的点**。

        用户口径：「如果我想看近 7 日或者近 30 天的，这个时间粒度没有筛选」。
        这里不重读 `price_history`、不重跑 BOM 展开、不发 ESI：历史点在 `_load_detail`
        里、材料序列在 `_load_materials` 里已经装配好，切粒度只是按点数切尾 + 重发信号。
        """
        index = int(index)
        if not 0 <= index < len(RANGE_OPTIONS) or index == self._range_index:
            return
        self._range_index = index
        self.rangeChanged.emit()
        self._rebuild_charts()
        self.detailChanged.emit()
        self._rebuild_material_series()
        self.materialsChanged.emit()

    def _clear_detail(self) -> None:
        self._detail = {"valid": False, "rows": []}
        self._chart_labels = []
        self._price_series = []
        self._volume_series = []
        self._history_points = []
        self._base_note = ""

    def _load_detail(self) -> None:
        """按选中行**读一次** `price_history`，装配对比表与折线（切粒度不再读库）。"""
        item = self._row(self._selected_row)
        if item is None:
            self._clear_detail()
            return
        type_id = _tid(item)
        region_id = int(item.get("region_id") or 0)
        hkey = (type_id, region_id)
        now = time.monotonic()
        hcached = self._history_cache.get(hkey)
        if hcached is not None and (now - hcached[0]) < 300.0:
            self._history_points = hcached[1]
        else:
            pts = read_history(type_id, region_id)
            if len(self._history_cache) >= 64 and hkey not in self._history_cache:
                oldest = next(iter(self._history_cache))
                self._history_cache.pop(oldest, None)
            self._history_cache[hkey] = (now, pts)
            self._history_points = pts
        self._rebuild_charts()
        self._detail = {
            "valid": True,
            "name": str(item.get("zh_name") or item.get("en_name") or type_id),
            "typeId": type_id,
            "note": str(item.get("note") or ""),
            "rows": comparison_rows(
                _num(item.get("sell_price")), _num(item.get("added_price")), history_anchors(self._history_points)
            ),
            "hasHistory": bool(self._chart_labels),
            "hint": "「加入时 / 当前」＝挂单价；「30/90/180 天前」＝成交均价（口径不同，涨跌仅作参照）",
        }

    def _rebuild_charts(self) -> None:
        """按当前**粒度**切已加载的点（不读库）→ 主物品两条折线 + 图上说明。"""
        days = RANGE_OPTIONS[self._range_index]
        labels, price, volume = chart_points(self._history_points, days)
        self._chart_labels = labels
        self._price_series = [{"label": "成交均价", "color": theme.token_color("ACCENT_CYAN"), "points": price}]
        self._volume_series = [{"label": "成交量", "color": theme.token_color("ACCENT_ORANGE"), "points": volume}]
        # 这两条线**没有归一化**（`FLineChart.normalize` 默认 false，纵轴是绝对值）——
        # 图上不许写「基期 = 100」：那是材料叠加图与大盘页的口径（如实写，别编）。
        self._base_note = f"纵轴为绝对值（未归一化）· 当前显示最近 {days} 个交易日"

    # ── 右详情：制造材料（BOM 展开 + 归一化折线） ──────────────

    showMaterials = Property(bool, lambda self: self._show_materials, notify=materialsChanged)
    materialRows = Property(list, lambda self: self._material_rows, notify=materialsChanged)
    materialSeries = Property(list, lambda self: self._material_series, notify=materialsChanged)
    materialHint = Property(str, lambda self: self._material_hint, notify=materialsChanged)
    #: 材料叠加图是**归一化**的：`FLineChart` 按每条线自己的首个（显示中的）点归一到 100
    materialBaseNote = Property(str, lambda self: self._material_base_note, notify=materialsChanged)

    @Slot(bool)
    def setShowMaterials(self, shown: bool) -> None:
        shown = bool(shown)
        if shown == self._show_materials:
            return
        self._show_materials = shown
        self._load_materials()
        self.materialsChanged.emit()

    def _load_materials(self) -> None:
        item = self._row(self._selected_row) if self._selected_row >= 0 else None
        if not self._show_materials or item is None:
            self._material_rows = []
            self._material_series = []
            self._material_series_raw = []
            self._material_base_note = ""
            self._material_hint = ""
            return
        try:
            payload = load_materials(_tid(item), int(item.get("region_id") or 0), MATERIAL_DEPTH)
        except Exception:  # 展开/取价是外部依赖（ref/bp 库、定价服务），失败不该掀翻页面
            from core.logger import log

            log.exception("BOM 材料展开失败")
            payload = {"rows": [], "series": [], "hint": "材料展开失败（详见日志）"}
        self._material_rows = list(payload.get("rows") or [])
        self._material_series_raw = list(payload.get("series") or [])
        self._rebuild_material_series()
        self._material_hint = str(payload.get("hint") or "")

    def _rebuild_material_series(self) -> None:
        """按当前**粒度**切材料序列（只切已装配的点，不重读库、不重跑 BOM 展开）。"""
        days = RANGE_OPTIONS[self._range_index]
        series: list[dict] = []
        for line in self._material_series_raw:
            points = list(line.get("points") or [])[-days:]
            # 切完重新编号：`x` 与数组下标保持一致（`FLineChart` 按序号铺开）
            series.append({**line, "points": [{"x": i, "y": float(point["y"])} for i, point in enumerate(points)]})
        self._material_series = series
        # 基期如实写：归一化用的是**每条线自己的首个显示点**，不是「加入时」价 —— 切粒度会
        # 换掉那个点，所以说明里只能写「首个显示点」，写「加入时」就是编。
        self._material_base_note = f"各线按自身首个显示点 = 100 归一化 · 当前显示最近 {days} 个交易日"

    # ── 报警雷达与阈值（M2C）────────────────────────────────────

    triggeredAlerts = Property("QVariantList", lambda self: list(self._triggered_alerts), notify=alertsChanged)  # type: ignore[arg-type]
    triggeredAlertCount = Property(int, lambda self: len(self._triggered_alerts), notify=alertsChanged)

    @Slot(int, float, float, float)
    def setThresholds(
        self,
        item_id: int,
        buy_threshold: float,
        sell_threshold: float,
        vol_ratio: float = 0.0,
    ) -> None:
        """按 watchlist item_id 设置买/卖价与量比阈值（≤0 表示清除）并刷新列表。"""
        from services import watchlist_manager

        buy_val: float | None = float(buy_threshold) if float(buy_threshold or 0.0) > 0 else None
        sell_val: float | None = float(sell_threshold) if float(sell_threshold or 0.0) > 0 else None
        vol_val: float | None = float(vol_ratio) if float(vol_ratio or 0.0) > 0 else None
        updater = getattr(watchlist_manager, "update_thresholds", None)
        if callable(updater):
            try:
                updater(
                    int(item_id),
                    buy_threshold=buy_val,
                    sell_threshold=sell_val,
                    volume_ratio_threshold=vol_val,
                )
            except TypeError:
                updater(int(item_id), buy_val, sell_val, vol_val)
        else:
            watchlist_manager.update_watchlist_item(
                int(item_id),
                buy_threshold=buy_val,
                sell_threshold=sell_val,
            )
        self.refresh()

    @Slot(int, float, float, float, float)
    def updateThresholds(
        self,
        item_id: int,
        buy_threshold: float,
        sell_threshold: float,
        vol_ratio: float = 0.0,
        min_net_spread_pct: float = 0.0,
    ) -> None:
        """更新买/卖价、量比及净价差(%)阈值（≤0 表示清除）并刷新列表。"""
        from services import watchlist_manager

        buy_val: float | None = float(buy_threshold) if float(buy_threshold or 0.0) > 0 else None
        sell_val: float | None = float(sell_threshold) if float(sell_threshold or 0.0) > 0 else None
        vol_val: float | None = float(vol_ratio) if float(vol_ratio or 0.0) > 0 else None
        spread_val: float | None = float(min_net_spread_pct) if float(min_net_spread_pct or 0.0) > 0 else None
        updater = getattr(watchlist_manager, "update_thresholds", None)
        if callable(updater):
            try:
                updater(
                    int(item_id),
                    buy_threshold=buy_val,
                    sell_threshold=sell_val,
                    volume_ratio_threshold=vol_val,
                    min_net_spread_pct=spread_val,
                )
            except TypeError:
                try:
                    updater(
                        int(item_id),
                        buy_threshold=buy_val,
                        sell_threshold=sell_val,
                        volume_ratio_threshold=vol_val,
                    )
                except TypeError:
                    updater(int(item_id), buy_val, sell_val, vol_val)
        else:
            try:
                watchlist_manager.update_watchlist_item(
                    int(item_id),
                    buy_threshold=buy_val,
                    sell_threshold=sell_val,
                    min_net_spread_pct=spread_val,
                )
            except TypeError:
                watchlist_manager.update_watchlist_item(
                    int(item_id),
                    buy_threshold=buy_val,
                    sell_threshold=sell_val,
                )
        self.refresh()

    @Slot(int, float)
    def setMinNetSpreadPct(self, item_id: int, pct: float) -> None:
        """单独设置/清除净价差(%)提醒阈值（≤0 表示清除）。"""
        from services import watchlist_manager

        spread_val: float | None = float(pct) if float(pct or 0.0) > 0 else None
        watchlist_manager.update_watchlist_item(int(item_id), min_net_spread_pct=spread_val)
        self.refresh()

    @Slot(int, int, result=str)
    def copyMultibuyById(self, type_id: int, qty: int = 1) -> str:
        """按 type_id 生成 EVE 多重购买文本（`<名称> <数量>`）并写入剪贴板。"""
        from PySide6.QtGui import QGuiApplication

        tid = int(type_id or 0)
        if tid <= 0:
            return ""
        safe_qty = max(1, int(qty or 1))
        name = ""
        for row in self._model._rows:
            if _tid(row) == tid:
                name = str(row.get("zh_name") or row.get("en_name") or row.get("name") or "").strip()
                if name:
                    break
        if not name:
            try:
                db = _market_db()
                getter = getattr(db, "get_item_name", None)
                if callable(getter):
                    name = str(getter(tid) or "").strip()
            except Exception:
                name = ""
        if not name:
            name = str(tid)
        text = f"{name} {safe_qty}"
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(text)
        setter = getattr(self._shell, "set_status", None)
        if callable(setter):
            setter(f"已复制 Multibuy：{text}")
        return text

    def _project_price_changes_for_model(self) -> dict[int, dict]:
        """为只读 WatchlistQmlModel 提供按 type_id 建键的视图，同时内部保持 (type_id, region_id) 键。"""
        return {tid: c for (tid, _rid), c in self._price_changes.items()}

    @Slot()
    def checkAlerts(self) -> None:
        """执行价格与阈值报警检测，尊重后端冷却期，更新 triggeredAlerts 并在新触发时发一次 alertTriggered。"""
        if self._shutting_down:
            return
        try:
            from services.watchlist_manager import check_price_changes

            prev_keys = {
                (
                    int(a.get("type_id") or a.get("typeId") or 0),
                    int(a.get("region_id") or 10000002),
                    str(a.get("reason") or a.get("alert_type") or ""),
                )
                for a in self._triggered_alerts
                if isinstance(a, dict)
            }
            changes = list(check_price_changes() or [])
            self._price_changes = {
                (int(c["type_id"]), int(c.get("region_id") or 10000002)): c
                for c in changes
                if isinstance(c, dict) and "type_id" in c
            }
            alerts: list[dict[str, Any]] = [
                c
                for c in changes
                if isinstance(c, dict) and (c.get("triggered") or c.get("alert_type") or c.get("reason"))
            ]
            self._triggered_alerts = alerts
            self._model.set_price_changes(self._project_price_changes_for_model())
            self._model.refresh_colors()
            self.rowsChanged.emit()
            self.alertsChanged.emit()
            new_alerts = [
                a
                for a in alerts
                if (
                    int(a.get("type_id") or a.get("typeId") or 0),
                    int(a.get("region_id") or 10000002),
                    str(a.get("reason") or a.get("alert_type") or ""),
                )
                not in prev_keys
            ]
            if new_alerts:
                first = new_alerts[0]
                title = f"市场关注预警（{len(new_alerts)} 项）"
                first_name = str(first.get("name") or first.get("type_id") or "关注物品")
                first_reason = str(first.get("reason") or first.get("alert_type") or "触发监控阈值")
                msg = f"{first_name}：{first_reason}"
                self.alertTriggered.emit(title, msg)
        except Exception:
            from core.logger import log

            log.exception("价格预警检测失败")

    # ── 价格变化轮询 ──────────────────────────────────────────

    @Slot()
    def checkPriceChanges(self) -> None:
        """定时检查价格变化（原版 `_on_price_check_timer`）。"""
        if self._shutting_down:
            return
        try:
            from services.watchlist_manager import check_price_changes

            changes = list(check_price_changes() or [])
            self._price_changes = {
                (int(c["type_id"]), int(c.get("region_id") or 10000002)): c
                for c in changes
                if isinstance(c, dict) and "type_id" in c
            }
            self._model.set_price_changes(self._project_price_changes_for_model())
            self._model.refresh_colors()
            self.rowsChanged.emit()
        except Exception:
            from core.logger import log

            log.exception("价格变化检测失败")

    def _on_theme_changed(self) -> None:
        self._model.refresh_colors()
        self.rowsChanged.emit()
        # 折线颜色是建 series 时从主题取好的字符串，切主题后重建折线颜色而不重复查 BOM
        if self._selected_row >= 0:
            self._load_detail()
            self.detailChanged.emit()
