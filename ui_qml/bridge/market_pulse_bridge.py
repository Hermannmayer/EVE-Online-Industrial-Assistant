"""市场大盘 bridge —— QML 与「指数 / 异动 / BOM 传导链」三个服务之间的唯一通道。

已拆分：
- `ui_qml/bridge/market_pulse_formatters.py`：纯格式化 / 视图 dict 装配 / 诊断文案
- `ui_qml/bridge/market_pulse_cache.py`：设置/磁盘缓存 JSON I/O、TTL 与代际守卫、LRU 缓存
- `ui_qml/bridge/market_pulse_workers.py`：6 个后台 QThread worker 与整页并行读取
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Property, QObject, QThread, Signal, Slot

from core.constants import TRADE_HUB_IDS
from core.logger import log
from core.paths import data_dir
from ui_qml.bridge import market_pulse_barometer as _barometer_mod
from ui_qml.bridge import market_pulse_cache as _cache_mod
from ui_qml.bridge import market_pulse_chains as _chains_mod
from ui_qml.bridge import market_pulse_history as _history_mod
from ui_qml.bridge import market_pulse_lp as _lp_mod
from ui_qml.bridge import market_pulse_workers as _workers_mod
from ui_qml.bridge.market_pulse_cache import (
    _CACHE_MAX_AGE_S,
    _CACHE_SCHEMA_VERSION,
    _REFRESH_TTL_S,
    CatalogSearchLRUCache,
    _cache_path,
    _current_sync_cache_generation,
    _read_settings,
    _write_settings,
)
from ui_qml.bridge.market_pulse_formatters import (
    _DASH,
    _EMPTY_ADVICE,
    _EMPTY_BAROMETER,
    _GUIDE_TEXT,
    _HUB_MIN_DAYS,
    _MEMBER_CAP,
    _MOVER_DAYS,
    _MOVER_DISPLAY_CAP,
    _TURNOVER_DAYS,
    BAROMETER_DAY_OPTIONS,
    DEFAULT_BAROMETER_DAYS,
    DEFAULT_ITEM_RANGE_INDEX,
    DEFAULT_RANGE_INDEX,
    ITEM_RANGE_DAYS,
    ITEM_RANGE_LABELS,
    RANGE_LABELS,
    RANGE_OPTIONS,
    _adv_decl_text,
    _as_float,
    _calc_sales_tax_pct,
    _card_meta,
    _card_view,
    _chg_token,
    _clamp_chart_height,
    _clamp_item_range_index,
    _clamp_range_index,
    _diagnosis,
    _divergence,
    _format_catalog_row,
    _format_data_time,
    _format_macro_sector,
    _isk_compact,
    _longest_dates,
    _member_view,
    _members_by_key,
    _mover_view,
    _pct,
    _series_views,
    _status_hint,
    _status_view,
    _turnover_text,
)
from ui_qml.bridge.market_pulse_workers import (
    ChainRefreshWorker,
    EverefSyncWorker,
    IndexRefreshWorker,
    LpSyncWorker,
    PulseLoadWorker,
    _CatalogSearchWorker,
    _run_with_db_cleanup,
)
from ui_qml.models.dict_list_model import DictListModel

__all__ = [
    "BAROMETER_DAY_OPTIONS",
    "DEFAULT_BAROMETER_DAYS",
    "DEFAULT_ITEM_RANGE_INDEX",
    "DEFAULT_RANGE_INDEX",
    "ITEM_RANGE_DAYS",
    "ITEM_RANGE_LABELS",
    "RANGE_LABELS",
    "RANGE_OPTIONS",
    "CatalogSearchLRUCache",
    "ChainRefreshWorker",
    "EverefSyncWorker",
    "IndexRefreshWorker",
    "LpSyncWorker",
    "MarketPulseBridge",
    "PulseLoadWorker",
    "_CACHE_MAX_AGE_S",
    "_CACHE_SCHEMA_VERSION",
    "_REFRESH_TTL_S",
    "_format_catalog_row",
    "_load_cached_payload",
    "_read_settings",
    "_run_with_db_cleanup",
    "_save_cached_payload",
]


# ═══════════════════════════════════════════════════════════
#  后端取值函数（保留模块级入口以兼容测试 monkeypatch）
# ═══════════════════════════════════════════════════════════


def _index_service() -> Any:
    """惰性取 `services.market_index_service`。"""
    from services import market_index_service

    return market_index_service


def _movers_service() -> Any:
    """惰性取 `services.market_movers_service`。"""
    from services import market_movers_service

    return market_movers_service


def _chain_service() -> Any:
    """惰性取 `services.market_chain_service`。"""
    from services import market_chain_service

    return market_chain_service


def _advice_service() -> Any:
    """惰性取 `services.market_advice_service`。"""
    from services import market_advice_service

    return market_advice_service


def _watchlist_service() -> Any:
    """惰性取 `services.watchlist_manager`。"""
    from services import watchlist_manager

    return watchlist_manager


def _blueprint_repo() -> Any:
    """惰性取蓝图仓储。"""
    from core.container import get_container

    return get_container().blueprint_repo


def _lp_store_service() -> Any:
    """惰性取 `services.importers.getlpstore`。"""
    from services.importers import getlpstore

    return getlpstore


def _hub_snapshot_rows() -> list[dict]:
    """各贸易中心「快照天数 / 最后日期」。"""
    from services.market_pulse_service import get_hub_snapshot_rows

    return get_hub_snapshot_rows(_HUB_MIN_DAYS)


def _turnover_series(region_id: int, days: int = _TURNOVER_DAYS) -> list[dict]:
    """近 `days` 天的日成交额（Σ 成交均价 × 成交量）。"""
    from services.market_pulse_service import get_turnover_series

    return get_turnover_series(region_id, days)


_PLAN_DEFAULTS: dict[str, Any] = {"runs": 1, "parallels": 1, "me": 0, "te": 0, "fac": "", "char": ""}
_PLAN_HUB = "Jita"


def _add_to_plan(type_id: int, name: str) -> None:
    """把一个产物写进制造计划（复用 `all_items_bridge.insert_plan_from_score`）。"""
    from ui_qml.bridge.all_items_bridge import insert_plan_from_score

    insert_plan_from_score(type_id, name, {}, dict(_PLAN_DEFAULTS), {"hub": _PLAN_HUB})


def _latest_data_day(region_id: int) -> str | None:
    """最新成交日（毫秒级 MAX(date)）—— 判断缓存有没有跨交易日。"""
    try:
        day = _index_service().latest_price_day(region_id)
        return None if day is None else str(day)
    except Exception:
        log.exception("读取最新成交日失败（缓存新鲜度退回 24h 时间窗）")
        return None


def _load_cached_payload(region_id: int) -> dict:
    """委托 `market_pulse_cache.load_cached_payload`，注入本模块钩子以兼容 monkeypatch。"""
    return _cache_mod.load_cached_payload(
        region_id,
        cache_path_fn=_cache_path,
        latest_data_day_fn=_latest_data_day,
        current_gen_fn=_current_sync_cache_generation,
    )


def _save_cached_payload(payload: dict, region_id: int) -> None:
    """委托 `market_pulse_cache.save_cached_payload`，注入本模块钩子以兼容 monkeypatch。"""
    _cache_mod.save_cached_payload(
        payload,
        region_id,
        cache_path_fn=_cache_path,
        current_gen_fn=_current_sync_cache_generation,
    )


def _load_payload(region_id: int, barometer_days: int = DEFAULT_BAROMETER_DAYS) -> dict[str, Any]:
    """委托 `market_pulse_workers.load_payload`，注入本模块服务取值器以兼容 monkeypatch。"""
    return _workers_mod.load_payload(
        region_id,
        barometer_days=barometer_days,
        index_service_fn=_index_service,
        chain_service_fn=_chain_service,
        movers_service_fn=_movers_service,
        lp_store_service_fn=_lp_store_service,
        hub_snapshot_fn=_hub_snapshot_rows,
        turnover_fn=_turnover_series,
    )


class MarketPulseBridge(QObject):
    """市场大盘页的 QML 后端。

    三个信号按「哪一块变了」分开，QML 的绑定只重算受影响的部分：

      * `dataChanged`       卡片 / 主图 / 广度 / 成员表 / 异动榜 / 数据状态行；
      * `refreshStateChanged`  `busy` + `statusText`（重算指数的进度与结果）；
      * `detailChanged`      右侧抽屉（传导链）。
    """

    dataChanged = Signal()
    refreshStateChanged = Signal()
    detailChanged = Signal()
    guideChanged = Signal()
    #: 只给 chartHeight 用：拖高度不该让整页数据绑定（卡片/成员表/异动）跟着重算
    chartChanged = Signal()
    #: Batch 2: 视图切换、LP 状态、AI 解读请求
    viewChanged = Signal()
    lpChanged = Signal()
    watchlistChanged = Signal()
    barometerChanged = Signal()
    busyChanged = Signal()
    aiAskRequested = Signal(str, str)
    klineRefLinesChanged = Signal()
    detailRefLinesChanged = Signal()
    favoriteLpCorpsChanged = Signal()
    lpFavOnlyChanged = Signal()
    aiAlertsChanged = Signal()
    chainSelectionChanged = Signal()
    chainCatalogChanged = Signal()
    _syncEventArrived = Signal(object, int)

    def __init__(self, shell: object | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.dataChanged.connect(self.chainSelectionChanged)
        self.dataChanged.connect(self.chainCatalogChanged)
        self._shell = shell
        if shell is not None:
            try:
                shell._market_pulse_bridge = self  # type: ignore[attr-defined]
            except Exception:
                log.debug("挂载 _market_pulse_bridge 到 shell 失败", exc_info=True)
        self._sync_subscribed = False
        self._kline_ref_lines: list[dict[str, Any]] = []
        self._detail_ref_lines: list[dict[str, Any]] = []
        self._lp_sort_by: str = "isk_per_lp"
        self._favorite_lp_corps: list[str] = self._load_favorite_lp_corps()
        self._lp_fav_only: bool = False
        self._ai_alert_triggers: list[dict[str, Any]] = []
        self._ai_alert_summary: str = ""
        try:
            from PySide6.QtCore import Qt

            from services import data_sync_service

            self._syncEventArrived.connect(self._apply_sync_event, Qt.ConnectionType.QueuedConnection)
            sub_fn = getattr(data_sync_service, "subscribe_sync_event", None)
            if callable(sub_fn):
                sub_fn(self._on_sync_event)
                self._sync_subscribed = True
        except Exception:
            log.debug("订阅 data_sync_service 同步事件失败", exc_info=True)

        self._cards: list[dict] = []
        self._series: list[dict] = []
        self._ma7: list[dict] = []
        self._x_labels: list[str] = []
        self._members_by_key: dict[str, list[dict]] = {}
        self._selected_key = ""
        self._show_ma7 = False
        self._breadth: dict = {}
        self._turnover: list[dict] = []
        self._members: list[dict] = []
        self._members_note = ""
        self._qualified: list[dict] = []
        self._market: list[dict] = []
        self._movers_note = ""
        self._status_rows: list[dict] = []
        self._status_hint = ""
        self._diagnosis: list[dict] = []
        #: 首次使用引导：说明「这一页能回答什么问题」。
        #: **落盘**（用户口径：「这个初始提示每次开启都会显示」）—— 点过「知道了」就不再弹。
        self._guide_visible = not bool(_read_settings().get("guide_dismissed"))

        #: Batch 2 视图与产业链/晴雨表/LP/预警/高流动性异动状态
        self._active_view = "chains"
        self._chart_mode = "overview"
        self._show_scissors_overlay = False
        self._dynamic_chains_raw: list[dict] = []
        self._dynamic_chains: list[dict] = []
        self._selected_chain_key = ""
        self._chain_chart_series: list[dict] = []
        self._chain_x_labels: list[str] = []
        self._chain_volume_bars: list[float] = []
        self._chain_daily_bars: list[float] = []
        self._chain_components: list[dict] = []
        self._chain_top_movers: list[dict] = []
        self._chain_catalog_rows: list[dict] = []
        self._chain_catalog_model = DictListModel(parent=self)
        self._chain_catalog_query = ""
        self._chain_catalog_role = "product"
        self._kline_data: dict[str, Any] = {
            "type_id": 0,
            "name": "",
            "priceText": _DASH,
            "chg1dText": _DASH,
            "dates": [],
            "candles": [],
            "intraday": [],
            "refLines": [],
        }
        self._barometer_days = DEFAULT_BAROMETER_DAYS
        self._sp_remap_mode = "optimal"
        self._sp_implant_bonus = 5
        self._sp_biology_level = 5
        self._sp_tier = "50m_80m"
        self._sp_monthly_plex = 500.0
        self._tax_accounting = 5
        self._tax_broker = 5
        self._barometer: dict[str, Any] = dict(_EMPTY_BAROMETER)
        self._lp_rates: dict[str, Any] = {"synced": False, "updated_at": "", "rows": []}
        self._lp_rows_model = DictListModel(parent=self)
        self._lp_factions: list[Any] = []
        self._lp_corps: list[dict[str, Any]] = []
        self._lp_full_rows: list[dict[str, Any]] = []
        self._lp_full_factions: list[str] = []
        self._lp_full_corps: list[dict[str, Any]] = []
        self._lp_updated_at: str = ""
        self._lp_synced: bool = False
        self._raw_barometer_cache: dict[str, Any] = {}
        self._cache_generation: int = 0
        self._kline_cache: dict[tuple[int, int, int], dict[str, Any]] = {}
        self._catalog_search_cache: dict[tuple[str, str, str, int], list[dict[str, Any]]] = {}
        self._catalog_search_seq: int = 0
        self._catalog_worker: _CatalogSearchWorker | None = None
        self._brain_chart_series_raw: dict[str, list[float]] = {
            "tube": [],
            "monthly_gross": [],
            "monthly_net": [],
        }
        self._brain_chart_mode: str = "tube"  # "tube" | "monthly_gross" | "monthly_net"
        self._sp_char_count: int = 1
        self._sp_holdings: dict[str, Any] = self._load_sp_holdings_disk()
        self._lp_selected_faction = ""
        self._lp_selected_corp_id = 0
        self._lp_min_daily_isk = 0.0
        self._lp_price_mode = "sell"
        self._lp_search_query = ""
        self._lp_offer_type = "all"
        self._lp_sync_busy = False
        self._lp_auto_tried = False
        self._auto_chain_refreshed = False
        self._lp_worker: LpSyncWorker | None = None
        self._everef_busy = False
        self._everef_worker: EverefSyncWorker | None = None
        self._chain_busy = False
        self._chain_worker: ChainRefreshWorker | None = None
        self._filtered_movers: dict[str, list[dict]] = {
            "gainers": [],
            "losers": [],
            "spread_expanders": [],
            "pullback_materials": [],
            "volume_spikes": [],
            "net_spread_ops": [],
        }
        self._affected_alerts: list[dict] = []
        self._plan_cost_impacts: list[dict[str, Any]] = []
        self._macro_sectors: list[dict] = []
        self._watched_ids: list[int] | None = None

        #: 量价/广度那三行（`refresh` 之前 QML 就会绑定它们，必须先有初值 ——
        #: 绑定里读不存在的属性是**静默失败**，只会让那一格空着）
        self._turnover_text = "成交额 —"
        self._adv_decl_text = "涨跌家数 —"
        self._divergence_text = ""
        self._divergence_token = ""

        self._status_text = "正在读取本地数据…"
        self._busy = False
        self._worker: QThread | None = None
        #: 整页数据是否正在后台读（`refresh()` 的并发闸门）
        self._loading = False
        #: 上次读完的时间（`time.monotonic()`）——`_REFRESH_TTL_S` 内的切页直接复用
        self._loaded_at = 0.0
        self._load_worker: PulseLoadWorker | None = None
        #: 折线图时间粒度（下标进 `RANGE_OPTIONS`）+ 原始 180 天点位。
        #: 粒度也落盘：上次看的是近 30 天，下次打开还是近 30 天
        self._range_index = _clamp_range_index(_read_settings().get("range_index"))
        self._range_days = RANGE_OPTIONS[self._range_index]
        self._series_raw: list[dict] = []
        #: 当前显示窗口的完整日期（与 _series 的点一一对应；明细条要报「哪一天」）
        self._series_dates: list[str] = []
        self._base_note = ""

        # 持久化缓存 = **默认数据源**（用户口径 2026-10-17：「数据不要求实时性，只是看大盘趋势」）：
        # 24h 内直接显示上次结果、**不再**后台自动重算；缺失/超期才由页面 onCompleted 的
        # `refresh()` 拉一次（`_loaded_at` 保证同一页面不重复触发；「刷新指数」按钮走 force）。
        cached = _load_cached_payload(self._region_id())
        if cached:
            self._apply_payload(cached, fetched_at=cached.get("_fetched_at"), persist=False)

        self._detail_open = False
        self._detail_title = ""
        self._detail_type_id = 0
        self._detail_status = ""
        self._detail_rows: list[dict] = []
        self._advice: dict = dict(_EMPTY_ADVICE)

        #: 抽屉顶部的物品走势（点成员/异动行时读 price_history，单 type ≤180 行）
        self._item_raw: list[tuple[Any, ...]] = []
        self._item_history: list[dict] = []
        self._item_volume: list[dict] = []
        self._item_labels: list[str] = []
        self._item_note = ""
        self._item_name = ""
        self._item_price_band: list[dict] = []
        self._item_volume_bars: list[float] = []
        self._item_ref_lines: list[dict] = []
        self._item_candles: list[dict] = []
        self._item_range_index = _clamp_item_range_index(_read_settings().get("item_range_index"))

        #: 主图高度（px）：0 = 还没拖过，由页面按视口算默认值
        self._chart_height = _clamp_chart_height(_read_settings().get("chart_height"))

    # ── 指数卡 / 主图 ────────────────────────────────────────

    cards = Property(list, lambda self: self._cards, notify=dataChanged)
    xLabels = Property(list, lambda self: self._x_labels, notify=dataChanged)
    series = Property(list, lambda self: self._series, notify=dataChanged)
    ma7Series = Property(list, lambda self: self._ma7, notify=dataChanged)
    #: 真正喂给 FLineChart 的那组线：开了「7 日均线」就给平滑序列。
    #: 两者**不同时画**：同一指数的原线与均线同色，五条叠成十条只会糊成一团。
    displaySeries = Property(list, lambda self: self._ma7 if self._show_ma7 else self._series, notify=dataChanged)
    showMa7 = Property(bool, lambda self: self._show_ma7, notify=dataChanged)
    selectedKey = Property(str, lambda self: self._selected_key, notify=dataChanged)

    #: 折线图时间粒度：`rangeLabels` 给 QML 画按钮，`rangeIndex` 是当前选项
    rangeLabels = Property(list, lambda self: list(RANGE_LABELS), notify=dataChanged)
    rangeIndex = Property(int, lambda self: self._range_index, notify=dataChanged)
    #: 图上要写出来的基期说明（「基期 2026-03-04 = 100 · 当前显示最近 180 个交易日」）
    baseNote = Property(str, lambda self: self._base_note, notify=dataChanged)
    #: 主图高度（px）：0 = 没拖过，页面按视口算默认；拖动松手后落盘，下次打开沿用
    chartHeight = Property(int, lambda self: self._chart_height, notify=chartChanged)

    @Slot(str)
    def selectIndex(self, key: str) -> None:
        """点指数卡：选中它（成员表跟着切）；再点一次取消。"""
        key = str(key)
        self._selected_key = "" if key == self._selected_key else key
        for card in self._cards:
            card["selected"] = card["key"] == self._selected_key
        self._sync_members()
        self._sync_divergence()
        self.dataChanged.emit()

    @Slot(bool)
    def setShowMa7(self, checked: bool) -> None:
        """7 日均线开关（序列由桥给，见 `displaySeries`）。"""
        if bool(checked) != self._show_ma7:
            self._show_ma7 = bool(checked)
            self.dataChanged.emit()

    # ── 量价 / 广度 ─────────────────────────────────────────

    turnoverText = Property(str, lambda self: self._turnover_text, notify=dataChanged)
    advDeclText = Property(str, lambda self: self._adv_decl_text, notify=dataChanged)
    divergenceText = Property(str, lambda self: self._divergence_text, notify=dataChanged)
    divergenceToken = Property(str, lambda self: self._divergence_token, notify=dataChanged)

    # ── 篮子成员表 ──────────────────────────────────────────

    members = Property(list, lambda self: self._members, notify=dataChanged)
    membersNote = Property(str, lambda self: self._members_note, notify=dataChanged)

    # ── 异动榜（两区）──────────────────────────────────────

    qualifiedMovers = Property(list, lambda self: self._qualified, notify=dataChanged)
    marketMovers = Property(list, lambda self: self._market, notify=dataChanged)
    moversNote = Property(str, lambda self: self._movers_note, notify=dataChanged)

    # ── 数据状态行 ──────────────────────────────────────────

    statusRows = Property(list, lambda self: self._status_rows, notify=dataChanged)
    statusHint = Property(str, lambda self: self._status_hint, notify=dataChanged)

    # ── 市场诊断与首次引导 ──────────────────────────────────

    #: `[{text, token}]` —— 规则从指数/广度推出来的结论（**不是预测**，也不构成投资建议）
    diagnosis = Property(list, lambda self: self._diagnosis, notify=dataChanged)

    #: 这一页能回答什么、怎么用（3 步）。关掉只影响本次会话
    guideVisible = Property(bool, lambda self: self._guide_visible, notify=guideChanged)
    guideText = Property(str, lambda self: _GUIDE_TEXT, notify=guideChanged)

    # ── 刷新状态 ────────────────────────────────────────────

    busy = Property(bool, lambda self: self._busy, notify=refreshStateChanged)
    statusText = Property(str, lambda self: self._status_text, notify=refreshStateChanged)

    # ── 右侧抽屉（BOM 传导链）──────────────────────────────

    detailOpen = Property(bool, lambda self: self._detail_open, notify=detailChanged)
    detailTitle = Property(str, lambda self: self._detail_title, notify=detailChanged)
    detailTypeId = Property(int, lambda self: self._detail_type_id, notify=detailChanged)
    detailStatus = Property(str, lambda self: self._detail_status, notify=detailChanged)
    detailRows = Property(list, lambda self: self._detail_rows, notify=detailChanged)

    #: 挂单/卖单建议（点异动行时装配；空 dict = 还没点或读失败）：
    #: `{verdict, title, token, buyAdvice, sellAdvice, reasons, caliber, metrics}`
    advice = Property(dict, lambda self: self._advice, notify=detailChanged)

    #: 抽屉顶部的物品走势（点成员/异动行时装配）：成交均价与成交量是两条独立序列
    #: （FLineChart 只有一根 y 轴，价格与成交量量级差几个数量级，叠在一起就看不见了）
    itemHistory = Property(list, lambda self: self._item_history, notify=detailChanged)
    itemVolume = Property(list, lambda self: self._item_volume, notify=detailChanged)
    itemHistoryLabels = Property(list, lambda self: self._item_labels, notify=detailChanged)
    itemHistoryNote = Property(str, lambda self: self._item_note, notify=detailChanged)
    itemHistoryRangeLabels = Property(list, lambda self: list(ITEM_RANGE_LABELS), notify=detailChanged)
    itemHistoryRangeIndex = Property(int, lambda self: self._item_range_index, notify=detailChanged)
    itemPriceBand = Property(list, lambda self: self._item_price_band, notify=detailChanged)
    itemVolumeBars = Property(list, lambda self: self._item_volume_bars, notify=detailChanged)
    itemRefLines = Property(list, lambda self: self._item_ref_lines, notify=detailChanged)
    itemCandles = Property(list, lambda self: self._item_candles, notify=detailChanged)

    # ── Batch 2: 产业链大盘 / LP 与脑浆 / AI 解读 ────────────

    activeView = Property(str, lambda self: self._active_view, notify=viewChanged)
    chartMode = Property(str, lambda self: self._chart_mode, notify=chartChanged)
    showScissorsOverlay = Property(bool, lambda self: self._show_scissors_overlay, notify=chartChanged)
    dynamicChains = Property(list, lambda self: self._dynamic_chains, notify=dataChanged)
    selectedChainKey = Property(str, lambda self: self._selected_chain_key, notify=chainSelectionChanged)
    chainChartSeries = Property(list, lambda self: self._chain_chart_series, notify=chainSelectionChanged)
    chainXLabels = Property(list, lambda self: self._chain_x_labels, notify=chainSelectionChanged)
    chainVolumeBars = Property(list, lambda self: self._chain_volume_bars, notify=chainSelectionChanged)
    chainDailyBars = Property(list, lambda self: self._chain_daily_bars, notify=chainSelectionChanged)
    chainComponents = Property(list, lambda self: self._chain_components, notify=chainSelectionChanged)
    chainTopMovers = Property(list, lambda self: self._chain_top_movers, notify=chainSelectionChanged)
    chainCatalogRows = Property(list, lambda self: self._chain_catalog_rows, notify=chainCatalogChanged)
    chainCatalogModel = Property(QObject, lambda self: self._chain_catalog_model, constant=True)
    chainCatalogQuery = Property(str, lambda self: self._chain_catalog_query, notify=chainCatalogChanged)
    chainCatalogRole = Property(str, lambda self: self._chain_catalog_role, notify=chainCatalogChanged)
    klineData = Property(dict, lambda self: self._kline_data, notify=chartChanged)
    chainBusy = Property(bool, lambda self: self._chain_busy, notify=refreshStateChanged)
    everefBusy = Property(bool, lambda self: self._everef_busy, notify=busyChanged)
    taxAccountingLevel = Property(int, lambda self: self._tax_accounting, notify=barometerChanged)
    taxBrokerLevel = Property(int, lambda self: self._tax_broker, notify=barometerChanged)
    effectiveSalesTaxText = Property(
        str, lambda self: f"{_calc_sales_tax_pct(self._tax_accounting):.3f}%", notify=barometerChanged
    )
    barometerDays = Property(int, lambda self: self._barometer_days, notify=barometerChanged)
    spRemapMode = Property(str, lambda self: self._sp_remap_mode, notify=barometerChanged)
    spImplantBonus = Property(int, lambda self: self._sp_implant_bonus, notify=barometerChanged)
    spBiologyLevel = Property(int, lambda self: self._sp_biology_level, notify=barometerChanged)
    spTier = Property(str, lambda self: self._sp_tier, notify=barometerChanged)
    spMonthlyPlex = Property(float, lambda self: self._sp_monthly_plex, notify=barometerChanged)
    barometer = Property(dict, lambda self: self._barometer, notify=barometerChanged)
    lpRates = Property(dict, lambda self: self._lp_rates, notify=lpChanged)
    lpSyncBusy = Property(bool, lambda self: self._lp_sync_busy, notify=lpChanged)
    lpFactions = Property(list, lambda self: self._lp_factions, notify=lpChanged)
    lpCorps = Property("QVariantList", lambda self: list(self._lp_corps), notify=lpChanged)  # type: ignore[arg-type]
    lpRows = Property(list, lambda self: list(self._lp_rates.get("rows") or []), notify=lpChanged)
    lpRowsModel = Property(QObject, lambda self: self._lp_rows_model, constant=True)
    lpSelectedFaction = Property(str, lambda self: self._lp_selected_faction, notify=lpChanged)
    lpSelectedCorpId = Property(int, lambda self: self._lp_selected_corp_id, notify=lpChanged)
    lpMinDailyIsk = Property(float, lambda self: self._lp_min_daily_isk, notify=lpChanged)
    lpPriceMode = Property(str, lambda self: self._lp_price_mode, notify=lpChanged)
    lpSearchQuery = Property(str, lambda self: self._lp_search_query, notify=lpChanged)
    lpOfferType = Property(str, lambda self: self._lp_offer_type, notify=lpChanged)
    filteredMovers = Property(dict, lambda self: self._filtered_movers, notify=dataChanged)
    affectedAlerts = Property(list, lambda self: self._affected_alerts, notify=dataChanged)
    planCostImpacts = Property("QVariantList", lambda self: list(self._plan_cost_impacts), notify=dataChanged)  # type: ignore[arg-type]
    macroSectors = Property(list, lambda self: self._macro_sectors, notify=dataChanged)
    klineRefLines = Property("QVariantList", lambda self: list(self._kline_ref_lines), notify=klineRefLinesChanged)  # type: ignore[arg-type]
    detailRefLines = Property("QVariantList", lambda self: list(self._detail_ref_lines), notify=detailRefLinesChanged)  # type: ignore[arg-type]
    lpSortBy = Property(str, lambda self: self._lp_sort_by, notify=lpChanged)
    favoriteLpCorps = Property(
        "QVariantList",  # type: ignore[arg-type]
        lambda self: list(self._favorite_lp_corps),
        notify=favoriteLpCorpsChanged,
    )
    lpFavOnly = Property(bool, lambda self: bool(self._lp_fav_only), notify=lpFavOnlyChanged)
    aiAlertCount = Property(int, lambda self: len(self._ai_alert_triggers), notify=aiAlertsChanged)
    aiAlertSummary = Property(str, lambda self: str(self._ai_alert_summary), notify=aiAlertsChanged)
    aiAlertTriggers = Property("QVariantList", lambda self: list(self._ai_alert_triggers), notify=aiAlertsChanged)  # type: ignore[arg-type]

    @Property("QVariantList", notify=watchlistChanged)  # type: ignore[arg-type]
    def watchedIds(self) -> list[int]:
        if self._watched_ids is None:
            self._refresh_watched_ids(emit=False)
        return list(self._watched_ids or [])

    def _refresh_watched_ids(self, *, emit: bool = True) -> None:
        ids: list[int] = []
        try:
            wm = _watchlist_service()
            get_fn = getattr(wm, "get_watchlist", None)
            if callable(get_fn):
                rows = list(get_fn() or [])
                for row in rows:
                    if isinstance(row, dict):
                        tid = int(_as_float(row.get("type_id") or row.get("typeId")) or 0)
                    else:
                        tid = int(_as_float(getattr(row, "type_id", None)) or 0)
                    if tid > 0:
                        ids.append(tid)
        except Exception:
            log.debug("读取关注列表 ID 失败", exc_info=True)
        self._watched_ids = ids
        if emit:
            self.watchlistChanged.emit()

    @Property("QVariantMap", notify=chartChanged)  # type: ignore[arg-type]
    def focusItemHeader(self) -> dict[str, Any]:
        kd = self._kline_data or {}
        tid = int(_as_float(kd.get("type_id") or kd.get("typeId")) or 0)
        comp = next((c for c in self._chain_components if int(c.get("typeId") or 0) == tid), None)
        if comp is None:
            comp = next((c for c in self._chain_catalog_rows if int(c.get("typeId") or 0) == tid), None)
        candles = list(kd.get("candles") or [])
        chg7_val: float | None = None
        if len(candles) >= 8:
            c_now = _as_float(candles[-1].get("close"))
            c_prev = _as_float(candles[-8].get("close"))
            if c_now is not None and c_prev is not None and c_prev > 0:
                chg7_val = (c_now / c_prev - 1.0) * 100.0
        turnover_val = _as_float(candles[-1].get("turnover")) if candles else None
        return {
            "typeId": tid,
            "name": str(kd.get("name") or (comp.get("name") if comp else "") or ""),
            "priceText": str(kd.get("priceText") or (comp.get("priceText") if comp else _DASH) or _DASH),
            "chg1Text": str(kd.get("chg1dText") or (comp.get("chg1dText") if comp else _DASH) or _DASH),
            "chg1Token": str(kd.get("chg1dToken") or (comp.get("chg1dToken") if comp else "TEXT_SECONDARY")),
            "chg7Text": str(comp.get("chg7dText")) if comp else _pct(chg7_val),
            "chg7Token": str(comp.get("chg7dToken")) if comp else _chg_token(chg7_val),
            "turnoverText": str(comp.get("dailyIskText")) if comp else _isk_compact(turnover_val),
        }

    @Slot(bool)
    def setShowScissorsOverlay(self, show: bool) -> None:
        val = bool(show)
        if val != self._show_scissors_overlay:
            self._show_scissors_overlay = val
            self.chartChanged.emit()

    @Slot(str)
    def setActiveView(self, view: str) -> None:
        """切换顶层视图：'chains' | 'lp_brain' | 'mer'（兼容任意扩展页 key）。"""
        target = str(view or "").strip()
        if target not in ("chains", "lp_brain", "lp_store", "macro", "mer", "ai_brief") or target == self._active_view:
            return
        self._active_view = target
        self.viewChanged.emit()
        if (
            target in ("lp_brain", "lp_store")
            and not self._lp_rates.get("synced")
            and not self._lp_sync_busy
            and not self._lp_auto_tried
        ):
            self._lp_auto_tried = True
            self.syncLpStore()

    @Slot(str)
    def setChartMode(self, mode: str) -> None:
        """切换主图模式：'overview' | 'kline'（'daily_bars' / 'spread' 作为 'overview' 别名保留）。"""
        raw = str(mode or "").strip()
        if raw == "spread":
            self._show_scissors_overlay = True
            target = "overview"
        elif raw == "daily_bars":
            target = "overview"
        elif raw in ("overview", "kline"):
            target = raw
        else:
            return
        changed = target != self._chart_mode
        self._chart_mode = target
        if target == "kline" and not (self._kline_data.get("candles") or []):
            first_prod = next(
                (c for c in self._chain_components if c.get("role") == "product" and int(c.get("typeId") or 0) > 0),
                self._chain_components[0] if self._chain_components else None,
            )
            if first_prod and int(first_prod.get("typeId") or 0) > 0:
                self.selectKlineItem(int(first_prod["typeId"]))
                return
        if changed or raw == "spread":
            self.chartChanged.emit()

    def _reload_barometer_sync(self) -> None:
        return _history_mod._reload_barometer_sync(self)

    @Slot(int, int)
    def setTaxSkills(self, accounting: int, broker: int) -> None:
        return _history_mod.setTaxSkills(self, accounting, broker)

    @Slot(int)
    def setBarometerDays(self, days: int) -> None:
        return _history_mod.setBarometerDays(self, days)

    @Slot(str, int, int, str)
    def setSpProfile(self, remap_mode: str, implant_bonus: int, biology_level: int, sp_tier: str) -> None:
        return _history_mod.setSpProfile(self, remap_mode, implant_bonus, biology_level, sp_tier)

    @Slot(float)
    def setSpMonthlyPlex(self, plex_count: float) -> None:
        return _history_mod.setSpMonthlyPlex(self, plex_count)

    def _sp_holdings_path(self) -> str:
        return _history_mod._sp_holdings_path(self)

    def _load_sp_holdings_disk(self) -> dict[str, Any]:
        return _history_mod._load_sp_holdings_disk(self)

    @Property("QVariantMap", notify=barometerChanged)  # type: ignore[arg-type]
    def spHoldings(self) -> dict[str, Any]:
        return _history_mod.spHoldings(self)

    @Property(str, notify=barometerChanged)
    def brainChartMode(self) -> str:
        return self._brain_chart_mode

    @Property(int, notify=barometerChanged)
    def spCharCount(self) -> int:
        return self._sp_char_count

    def _rebuild_brain_chart_series(self) -> None:
        return _history_mod._rebuild_brain_chart_series(self)

    @Slot(str)
    def setBrainChartMode(self, mode: str) -> None:
        return _history_mod.setBrainChartMode(self, mode)

    @Slot(int)
    def setSpCharCount(self, count: int) -> None:
        return _history_mod.setSpCharCount(self, count)

    @Slot(int, float, int, float, int, float)
    def setSpHoldings(
        self,
        plex_qty: int,
        plex_cost: float,
        ext_qty: int,
        ext_cost: float,
        inj_qty: int,
        inj_cost: float,
    ) -> None:
        return _history_mod.setSpHoldings(self, plex_qty, plex_cost, ext_qty, ext_cost, inj_qty, inj_cost)

    @Slot()
    def loadSpHoldingsFromAssets(self) -> None:
        return _history_mod.loadSpHoldingsFromAssets(self)

    def _current_cache_gen(self) -> int:
        try:
            from services.data_sync_service import get_cache_generation

            return int(get_cache_generation()) + int(self._cache_generation)
        except Exception:
            log.debug("ui_qml/bridge/market_pulse_bridge.py:999 suppressed exception", exc_info=True)
            return int(self._cache_generation)

    @Slot(int)
    def selectKlineItem(self, typeId: int) -> None:
        return _history_mod.selectKlineItem(self, typeId)

    @Slot(str)
    def selectChain(self, key: str) -> None:
        return _chains_mod.selectChain(self, key)

    @Slot(str, str)
    def searchChainCatalog(self, query: str, role: str = "product") -> None:
        return _chains_mod.searchChainCatalog(self, query, role)

    def _set_chain_catalog_rows(self, rows: list[dict[str, Any]], *, emit: bool = False) -> None:
        return _chains_mod._set_chain_catalog_rows(self, rows, emit=emit)

    def _store_catalog_cache(
        self, cache_key: tuple[str, str, str, int], formatted: list[dict[str, Any]], gen: int
    ) -> None:
        return _chains_mod._store_catalog_cache(self, cache_key, formatted, gen)

    def _on_catalog_search_done(self, seq: int, cache_key: object, formatted: list[dict[str, Any]], gen: int) -> None:
        return _chains_mod._on_catalog_search_done(self, seq, cache_key, formatted, gen)

    def _run_catalog_search(
        self,
        query: str,
        role: str = "product",
        *,
        emit: bool = True,
        async_on_miss: bool = False,
    ) -> None:
        return _chains_mod._run_catalog_search(self, query, role, emit=emit, async_on_miss=async_on_miss)

    @Slot(str, int, float, str, str)
    def filterLpStore(self, faction: str, corp_id: int, min_daily_isk: float, price_mode: str, query: str) -> None:
        return _history_mod.filterLpStore(self, faction, corp_id, min_daily_isk, price_mode, query)

    @Slot(str, int, float, str, str, str)
    def filterLpStoreV2(
        self,
        faction: str,
        corp_id: int,
        min_daily_isk: float,
        price_mode: str,
        query: str,
        offer_type: str = "all",
    ) -> None:
        return _history_mod.filterLpStoreV2(self, faction, corp_id, min_daily_isk, price_mode, query, offer_type)

    @Slot()
    def syncLpStore(self) -> None:
        return _history_mod.syncLpStore(self)

    @Slot(object)
    def _on_lp_synced(self, rates: object) -> None:
        return _history_mod._on_lp_synced(self, rates)

    @Slot(str)
    def _on_lp_failed(self, message: str) -> None:
        return _history_mod._on_lp_failed(self, message)

    @Slot()
    @Slot(int)
    def syncEverefHistory(self, days: int = 90) -> None:
        return _history_mod.syncEverefHistory(self, days)

    @Slot(object)
    def _on_everef_synced(self, result: object, days: int = 90) -> None:
        return _history_mod._on_everef_synced(self, result, days)

    @Slot(str)
    def _on_everef_failed(self, message: str) -> None:
        return _history_mod._on_everef_failed(self, message)

    @Slot(str)
    def askAiChain(self, key: str) -> None:
        return _chains_mod.askAiChain(self, key)

    @Slot(int, int, str)
    def askAiRange(self, fromIdx: int, toIdx: int, summaryJson: str) -> None:
        return _chains_mod.askAiRange(self, fromIdx, toIdx, summaryJson)

    @Slot(int, str)
    def askAiMover(self, typeId: int, name: str) -> None:
        return _chains_mod.askAiMover(self, typeId, name)

    @Slot(int, str)
    def openItemById(self, typeId: int, name: str) -> None:
        return _chains_mod.openItemById(self, typeId, name)

    # ═══════════════════════════════════════════════════════
    #  取数
    # ═══════════════════════════════════════════════════════

    @Slot()
    def refresh(self, force: bool = False) -> None:
        """重新读一遍页面数据（**全部是本地库的读**，不碰网络）—— 在后台线程里跑。

        为什么必须离开主线程：实测真实库（116 万行 `price_history`）卡片 3.1s +
        曲线与篮子成员 7.0s + 异动 0.8s，同步跑会让「切到市场监控」卡住主窗口近 11 秒。
        用户口径：「重算指数不应该阻塞主窗口，应该自己在后台算就行」。

        另外做一层 TTL（:data:`_REFRESH_TTL_S`）：切页来回一次不该重跑十几秒的重算 ——
        窗口内的切页直接复用上次结果。手动「刷新指数」重算完成时会 `force=True` 绕开它。
        """
        if self._loading:
            return  # 已经在读，别叠第二个 worker
        if not force and self._loaded_at and (time.monotonic() - self._loaded_at) < _REFRESH_TTL_S:
            return

        self._loading = True
        self._status_text = "正在读取本地数据…"
        self.refreshStateChanged.emit()

        from ui_qml.workers.trade_workers import spawn

        worker = PulseLoadWorker(self._region_id(), barometer_days=self._barometer_days)
        self._load_worker = worker
        worker.loaded_signal.connect(self._on_loaded)
        worker.failed_signal.connect(self._on_load_failed)
        spawn(worker)

    @Slot(object)
    def _on_loaded(self, payload: object) -> None:
        """后台读完了：把结果装上并通知 QML（主线程）。"""
        self._apply_payload(payload)
        self._refresh_watched_ids()
        self.refreshAiAlerts()
        if not self._dynamic_chains and not self._chain_busy and not self._auto_chain_refreshed:
            self._auto_chain_refreshed = True
            self.refreshChains()

    def _apply_payload(self, payload: object, *, fetched_at: float | None = None, persist: bool = True) -> None:
        """装配整页 payload。

        `fetched_at` 是数据时间（缓存路径传缓存时间戳，实时路径不传 = 现在）；
        `persist=False` 用于「直接把磁盘缓存铺上」——不必把刚读出来的缓存再写回去。
        """
        data = dict(payload or {}) if isinstance(payload, dict) else {}
        self._apply_indices(list(data.get("cards") or []), list(data.get("series") or []))
        self._apply_movers(list(data.get("movers") or []))
        self._apply_breadth(dict(data.get("breadth") or {}), list(data.get("turnover") or []))
        self._apply_status(list(data.get("status") or []))
        # Batch 2 视图装配
        self._apply_chains(list(data.get("dynamic_chains") or []))
        self._apply_barometer(dict(data.get("barometer") or {}))
        self._apply_lp_rates(dict(data.get("lp_rates") or {}))
        self._apply_filtered_movers(dict(data.get("filtered_movers") or {}))
        self._apply_affected_alerts(list(data.get("affected_alerts") or []))
        self._apply_plan_cost_impacts(list(data.get("plan_cost_impacts") or []))
        raw_macro = data.get("macro_sectors") or []
        if isinstance(raw_macro, dict):
            raw_macro = raw_macro.get("sectors", []) or []
        self._macro_sectors = [_format_macro_sector(s) for s in list(raw_macro) if isinstance(s, dict)]
        counts = (
            f"指数 {len(self._cards)} 个 · 异动 {len(self._qualified)} 条合格成分 / "
            f"{len(self._market)} 条全市场 · 成交额窗口 {len(self._turnover)} 天"
        )
        data_time = _format_data_time(fetched_at if fetched_at is not None else time.time())
        # 缓存路径如实标「本地缓存」，让用户知道不是实时数据（用户明确要求显示数据时间）
        suffix = "" if persist else "（本地缓存，点「刷新指数」更新）"
        self._status_text = f"数据时间 {data_time}{suffix} · {counts}"
        self._loaded_at = time.monotonic()
        self._loading = False
        self._load_worker = None
        # 落盘一份（默认数据源）；只在**真实读到了东西**时写，避免把空态当缓存。
        # `_anchor`（最新成交日）随缓存一起存：下一次打开若已跨交易日就判缓存过期，
        # 走增量刷新而不是继续显示旧图。
        if persist and (self._cards or self._series_raw):
            to_save = dict(data)
            anchor_day = _latest_data_day(self._region_id())
            if anchor_day is not None:
                to_save["_anchor"] = anchor_day
            _save_cached_payload(to_save, self._region_id())
        self.dataChanged.emit()
        self.barometerChanged.emit()
        self.lpChanged.emit()
        self.refreshStateChanged.emit()

    def _apply_chains(self, raw_chains: list[dict]) -> None:
        return _chains_mod._apply_chains(self, raw_chains)

    def _sync_selected_chain(self) -> None:
        return _chains_mod._sync_selected_chain(self)

    def _apply_barometer(self, raw: dict[str, Any], *, update_cache: bool = True) -> None:
        _barometer_mod.apply_barometer_state(self, raw, chain_service_fn=_chain_service, update_cache=update_cache)

    def _format_lp_row(self, r: dict[str, Any], *, price_mode: str, tax_rate: float) -> dict[str, Any] | None:
        return _lp_mod.format_lp_row_data(self, r, price_mode=price_mode, tax_rate=tax_rate)

    def _apply_lp_memory_filter(self, *, sales_tax_pct: float | None = None) -> None:
        _lp_mod.apply_lp_memory_filter_state(self, sales_tax_pct=sales_tax_pct)

    def _apply_lp_rates(self, raw: dict[str, Any], *, is_full_load: bool = True) -> None:
        _lp_mod.apply_lp_rates_state(self, raw, is_full_load=is_full_load)

    def _apply_filtered_movers(self, raw: dict[str, Any]) -> None:
        return _chains_mod._apply_filtered_movers(self, raw)

    def _apply_affected_alerts(self, raw: list[dict]) -> None:
        return _chains_mod._apply_affected_alerts(self, raw)

    def _apply_plan_cost_impacts(self, raw: list[dict]) -> None:
        return _chains_mod._apply_plan_cost_impacts(self, raw)

    @Slot(str)
    def _on_load_failed(self, message: str) -> None:
        """整页读取失败（后端没落地/库坏了）：留空态 + 如实写状态，不装成功。"""
        self._loading = False
        self._load_worker = None
        self._status_text = f"读取本地数据失败：{message}"
        self.refreshStateChanged.emit()

    def _region_id(self) -> int:
        """本页用的区域 —— 计划 §6 决定指数**先只做 Jita**（其余中心快照只有 5–9 天）。

        取后端自己的 `JITA_RID`；服务还没落地（并行开发期）就退回
        `core.constants.TRADE_HUB_IDS["Jita"]` —— 两者本来就是同一个 region_id。
        """
        try:
            return int(_index_service().JITA_RID)
        except Exception:
            # 吞的是 ModuleNotFoundError（服务未落地）/ AttributeError（契约漂了）
            log.exception("读取大盘区域 id 失败，退回 Jita")
            return int(TRADE_HUB_IDS["Jita"])

    def _safe(self, what: str, load: Callable[[], Any], default: Any) -> Any:
        """跑一次后端读取；失败就退化成 `default` 并记日志。

        这里吞的是**读本地库/后端服务**这一类失败：`sqlite3.Error`（market.db 被写锁住、
        表还没建）、服务侧的 `ValueError`（样本天数不够算不出指数）以及后端尚未落地的
        `ModuleNotFoundError`/`AttributeError`。这些都不该让整页打不开 ——
        失败的那一块退化成空/`—`，其余照常显示，原因进日志。
        """
        try:
            return load()
        except Exception:
            log.exception("%s 失败", what)
            return default

    def _apply_indices(self, cards_raw: list[dict], series_raw: list[dict]) -> None:
        self._cards = [_card_view(raw) for raw in cards_raw]
        # 序列原始点位留一份（180 天），时间粒度筛选只**切点**，不重读库
        self._series_raw = list(series_raw or [])
        self._members_by_key = _members_by_key(series_raw)
        # 卡片副标题（构成 N 个成分 + 权重口径）与「怎么看」提示：成员数只有这里知道
        for card in self._cards:
            members = self._members_by_key.get(card["key"]) or []
            card["subtitle"], card["toolTipText"] = _card_meta(card["key"], len(members))
        self._rebuild_series()
        # 图例带上「现值 · 30 日涨跌」：五条线只看名字看不出各自在什么水平
        by_key = {card["key"]: card for card in self._cards}
        for line in self._series:
            card = by_key.get(line["key"]) or {}
            chg = _as_float(card.get("chg30"))
            line["note"] = card.get("valueText", _DASH) + ("" if chg is None else f" · 30日 {_pct(chg)}")
        # 选中的指数已经不在卡片里（数据/成分变了）→ 清掉，免得成员表停在旧篮子上
        if self._selected_key and self._selected_key not in {card["key"] for card in self._cards}:
            self._selected_key = ""
        for card in self._cards:
            card["selected"] = card["key"] == self._selected_key
        self._sync_members()

    def _rebuild_series(self) -> None:
        """按当前**时间粒度**切点并重建图例线（不发请求、不读库 —— 用户切粒度要瞬时）。

        用户口径：「如果我想看近 7 日或者近 30 天的，这个时间粒度没有筛选」。
        后端给的序列固定是 180 天，这里只按日期裁掉左边的点。
        """
        sliced: list[dict] = []
        days = self._range_days
        for item in self._series_raw or []:
            points = list(item.get("points") or [])
            if days and len(points) > days:
                points = points[-days:]
            sliced.append({**item, "points": points})
        self._series, self._ma7, self._x_labels = _series_views(sliced)
        # 明细条要「点哪一天就报哪一天」：MM-DD 标签不够，另存一份完整日期（与 x 序号对齐）
        self._series_dates = _longest_dates(sliced)
        # 基期说明：图上必须自己写出「100 从哪天开始」（用户问过），再补当前粒度
        base = min((card["baseDate"] for card in self._cards if card.get("baseDate") not in ("", _DASH)), default="")
        if base:
            self._base_note = f"基期 {base} = 100 · 当前显示最近 {days} 个交易日"
        else:
            self._base_note = f"当前显示最近 {days} 个交易日（还没有基期）"

    def _apply_movers(self, raw: list[dict]) -> None:
        labels = {card["key"]: card["label"] for card in self._cards}
        views = [_mover_view(row, labels) for row in raw]
        # 「合格成分」是可信的那一区（白名单准入 + 流动性门槛），「全市场」把噪音也放进来
        self._qualified = [row for row in views if row["qualified"]][:_MOVER_DISPLAY_CAP]
        self._market = [row for row in views if not row["qualified"]][:_MOVER_DISPLAY_CAP]
        if not views:
            self._movers_note = "没有异动数据 —— 先在顶栏「更新价格」补齐成交均价历史"
        else:
            self._movers_note = (
                f"窗口 {_MOVER_DAYS} 天 · 每区显示前 {_MOVER_DISPLAY_CAP} 条（共 {len(views)} 条）"
                " · 已过滤：日均成交 <5 件、近期成交 <2 天、价格双峰（这些没有参考价值）"
            )

    def _apply_breadth(self, breadth: dict, turnover: list[dict]) -> None:
        self._breadth = breadth
        self._turnover = turnover
        self._turnover_text = _turnover_text(self._turnover, self._breadth)
        self._adv_decl_text = _adv_decl_text(self._breadth)
        self._sync_divergence()
        # 诊断条要同时看指数与广度，放在两者都算完之后
        self._diagnosis = _diagnosis(self._cards, self._breadth, self._adv_decl_text)

    def _apply_status(self, raw: list[dict]) -> None:
        self._status_rows = [_status_view(row) for row in raw]
        self._status_hint = _status_hint(raw, self._region_id())

    def _sync_members(self) -> None:
        """成员表按**选中**的指数取；没选中就默认第一条（否则一进页面是一张空表）。"""
        key = self._selected_key or (self._cards[0]["key"] if self._cards else "")
        raw = self._members_by_key.get(key, [])
        self._members = [_member_view(row) for row in raw[:_MEMBER_CAP]]
        label = next((card["label"] for card in self._cards if card["key"] == key), key)
        if not raw:
            self._members_note = f"{label}：暂无成分数据（先在顶栏「更新价格」补齐成交均价历史）"
        elif len(raw) > _MEMBER_CAP:
            self._members_note = f"{label}：按权重显示前 {_MEMBER_CAP} 个，共 {len(raw)} 个成分"
        else:
            self._members_note = f"{label}：{len(raw)} 个成分"

    def _index_chg_pct(self) -> float | None:
        """量价背离要用的「指数涨跌」：选中那张卡用它的今日涨跌，没选就取五条线的均值。"""
        if self._selected_key:
            for card in self._cards:
                if card["key"] == self._selected_key:
                    return _as_float(card.get("chg1"))
        values = [float(card["chg1"]) for card in self._cards if card.get("chg1") is not None]
        return sum(values) / len(values) if values else None

    def _sync_divergence(self) -> None:
        self._divergence_text, self._divergence_token = _divergence(self._index_chg_pct(), self._turnover)

    # ═══════════════════════════════════════════════════════
    #  物品行 → 传导链抽屉 / 行右键菜单
    # ═══════════════════════════════════════════════════════

    def _row_of(self, section: str, row: int) -> dict | None:
        """「哪个区 + 第几行」→ 行数据；越界或没有行返回 `None`。

        三张表共用一份：篮子成员表（`member`）与异动榜两区（`qualified` / `market`）。
        区名不是 `member` / `qualified` 时按全市场处理 —— 与 `openMover` 的既有口径一致
        （它原先只认 `qualified`，其余一律当全市场）。
        """
        if section == "member":
            rows = self._members
        elif section == "qualified":
            rows = self._qualified
        else:
            rows = self._market
        if not 0 <= row < len(rows):
            return None
        return rows[row]

    @Slot(str, int)
    def openMover(self, section: str, row: int) -> None:
        """点异动行：右侧抽屉显示该物品的建议与 BOM 传导链（`section` 是 `qualified` / `market`）。"""
        mover = self._row_of(section, row)
        if mover is None:
            return
        self._open_detail(int(mover["typeId"]), str(mover["name"]))

    @Slot(int)
    def openMember(self, index: int) -> None:
        """点**篮子成员行**：开同一个右侧抽屉。

        用户口径：「大盘页每行物品都能点出挂单建议」—— 成员表原先点了没反应，
        而它恰恰是「这条线是谁在拉/在拖」的入口，看到某个成分异动就想点开看它的
        上游材料与挂单建议。
        """
        member = self._row_of("member", index)
        if member is None:
            return
        self._open_detail(int(member["typeId"]), str(member["name"]))

    def _open_detail(self, type_id: int, name: str) -> None:
        return _chains_mod._open_detail(self, type_id, name)

    # ── 行右键菜单 ──────────────────────────────────────────

    @Slot(str, int)
    def copyName(self, section: str, row: int) -> None:
        return _chains_mod.copyName(self, section, row)

    def _insert_watchlist_item(self, type_id: int, name: str) -> None:
        return _chains_mod._insert_watchlist_item(self, type_id, name)

    @Slot(int, str)
    def addToWatchlistById(self, type_id: int, name: str = "") -> None:
        return _chains_mod.addToWatchlistById(self, type_id, name)

    @Slot(int)
    @Slot(str, int)
    def addToWatchlist(self, section_or_type_id: str | int, row: int | None = None) -> None:
        return _chains_mod.addToWatchlist(self, section_or_type_id, row)

    @Slot(str, int)
    def addToPlan(self, section: str, row: int) -> None:
        return _chains_mod.addToPlan(self, section, row)

    @Slot(int, str, result=bool)
    def toggleWatchlistById(self, type_id: int, name: str = "") -> bool:
        return _chains_mod.toggleWatchlistById(self, type_id, name)

    @Slot(int, str, result=bool)
    def addToPlanById(self, type_id: int, name: str = "") -> bool:
        return _chains_mod.addToPlanById(self, type_id, name)

    def _set_action_status(self, text: str) -> None:
        """把行操作的结果写进页面状态栏（`statusText`）—— 成功与失败都要说清。"""
        self._status_text = str(text)
        self.refreshStateChanged.emit()

    def _load_advice(self, type_id: int) -> dict:
        return _chains_mod._load_advice(self, type_id)

    @Slot()
    def closeDetail(self) -> None:
        return _chains_mod.closeDetail(self)

    # ═══════════════════════════════════════════════════════
    #  「刷新指数」（后台线程）
    # ═══════════════════════════════════════════════════════

    @Slot()
    def on_shown(self) -> None:
        """外壳把本页切到前台时的钩子（`ui_qml/monitor_page.py` 的转发器会调两个桥）。

        只重读一遍本地数据（`refresh`）—— 切回来该看到新的，且都是本地库的快照读，
        不同步做重活。

        ⚠️ **不**在这里自动跑 `refreshIndex()`：那要聚合几十万行 `price_history`，
        每次切页都来一遍是浪费（用户手上有「刷新指数」按钮，空态文案也指着它）；
        更要紧的是测试/首次运行时它会对 market.db 产生真实写入副作用。
        首次打开若指数物化表是空的，页面会显示「点右上『刷新指数』」。
        """
        self.refresh()

    @Slot()
    def dismissGuide(self) -> None:
        """关掉首次使用引导，并**落盘**（用户口径：「这个初始提示每次开启都会显示」）。

        与「置顶」那种只对本次会话有效的开关不同：引导是「学会一次就够」的东西，
        下次启动不该再弹。落盘位置与「可制造物品」窗口的设置同目录（`paths.data_dir()`）。
        """
        if not self._guide_visible:
            return
        self._guide_visible = False
        self.guideChanged.emit()
        try:
            payload = _read_settings()
            payload["guide_dismissed"] = True
            _write_settings(payload)
        except Exception:
            # 吞的是「写设置文件」这类失败（磁盘只读/路径不可用）—— 引导下次还会弹，
            # 但不该因此影响页面使用
            log.exception("保存大盘页设置失败（引导下次仍会显示）")

    @Slot(int)
    def setRangeIndex(self, index: int) -> None:
        """切折线图的时间粒度（近 7/30/90/180 天）—— 只切已加载的点，不重读库。"""
        if not 0 <= index < len(RANGE_OPTIONS) or index == self._range_index:
            return
        self._range_index = int(index)
        self._range_days = RANGE_OPTIONS[self._range_index]
        # 粒度也落盘（下次打开还是这个粒度）；失败只记日志，不影响切换
        try:
            settings = _read_settings()
            settings["range_index"] = self._range_index
            _write_settings(settings)
        except Exception:
            log.exception("保存折线粒度失败")
        self._rebuild_series()
        self._sync_selected_chain()
        # 图例的「现值 · 30 日涨跌」在重建后要重新贴上
        by_key = {card["key"]: card for card in self._cards}
        for line in self._series:
            card = by_key.get(line["key"]) or {}
            chg = _as_float(card.get("chg30"))
            line["note"] = card.get("valueText", _DASH) + ("" if chg is None else f" · 30日 {_pct(chg)}")
        self.dataChanged.emit()

    @Slot(int, result=dict)
    def pointDetail(self, index: int) -> dict:
        return _history_mod.pointDetail(self, index)

    @Slot(int, int, result=dict)
    def rangeStats(self, fromIndex: int, toIndex: int) -> dict:
        return _history_mod.rangeStats(self, fromIndex, toIndex)

    @Slot(int)
    def setChartHeight(self, height: int) -> None:
        """记住主图高度（拖动松手时调一次；拖动过程中别写盘）。"""
        value = _clamp_chart_height(height)
        if value == self._chart_height:
            return
        self._chart_height = value
        try:
            settings = _read_settings()
            settings["chart_height"] = value
            _write_settings(settings)
        except Exception:
            # 吞的是「写设置文件」失败（磁盘只读/路径不可用）：下次打开回默认高度，不该影响用图
            log.exception("保存图表高度失败（下次打开恢复默认高度）")
        self.chartChanged.emit()

    @Slot(int)
    def setItemHistoryRange(self, index: int) -> None:
        return _history_mod.setItemHistoryRange(self, index)

    def _load_item_history(self, type_id: int, name: str) -> None:
        return _history_mod._load_item_history(self, type_id, name)

    def _rebuild_item_history(self) -> None:
        return _history_mod._rebuild_item_history(self)

    @Slot()
    def refreshChains(self) -> None:
        return _chains_mod.refreshChains(self)

    @Slot(object)
    def _on_barometer_ready(self, baro: object) -> None:
        if isinstance(baro, dict) and baro:
            self._apply_barometer(baro)
            self.dataChanged.emit()

    @Slot()
    def _on_chains_refreshed(self) -> None:
        return _chains_mod._on_chains_refreshed(self)

    @Slot(str)
    def _on_chains_failed(self, message: str) -> None:
        return _chains_mod._on_chains_failed(self, message)

    @Slot()
    def refreshIndex(self) -> None:
        """顶部「刷新指数」（宏观 MER 视图）：重算 `market_index_daily` 物化表（QThread，不卡 UI）。"""
        if self._busy:
            return
        self._busy = True
        self._status_text = "正在重算宏观 MER 5 大指数…"
        self.refreshStateChanged.emit()

        from ui_qml.workers.trade_workers import spawn

        worker = IndexRefreshWorker(self._region_id())
        self._worker = worker
        worker.chains_ready_signal.connect(self._on_chains_ready)
        worker.finished_signal.connect(self._on_index_refreshed)
        worker.failed_signal.connect(self._on_index_failed)
        spawn(worker)

    @Slot(object)
    def _on_chains_ready(self, chains: object) -> None:
        return _chains_mod._on_chains_ready(self, chains)

    def _on_index_refreshed(self, written: int) -> None:
        self._busy = False
        # 重算完成 → 强制重读一次（绕开 `_REFRESH_TTL_S`：物化表刚变，缓存必须作废）
        self.refresh(force=True)
        self._status_text = f"指数已重算（写入 {written} 行日指数）· 就绪"
        self.refreshStateChanged.emit()

    def _on_index_failed(self, message: str) -> None:
        self._busy = False
        self._status_text = f"重算指数失败：{message}"
        self.refreshStateChanged.emit()

    # ── Track 2 新增：同步总线 / 工业锚点 / Multibuy / LP 增强 / 0-Token AI 预警 ──

    def _active_hangar_id(self) -> int | None:
        try:
            ai_bridge = getattr(self._shell, "_ai_bridge", None)
            if ai_bridge is not None:
                hid = int(getattr(ai_bridge, "_hangar_id", 0) or 0)
                if hid > 0:
                    return hid
            from services import inventory_manager

            hangars = list(inventory_manager.get_hangars() or [])
            if hangars and isinstance(hangars[0], dict):
                hid = int(hangars[0].get("id") or 0)
                return hid if hid > 0 else None
        except Exception:
            log.debug("读取默认机库失败", exc_info=True)
        return None

    def _on_sync_event(self, domains: Any = None, generation: int = 0) -> None:
        """响应 data_sync_service 的同步完成事件（可能来自后台线程，仅发射 Queued 信号回主线程）。"""
        try:
            self._syncEventArrived.emit(domains, int(generation or 0))
        except RuntimeError:
            log.debug("桥接对象已销毁，忽略同步事件信号", exc_info=True)

    @Slot(object, int)
    def _apply_sync_event(self, domains: Any = None, generation: int = 0) -> None:
        """在 Qt 主线程安全失效内存缓存并刷新页面与 0-Token 预警。"""
        _ = domains
        gen = int(generation or 0)
        self._cache_generation = max(self._cache_generation + 1, gen)
        self._kline_cache.clear()
        self._catalog_search_cache.clear()
        self.refresh(True)
        self.refreshAiAlerts()

    def _load_industrial_anchors(self, type_id: int) -> list[dict[str, Any]]:
        return _chains_mod._load_industrial_anchors(self, type_id)

    def _resolve_item_name(self, type_id: int) -> str:
        return _chains_mod._resolve_item_name(self, type_id)

    @Slot(int, int, result=str)
    def copyMultibuyById(self, type_id: int, qty: int = 1) -> str:
        return _chains_mod.copyMultibuyById(self, type_id, qty)

    @Slot(str, result=str)
    def copyMultibuyText(self, text: str) -> str:
        return _chains_mod.copyMultibuyText(self, text)

    @Slot(int, int, result="QVariantMap")  # type: ignore[arg-type]
    def getLpBpcBreakdown(self, bpc_type_id: int, runs: int = 1) -> dict[str, Any]:
        return _history_mod.getLpBpcBreakdown(self, bpc_type_id, runs)

    @staticmethod
    def _favorite_lp_corps_path() -> str:
        return os.path.join(data_dir(), "lp_favorite_corps.json")

    def _load_favorite_lp_corps(self) -> list[str]:
        return _history_mod._load_favorite_lp_corps(self)

    def _save_favorite_lp_corps(self) -> None:
        return _history_mod._save_favorite_lp_corps(self)

    @Slot(str)
    def toggleFavoriteLpCorp(self, corp_name: str) -> None:
        return _history_mod.toggleFavoriteLpCorp(self, corp_name)

    @Slot(bool)
    def setLpFavOnly(self, enabled: bool) -> None:
        return _history_mod.setLpFavOnly(self, enabled)

    @Slot(str)
    def setLpSortBy(self, sort_by: str) -> None:
        return _history_mod.setLpSortBy(self, sort_by)

    @Slot()
    def refreshAiAlerts(self) -> None:
        return _history_mod.refreshAiAlerts(self)

    @Slot()
    def shutdown(self) -> None:
        """页面/外壳销毁前收尾在跑的线程（宿主先走而线程还在跑 → Qt 直接 abort）。"""
        from ui_qml.workers.lifecycle import drop_worker

        if getattr(self, "_sync_subscribed", False):
            try:
                from services import data_sync_service

                unsub_fn = getattr(data_sync_service, "unsubscribe_sync_event", None)
                if callable(unsub_fn):
                    unsub_fn(self._on_sync_event)
            except Exception:
                log.debug("取消订阅 data_sync_service 同步事件失败", exc_info=True)
            self._sync_subscribed = False
        if self._shell is not None and getattr(self._shell, "_market_pulse_bridge", None) is self:
            try:
                self._shell._market_pulse_bridge = None  # type: ignore[attr-defined]
            except Exception:
                log.debug("解除 shell._market_pulse_bridge 引用失败", exc_info=True)

        # 五个 worker 都要收：`_worker`（刷新指数）、`_chain_worker`（刷新产业链）、`_load_worker`（整页读取）、`_lp_worker`（LP 同步）、`_everef_worker`（EVE Ref 历史补齐）
        for attr in ("_worker", "_chain_worker", "_load_worker", "_lp_worker", "_everef_worker", "_catalog_worker"):
            worker = getattr(self, attr, None)
            if worker is not None:
                drop_worker(worker, cancel=True)
                setattr(self, attr, None)
        for cworker in list(getattr(self, "_catalog_workers", None) or ()):
            drop_worker(cworker, cancel=True)
        if hasattr(self, "_catalog_workers"):
            self._catalog_workers.clear()
        self._loading = False
        self._chain_busy = False
        self._lp_sync_busy = False
        self._everef_busy = False
