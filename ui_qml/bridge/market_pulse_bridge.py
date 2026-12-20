"""市场大盘 bridge —— QML 与「指数 / 异动 / BOM 传导链」三个服务之间的唯一通道。

已拆分：
- `ui_qml/bridge/market_pulse_formatters.py`：纯格式化 / 视图 dict 装配 / 诊断文案
- `ui_qml/bridge/market_pulse_cache.py`：设置/磁盘缓存 JSON I/O、TTL 与代际守卫、LRU 缓存
- `ui_qml/bridge/market_pulse_workers.py`：6 个后台 QThread worker 与整页并行读取
"""

from __future__ import annotations

import json
import math
import os
import time
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Property, QObject, QThread, Signal, Slot
from PySide6.QtGui import QGuiApplication

from core.constants import TRADE_HUB_IDS
from core.logger import log
from core.paths import data_dir
from ui_qml.bridge import market_pulse_cache as _cache_mod
from ui_qml.bridge import market_pulse_workers as _workers_mod
from ui_qml.bridge.market_pulse_cache import (
    _CACHE_MAX_AGE_S,
    _CACHE_SCHEMA_VERSION,
    _REFRESH_TTL_S,
    CatalogSearchLRUCache,
    _atomic_write_json,
    _cache_path,
    _current_sync_cache_generation,
    _read_json,
    _read_settings,
    _write_settings,
)
from ui_qml.bridge.market_pulse_formatters import (
    _ALERT_SOURCE_LABELS,
    _CHAIN_DEPTH,
    _CHAIN_FALLBACK_LABELS,
    _CHAIN_FALLBACK_SUBTITLES,
    _DASH,
    _EMPTY_ADVICE,
    _EMPTY_BAROMETER,
    _GUIDE_TEXT,
    _HUB_MIN_DAYS,
    _MEMBER_CAP,
    _MOVER_DAYS,
    _MOVER_DISPLAY_CAP,
    _SERIES_TOKENS,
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
    _advice_view,
    _as_float,
    _calc_sales_tax_pct,
    _calc_training_profile_defaults,
    _card_meta,
    _card_view,
    _chain_view,
    _change_at,
    _chg_display_text,
    _chg_token,
    _clamp_chart_height,
    _clamp_item_range_index,
    _clamp_range_index,
    _contrast_color,
    _detail_note,
    _diagnosis,
    _divergence,
    _format_catalog_row,
    _format_chain_profit_summary,
    _format_data_time,
    _format_macro_sector,
    _format_sp_cost_row,
    _int_text,
    _isk_compact,
    _longest_dates,
    _member_view,
    _members_by_key,
    _mover_view,
    _num,
    _pct,
    _pp_text,
    _ratio,
    _series_views,
    _share,
    _short_date,
    _spread_fill_hex,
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
        "QVariantList", lambda self: list(self._favorite_lp_corps), notify=favoriteLpCorpsChanged
    )  # type: ignore[arg-type]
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
        sales_tax_pct = _calc_sales_tax_pct(self._tax_accounting)
        # 优先纯内存重算（零 SQLite 查库，<1ms，彻底消除点击属性/脑插/生物学卡死）
        if self._raw_barometer_cache:
            try:
                chain_svc = _chain_service()
                recompute_fn = getattr(chain_svc, "recompute_economic_barometer_in_memory", None)
                if callable(recompute_fn):
                    recomputed = recompute_fn(
                        self._raw_barometer_cache,
                        days=self._barometer_days,
                        remap_mode=self._sp_remap_mode,
                        implant_bonus=self._sp_implant_bonus,
                        biology_level=self._sp_biology_level,
                        sp_tier=self._sp_tier,
                        sales_tax_pct=sales_tax_pct,
                        monthly_plex=self._sp_monthly_plex,
                    )
                    if isinstance(recomputed, dict) and recomputed:
                        self._apply_barometer(recomputed, update_cache=False)
                        self.barometerChanged.emit()
                        return
            except Exception:
                log.debug("纯内存重算经济晴雨表回退到查库", exc_info=True)

        raw: dict[str, Any] = {}
        try:
            chain_svc = _chain_service()
            fn = getattr(chain_svc, "get_economic_barometer", None)
            if callable(fn):
                try:
                    raw = dict(
                        fn(
                            region_id=self._region_id(),
                            days=max(365, self._barometer_days),
                            remap_mode=self._sp_remap_mode,
                            implant_bonus=self._sp_implant_bonus,
                            biology_level=self._sp_biology_level,
                            sp_tier=self._sp_tier,
                            sales_tax_pct=sales_tax_pct,
                            monthly_plex=self._sp_monthly_plex,
                        )
                        or {}
                    )
                except TypeError:
                    try:
                        raw = dict(fn(region_id=self._region_id(), days=self._barometer_days) or {})
                    except TypeError:
                        raw = dict(fn(region_id=self._region_id()) or {})
        except Exception:
            log.exception("刷新经济晴雨表失败 days=%s", self._barometer_days)
            raw = {}
        self._apply_barometer(raw, update_cache=True)
        self.barometerChanged.emit()

    @Slot(int, int)
    def setTaxSkills(self, accounting: int, broker: int) -> None:
        """设置角色税率技能等级（会计学 / 经纪人关系学）并刷新晴雨表与 LP 兑换率。"""
        self._tax_accounting = max(0, min(5, int(accounting)))
        self._tax_broker = max(0, min(5, int(broker)))
        self._reload_barometer_sync()
        self.filterLpStoreV2(
            self._lp_selected_faction,
            self._lp_selected_corp_id,
            self._lp_min_daily_isk,
            self._lp_price_mode,
            self._lp_search_query,
            self._lp_offer_type,
        )

    @Slot(int)
    def setBarometerDays(self, days: int) -> None:
        """切换 PLEX / 脑浆晴雨表时间窗口：90 / 180 / 365 天。"""
        target = int(days or DEFAULT_BAROMETER_DAYS)
        if target not in BAROMETER_DAY_OPTIONS:
            target = DEFAULT_BAROMETER_DAYS
        if target == self._barometer_days and self._barometer.get("days") == target:
            return
        self._barometer_days = target
        self._reload_barometer_sync()

    @Slot(str, int, int, str)
    def setSpProfile(self, remap_mode: str, implant_bonus: int, biology_level: int, sp_tier: str) -> None:
        """切换技能训练与注入器档位画像并重算 SP 获取成本表。"""
        self._sp_remap_mode = str(remap_mode or "optimal")
        self._sp_implant_bonus = max(0, min(5, int(implant_bonus)))
        self._sp_biology_level = max(0, min(5, int(biology_level)))
        self._sp_tier = str(sp_tier or "50m_80m")
        self._reload_barometer_sync()

    @Slot(float)
    def setSpMonthlyPlex(self, plex_count: float) -> None:
        """设置自定义月卡 PLEX 折算数量（50..1000）并纯内存重算晴雨表（<1ms）。"""
        val = max(50.0, min(1000.0, float(plex_count or 500.0)))
        if abs(val - self._sp_monthly_plex) < 1e-6:
            return
        self._sp_monthly_plex = val
        self._reload_barometer_sync()

    def _sp_holdings_path(self) -> str:
        return os.path.join(data_dir(), "sp_holdings_cost.json")

    def _load_sp_holdings_disk(self) -> dict[str, Any]:
        raw = _read_json(self._sp_holdings_path())
        return {
            "plexQty": int(_as_float(raw.get("plexQty")) or 0),
            "plexCost": float(_as_float(raw.get("plexCost")) or 0.0),
            "extQty": int(_as_float(raw.get("extQty")) or 0),
            "extCost": float(_as_float(raw.get("extCost")) or 0.0),
            "injQty": int(_as_float(raw.get("injQty")) or 0),
            "injCost": float(_as_float(raw.get("injCost")) or 0.0),
        }

    @Property("QVariantMap", notify=barometerChanged)
    def spHoldings(self) -> dict[str, Any]:
        h = dict(self._sp_holdings)
        plex_p = _as_float(self._raw_barometer_cache.get("plex_price")) or 0.0
        ext_p = _as_float(self._raw_barometer_cache.get("extractor_price")) or 0.0
        inj_p = _as_float(self._raw_barometer_cache.get("injector_price")) or 0.0
        tax_rate = _calc_sales_tax_pct(self._tax_accounting) / 100.0

        def _calc_row(label: str, qty: int, cost: float, mkt: float) -> dict[str, Any]:
            pnl_unit = (mkt * (1.0 - tax_rate) - cost) if (mkt > 0 and cost > 0) else 0.0
            pnl_total = pnl_unit * qty if qty > 0 else 0.0
            pnl_pct = (pnl_unit / cost * 100.0) if (mkt > 0 and cost > 0) else None
            return {
                "label": label,
                "qty": qty,
                "cost": cost,
                "costText": _isk_compact(cost) if cost > 0 else _DASH,
                "mktText": _isk_compact(mkt) if mkt > 0 else _DASH,
                "pnlTotal": pnl_total,
                "pnlTotalText": (_isk_compact(pnl_total) if pnl_total >= 0 else ("-" + _isk_compact(abs(pnl_total))))
                if (qty > 0 and cost > 0 and mkt > 0)
                else _DASH,
                "pnlPctText": _pct(pnl_pct) if pnl_pct is not None else _DASH,
                "pnlToken": _chg_token(pnl_pct),
            }

        rows = [
            _calc_row("PLEX", h["plexQty"], h["plexCost"], plex_p),
            _calc_row("技能提取器", h["extQty"], h["extCost"], ext_p),
            _calc_row("大型技能注入器", h["injQty"], h["injCost"], inj_p),
        ]
        has_active_holding = any(
            (int(r.get("qty") or 0) > 0 and float(r.get("cost") or 0.0) > 0.0 and r.get("mktText") != _DASH)
            for r in rows
        )
        total_pnl = sum(r["pnlTotal"] for r in rows)
        h["rows"] = rows
        h["totalPnlText"] = (
            (
                "0 ISK"
                if total_pnl == 0
                else (_isk_compact(total_pnl) if total_pnl > 0 else ("-" + _isk_compact(abs(total_pnl))))
            )
            if (has_active_holding or total_pnl != 0)
            else _DASH
        )
        h["totalPnlToken"] = "ACCENT_GREEN" if total_pnl > 0 else ("ACCENT_RED" if total_pnl < 0 else "TEXT_SECONDARY")
        return h

    @Property(str, notify=barometerChanged)
    def brainChartMode(self) -> str:
        return self._brain_chart_mode

    @Property(int, notify=barometerChanged)
    def spCharCount(self) -> int:
        return self._sp_char_count

    def _rebuild_brain_chart_series(self) -> None:
        """仅基于已缓存的拔脑序列重建图表曲线（切模式/切角色数不重跑 _reload_barometer_sync）。"""
        brain_bars = self._brain_chart_series_raw.get("tube") or []
        mg_raw = self._brain_chart_series_raw.get("monthly_gross") or []
        mn_raw = self._brain_chart_series_raw.get("monthly_net") or []
        mult = max(1, int(self._sp_char_count))
        if self._brain_chart_mode == "monthly_net" and mn_raw:
            vals = [round((float(v) * mult) / 1e6, 2) for v in mn_raw]
            lbl = f"{mult}号月净利 (扣月卡, M ISK)" if mult > 1 else "单号月净利 (扣月卡, M ISK)"
            tok = "ACCENT_CYAN"
        elif self._brain_chart_mode == "monthly_gross" and mg_raw:
            vals = [round((float(v) * mult) / 1e6, 2) for v in mg_raw]
            lbl = f"{mult}号月拔脑毛利 (M ISK)" if mult > 1 else "单号月拔脑毛利 (M ISK)"
            tok = "ACCENT_YELLOW"
        else:
            vals = [round(float(v) / 1e6, 2) for v in brain_bars]
            lbl = "单管扣税净利 (M ISK)"
            tok = "ACCENT_GREEN"
        brain_profit_series = (
            [
                {
                    "label": lbl,
                    "color": _contrast_color(tok),
                    "points": [{"x": i, "y": y} for i, y in enumerate(vals)],
                }
            ]
            if vals
            else []
        )
        updated = dict(self._barometer)
        updated["brainProfitSeries"] = brain_profit_series
        self._barometer = updated
        self.barometerChanged.emit()

    @Slot(str)
    def setBrainChartMode(self, mode: str) -> None:
        m = str(mode or "tube").strip()
        if m not in ("tube", "monthly_gross", "monthly_net"):
            m = "tube"
        if m != self._brain_chart_mode:
            self._brain_chart_mode = m
            if self._raw_barometer_cache or any(self._brain_chart_series_raw.values()):
                self._rebuild_brain_chart_series()
            else:
                self._reload_barometer_sync()

    @Slot(int)
    def setSpCharCount(self, count: int) -> None:
        n = max(1, min(50, int(count or 1)))
        if n != self._sp_char_count:
            self._sp_char_count = n
            if self._raw_barometer_cache or any(self._brain_chart_series_raw.values()):
                self._rebuild_brain_chart_series()
            else:
                self._reload_barometer_sync()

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
        """保存用户自定义的 PLEX / 脑抽 / 脑浆持仓量与买入均价并纯内存重算浮盈。"""
        self._sp_holdings = {
            "plexQty": max(0, int(plex_qty or 0)),
            "plexCost": max(0.0, float(plex_cost or 0.0)),
            "extQty": max(0, int(ext_qty or 0)),
            "extCost": max(0.0, float(ext_cost or 0.0)),
            "injQty": max(0, int(inj_qty or 0)),
            "injCost": max(0.0, float(inj_cost or 0.0)),
        }
        try:
            _atomic_write_json(self._sp_holdings_path(), self._sp_holdings)
        except Exception:
            log.warning("保存 PLEX/脑浆持仓失败", exc_info=True)
        self.barometerChanged.emit()

    @Slot()
    def loadSpHoldingsFromAssets(self) -> None:
        """从本地机库库存自动读取 PLEX(44992) / 脑抽(40519) / 大脑浆(40520) 持有数量。"""
        try:
            from services import inventory_manager

            hangars = inventory_manager.get_hangars() or []
            counts = {44992: 0, 40519: 0, 40520: 0}
            for hg in hangars:
                hid = int(hg.get("id") or 0)
                if hid <= 0:
                    continue
                for row in inventory_manager.get_inventory_rows(hid) or []:
                    tid = int(row.get("type_id") or 0)
                    if tid in counts:
                        counts[tid] += int(row.get("quantity") or 0)
            self._sp_holdings["plexQty"] = counts[44992]
            self._sp_holdings["extQty"] = counts[40519]
            self._sp_holdings["injQty"] = counts[40520]
            try:
                _atomic_write_json(self._sp_holdings_path(), self._sp_holdings)
            except Exception:
                log.warning("保存同步后的 PLEX/脑浆持仓失败", exc_info=True)
            self.barometerChanged.emit()
        except Exception:
            log.debug("从机库读取 PLEX/脑浆持仓失败", exc_info=True)

    def _current_cache_gen(self) -> int:
        try:
            from services.data_sync_service import get_cache_generation

            return int(get_cache_generation()) + int(self._cache_generation)
        except Exception:
            return int(self._cache_generation)

    @Slot(int)
    def selectKlineItem(self, typeId: int) -> None:
        """加载单个物品 K 线/分时数据并切换 chartMode='kline'（带 64 条 LRU 缓存与版本号校验）。"""
        tid = int(typeId or 0)
        if tid <= 0:
            return
        cache_key = (tid, int(self._region_id()), int(self._range_days or 180))
        kline_gen = self._current_cache_gen()
        cached_entry = self._kline_cache.get(cache_key)
        if isinstance(cached_entry, dict) and cached_entry.get("_gen") == kline_gen:
            # LRU touch
            self._kline_cache.pop(cache_key, None)
            self._kline_cache[cache_key] = cached_entry
            raw = dict(cached_entry.get("raw") or {})
        else:
            raw = {}
            try:
                chain_svc = _chain_service()
                fn = getattr(chain_svc, "get_item_kline", None)
                if callable(fn):
                    try:
                        raw = dict(fn(tid, region_id=self._region_id(), days=self._range_days or 180) or {})
                    except TypeError:
                        raw = dict(fn(tid, region_id=self._region_id()) or {})
            except Exception:
                log.exception("读取物品 K 线失败 type_id=%s", tid)
                raw = {}
            if len(self._kline_cache) >= 64 and cache_key not in self._kline_cache:
                oldest = next(iter(self._kline_cache))
                self._kline_cache.pop(oldest, None)
            self._kline_cache[cache_key] = {"_gen": kline_gen, "raw": dict(raw)}
        candles = list(raw.get("candles") or [])
        dates = [_short_date(str(d)) for d in (raw.get("dates") or [c.get("date", "") for c in candles])]
        price_val = raw.get("price")
        if price_val is None and candles:
            price_val = candles[-1].get("close")
        chg1_val = raw.get("chg_1d") if "chg_1d" in raw else raw.get("chg1d")
        if chg1_val is None and candles:
            chg1_val = candles[-1].get("chg_pct")
        self._kline_data = {
            "type_id": tid,
            "name": str(raw.get("name") or tid),
            "priceText": _num(price_val),
            "chg1dText": _pct(chg1_val),
            "chg1dToken": _chg_token(chg1_val),
            "dates": dates,
            "candles": candles,
            "intraday": list(raw.get("intraday") or []),
            "refLines": list(raw.get("ref_lines") or raw.get("refLines") or []),
        }
        self._kline_ref_lines = self._load_industrial_anchors(tid)
        self.klineRefLinesChanged.emit()
        self._chart_mode = "kline"
        self.chartChanged.emit()

    @Slot(str)
    def selectChain(self, key: str) -> None:
        """选中某条产业链卡（合并信号发射，缓存命中单次原子刷新，未命中异步查询不卡主线程）。"""
        target = str(key or "")
        if not target or target == self._selected_chain_key:
            return
        self._selected_chain_key = target
        for card in self._dynamic_chains:
            card["selected"] = card.get("key") == target
        self._sync_selected_chain()
        # 缓存命中时先更新 _chain_catalog_rows 再发射信号，避免 QML 列表二次重绘
        gen = self._current_cache_gen()
        cache_key = (target, "", "product", int(self._region_id()))
        cached_val = self._catalog_search_cache.get(cache_key)
        if isinstance(cached_val, tuple) and len(cached_val) == 2 and cached_val[0] == gen:
            self._catalog_search_cache.pop(cache_key, None)
            self._catalog_search_cache[cache_key] = cached_val
            self._chain_catalog_query = ""
            self._chain_catalog_role = "product"
            self._catalog_search_seq += 1
            self._chain_catalog_rows = list(cached_val[1])
            self.chainSelectionChanged.emit()
            self.chainCatalogChanged.emit()
            return
        self.chainSelectionChanged.emit()
        self._run_catalog_search("", "product", emit=True, async_on_miss=True)

    @Slot(str, str)
    def searchChainCatalog(self, query: str, role: str = "product") -> None:
        """搜索当前产业链的完整物品目录（优先调后端 search_chain_catalog，带 64 条 LRU 缓存与异步后台检索）。"""
        use_async = QGuiApplication.instance() is not None
        self._run_catalog_search(query, role, emit=True, async_on_miss=use_async)

    def _store_catalog_cache(
        self, cache_key: tuple[str, str, str, int], formatted: list[dict[str, Any]], gen: int
    ) -> None:
        if len(self._catalog_search_cache) >= 64 and cache_key not in self._catalog_search_cache:
            oldest = next(iter(self._catalog_search_cache))
            self._catalog_search_cache.pop(oldest, None)
        self._catalog_search_cache[cache_key] = (gen, list(formatted))  # type: ignore[assignment]

    def _on_catalog_search_done(
        self, seq: int, cache_key: object, formatted: list[dict[str, Any]], gen: int
    ) -> None:
        if isinstance(cache_key, tuple) and len(cache_key) == 4:
            self._store_catalog_cache(cache_key, formatted, int(gen))
        if int(seq) != self._catalog_search_seq:
            return
        self._chain_catalog_rows = list(formatted)
        self.chainCatalogChanged.emit()

    def _run_catalog_search(
        self,
        query: str,
        role: str = "product",
        *,
        emit: bool = True,
        async_on_miss: bool = False,
    ) -> None:
        q = str(query or "").strip()
        r = str(role or "product").strip() or "product"
        self._chain_catalog_query = q
        self._chain_catalog_role = r
        self._catalog_search_seq += 1
        seq = self._catalog_search_seq
        gen = self._current_cache_gen()
        region_id = int(self._region_id())
        chain_key = str(self._selected_chain_key or "")
        cache_key = (chain_key, q, r, region_id)
        cached_val = self._catalog_search_cache.get(cache_key)
        if isinstance(cached_val, tuple) and len(cached_val) == 2 and cached_val[0] == gen:
            self._catalog_search_cache.pop(cache_key, None)
            self._catalog_search_cache[cache_key] = cached_val
            self._chain_catalog_rows = list(cached_val[1])
            if emit:
                self.chainCatalogChanged.emit()
            return

        if async_on_miss and QGuiApplication.instance() is not None:
            if self._chain_catalog_rows:
                self._chain_catalog_rows = []
                if emit:
                    self.chainCatalogChanged.emit()
            worker = _CatalogSearchWorker(
                seq=seq,
                chain_key=chain_key,
                query=q,
                role=r,
                region_id=region_id,
                cache_gen=gen,
                fallback_components=list(self._chain_components),
                parent=self,
            )
            workers = getattr(self, "_catalog_workers", None)
            if workers is None:
                workers = []
                self._catalog_workers = workers
            workers.append(worker)

            def _cleanup_catalog_worker(w=worker) -> None:
                try:
                    workers.remove(w)
                except ValueError:
                    log.debug("目录搜索 worker 已从活动列表移除", exc_info=True)
                if getattr(self, "_catalog_worker", None) is w:
                    self._catalog_worker = None
                w.deleteLater()

            worker.loaded_signal.connect(self._on_catalog_search_done)
            worker.finished.connect(_cleanup_catalog_worker)
            self._catalog_worker = worker
            worker.start()
            return

        raw_rows: list[dict[str, Any]] | None = None
        try:
            chain_svc = _chain_service()
            fn = getattr(chain_svc, "search_chain_catalog", None)
            if callable(fn) and chain_key:
                try:
                    raw_rows = list(
                        fn(
                            chain_key,
                            query=q,
                            role=r,
                            region_id=region_id,
                        )
                        or []
                    )
                except TypeError:
                    raw_rows = list(fn(chain_key, query=q, role=r) or [])
        except Exception:
            log.debug("search_chain_catalog 调用失败，退回内存过滤", exc_info=True)
            raw_rows = None
        if raw_rows is not None:
            formatted = [_format_catalog_row(item) for item in raw_rows]
        else:
            q_low = q.lower()
            filtered = [
                c
                for c in self._chain_components
                if (r in ("all", "") or str(c.get("role") or "") == r)
                and (not q_low or q_low in str(c.get("name") or "").lower() or q_low == str(c.get("typeId") or ""))
            ]
            formatted = [_format_catalog_row(item) for item in filtered]
        self._store_catalog_cache(cache_key, formatted, self._current_cache_gen())
        self._chain_catalog_rows = formatted
        if emit:
            self.dataChanged.emit()

    @Slot(str, int, float, str, str)
    def filterLpStore(self, faction: str, corp_id: int, min_daily_isk: float, price_mode: str, query: str) -> None:
        """按势力 / 公司 / 最低日成交额 / 价格口径 / 关键词筛选 LP 商店兑换率。"""
        self.filterLpStoreV2(faction, corp_id, min_daily_isk, price_mode, query, self._lp_offer_type)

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
        """按势力 / 公司 / 最低日成交额 / 价格口径 / 关键词 / 兑换类型筛选 LP 商店兑换率。"""
        self._lp_selected_faction = str(faction or "").strip()
        try:
            self._lp_selected_corp_id = max(0, int(corp_id or 0))
        except (TypeError, ValueError):
            self._lp_selected_corp_id = 0
        try:
            self._lp_min_daily_isk = max(0.0, float(min_daily_isk or 0.0))
        except (TypeError, ValueError):
            self._lp_min_daily_isk = 0.0
        self._lp_price_mode = str(price_mode or "sell").strip() or "sell"
        self._lp_search_query = str(query or "").strip()
        self._lp_offer_type = str(offer_type or "all").strip() or "all"
        sales_tax_pct = _calc_sales_tax_pct(self._tax_accounting)
        if self._lp_full_rows:
            self._apply_lp_memory_filter(sales_tax_pct=sales_tax_pct)
            self.lpChanged.emit()
            return

        raw: dict[str, Any] = {}
        try:
            lp_svc = _lp_store_service()
            fn = getattr(lp_svc, "get_lp_exchange_rates", None)
            if callable(fn):
                try:
                    raw = dict(
                        fn(
                            region_id=self._region_id(),
                            limit=0,
                            sales_tax_pct=sales_tax_pct,
                        )
                        or {}
                    )
                except TypeError:
                    raw = dict(fn(region_id=self._region_id()) or {})
        except Exception:
            log.exception("筛选 LP 商店兑换率失败")
            raw = {}
        self._apply_lp_rates(raw, is_full_load=True)
        self.lpChanged.emit()

    @Slot()
    def syncLpStore(self) -> None:
        """后台线程同步公开 LP 表。"""
        if self._lp_sync_busy:
            return
        self._lp_sync_busy = True
        self._status_text = "正在同步公开 LP 商店数据…"
        self.lpChanged.emit()
        self.refreshStateChanged.emit()

        from ui_qml.workers.trade_workers import spawn

        worker = LpSyncWorker(self._region_id())
        self._lp_worker = worker
        worker.finished_signal.connect(self._on_lp_synced)
        worker.failed_signal.connect(self._on_lp_failed)
        spawn(worker)

    @Slot(object)
    def _on_lp_synced(self, rates: object) -> None:
        self._lp_sync_busy = False
        self._lp_worker = None
        has_active_filter = bool(
            self._lp_selected_faction
            or self._lp_selected_corp_id
            or self._lp_min_daily_isk > 0
            or self._lp_price_mode != "sell"
            or self._lp_search_query
            or self._lp_offer_type != "all"
        )
        if has_active_filter:
            self.filterLpStoreV2(
                self._lp_selected_faction,
                self._lp_selected_corp_id,
                self._lp_min_daily_isk,
                self._lp_price_mode,
                self._lp_search_query,
                self._lp_offer_type,
            )
        else:
            self._apply_lp_rates(dict(rates or {}) if isinstance(rates, dict) else {})
        self._status_text = f"LP 数据已同步（{len(self._lp_rates.get('rows') or [])} 条）"
        self.lpChanged.emit()
        self.refreshStateChanged.emit()

    @Slot(str)
    def _on_lp_failed(self, message: str) -> None:
        self._lp_sync_busy = False
        self._lp_worker = None
        self._status_text = f"同步 LP 数据失败：{message}"
        self.lpChanged.emit()
        self.refreshStateChanged.emit()

    @Slot()
    @Slot(int)
    def syncEverefHistory(self, days: int = 90) -> None:
        """后台线程从 EVE Ref 快速补齐历史行情，完成后刷新产业链。"""
        if self._everef_busy:
            return
        target_days = max(1, int(days or 90))
        self._everef_busy = True
        self._status_text = f"正在从 EVE Ref 补齐最近 {target_days} 天历史…"
        self.busyChanged.emit()
        self.refreshStateChanged.emit()

        from ui_qml.workers.trade_workers import spawn

        worker = EverefSyncWorker(self._region_id(), days=target_days)
        self._everef_worker = worker
        worker.finished_signal.connect(lambda result, d=target_days: self._on_everef_synced(result, d))
        worker.failed_signal.connect(self._on_everef_failed)
        spawn(worker)

    @Slot(object)
    def _on_everef_synced(self, result: object, days: int = 90) -> None:
        self._everef_busy = False
        self._everef_worker = None
        if isinstance(result, dict):
            written = int(_as_float(result.get("written") or result.get("rows_written") or result.get("inserted")) or 0)
        else:
            written = int(_as_float(result) or 0)
        self._status_text = f"EVE Ref 补齐 {days} 天历史（写入 {written} 条）"
        self.busyChanged.emit()
        self.refreshStateChanged.emit()
        self.refreshChains()

    @Slot(str)
    def _on_everef_failed(self, message: str) -> None:
        self._everef_busy = False
        self._everef_worker = None
        self._status_text = f"EVE Ref 历史补齐失败：{message}"
        self.busyChanged.emit()
        self.refreshStateChanged.emit()

    @Slot(str)
    def askAiChain(self, key: str) -> None:
        """请求 AI 解读某条产业链。"""
        card = next((c for c in self._dynamic_chains if c.get("key") == key), None)
        if not card:
            self.aiAskRequested.emit(f"请解读当前 EVE 市场 {key} 产业链走势与利润空间", "{}")
            return
        card_raw = card.get("raw") if isinstance(card.get("raw"), dict) else {}
        chain_movers = (
            card.get("topMovers")
            or card.get("top_movers")
            or card_raw.get("top_movers")
            or card_raw.get("topMovers")
            or (self._chain_top_movers if key == self._selected_chain_key else [])
        )
        ctx = json.dumps(
            {
                "kind": "chain",
                "key": key,
                "label": card.get("label"),
                "spread7d": card.get("spread7dText"),
                "topMovers": list(chain_movers)[:5],
            },
            ensure_ascii=False,
        )
        prompt = (
            f"请分析【{card.get('label', key)}】产业链近期原料与成品的剪刀差（7日 {card.get('spread7dText', _DASH)}），"
            "结合当前拉动 Top 5 给出排产/备料/出货建议。"
        )
        self.aiAskRequested.emit(prompt, ctx)

    @Slot(int, int, str)
    def askAiRange(self, fromIdx: int, toIdx: int, summaryJson: str) -> None:
        """请求 AI 解读拖拽框选的区间行情。"""
        try:
            summary = json.loads(summaryJson) if summaryJson else {}
        except Exception:
            summary = {}
        label = summary.get("label") or self._selected_chain_key or "当前序列"
        from_l = summary.get("fromLabel", str(fromIdx))
        to_l = summary.get("toLabel", str(toIdx))
        pct = summary.get("pctChg")
        dd = summary.get("maxDrawdown")
        pct_txt = f"{pct:+.2f}%" if isinstance(pct, (int, float)) else _DASH
        dd_txt = f"{dd:+.2f}%" if isinstance(dd, (int, float)) else _DASH
        prompt = (
            f"请解读【{label}】在区间 {from_l} → {to_l} 的行情变化"
            f"（涨跌 {pct_txt}，最大回撤 {dd_txt}），可能原因及后续操作建议。"
        )
        self.aiAskRequested.emit(prompt, str(summaryJson or "{}"))

    @Slot(int, str)
    def askAiMover(self, typeId: int, name: str) -> None:
        """请求 AI 解读单个物品异动与挂单策略。"""
        ctx = json.dumps({"kind": "item", "typeId": int(typeId), "name": str(name)}, ensure_ascii=False)
        prompt = f"请分析 EVE 物品【{name}】（type_id={typeId}）近期价格波动、流动性与挂单/制造建议。"
        self.aiAskRequested.emit(prompt, ctx)

    @Slot(int, str)
    def openItemById(self, typeId: int, name: str) -> None:
        """直接按 typeId + 名称打开右侧详情抽屉（供 Top 5 / 预警 / filteredMovers 调用）。"""
        if int(typeId) > 0:
            self._open_detail(int(typeId), str(name or typeId))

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
        self._dynamic_chains_raw = list(raw_chains or [])
        cards: list[dict] = []
        for idx, raw in enumerate(self._dynamic_chains_raw):
            key = str(raw.get("key") or f"chain_{idx}")
            label = str(raw.get("name") or raw.get("label") or _CHAIN_FALLBACK_LABELS.get(key) or key)
            raw_sub = str(raw.get("subtitle") or "")
            if not raw_sub or any(tok in raw_sub for tok in ("Ships (", "T2 Ships &", "Faction Ships &")):
                subtitle = _CHAIN_FALLBACK_SUBTITLES.get(key, raw_sub)
            else:
                subtitle = raw_sub
            base_token = _SERIES_TOKENS[idx % len(_SERIES_TOKENS)]
            color_hex = _contrast_color(str(raw.get("color") or base_token))
            spread_7d = _as_float(raw.get("spread_7d") if "spread_7d" in raw else raw.get("spread7d"))
            member_count = int(
                _as_float(raw.get("member_count") if "member_count" in raw else raw.get("memberCount")) or 0
            )
            prod_chg_7 = raw.get("product_chg_7d") if "product_chg_7d" in raw else raw.get("output_chg7")
            cost_chg_7 = raw.get("cost_chg_7d") if "cost_chg_7d" in raw else raw.get("input_chg7")
            daily_turn = _as_float(
                raw.get("daily_isk_turnover") if "daily_isk_turnover" in raw else raw.get("turnover")
            )
            profit_summary = _format_chain_profit_summary(prod_chg_7, cost_chg_7, spread_7d)
            cards.append(
                {
                    "key": key,
                    "label": label,
                    "subtitle": subtitle,
                    "color": color_hex,
                    "memberCount": member_count,
                    "spread7d": spread_7d,
                    "spread7dText": _pct(spread_7d),
                    "spread7dToken": _chg_token(spread_7d),
                    "spreadPosColor": _spread_fill_hex(_contrast_color("ACCENT_GREEN")),
                    "spreadNegColor": _spread_fill_hex(_contrast_color("ACCENT_RED")),
                    "outputChg7Text": _pct(prod_chg_7),
                    "inputChg7Text": _pct(cost_chg_7),
                    "chainProfitSummary": profit_summary,
                    "profitSummary": profit_summary,
                    "turnoverText": _isk_compact(daily_turn) if daily_turn else "",
                    "valueText": str(raw.get("value_text") or _pct(spread_7d)),
                    "selected": False,
                    "raw": raw,
                }
            )
        self._dynamic_chains = cards
        if self._selected_chain_key not in {c["key"] for c in cards}:
            self._selected_chain_key = cards[0]["key"] if cards else ""
        for c in self._dynamic_chains:
            c["selected"] = c["key"] == self._selected_chain_key
        self._sync_selected_chain()
        self.searchChainCatalog("", "product")

    def _sync_selected_chain(self) -> None:
        card = next((c for c in self._dynamic_chains if c["key"] == self._selected_chain_key), None)
        if not card:
            self._chain_chart_series = []
            self._chain_x_labels = []
            self._chain_volume_bars = []
            self._chain_daily_bars = []
            self._chain_components = []
            self._chain_top_movers = []
            return
        raw = card.get("raw") or {}
        days = self._range_days
        raw_series = list(raw.get("series") or [])
        if not raw_series:
            raw_dates = list(raw.get("dates") or [])
            prod_seq = list(raw.get("product_series") or [])
            cost_seq = list(raw.get("cost_series") or [])
            if raw_dates and prod_seq:
                prod_pts = [
                    {"date": d, "y": float(v)} for d, v in zip(raw_dates, prod_seq, strict=False) if v is not None
                ]
                raw_series.append({"label": "成品指数", "color": "ACCENT_CYAN", "points": prod_pts})
            if raw_dates and cost_seq:
                cost_pts = [
                    {"date": d, "y": float(v)} for d, v in zip(raw_dates, cost_seq, strict=False) if v is not None
                ]
                raw_series.append({"label": "原料成本", "color": "ACCENT_ORANGE", "points": cost_pts})
        series_out: list[dict] = []
        x_labels: list[str] = []
        longest = 0
        for s_idx, s in enumerate(raw_series):
            pts = list(s.get("points") or [])
            if days and len(pts) > days:
                pts = pts[-days:]
            norm_pts = [
                {"x": i, "y": float(_as_float(p.get("y") if "y" in p else p.get("value")) or 0.0)}
                for i, p in enumerate(pts)
            ]
            tok = str(s.get("color") or s.get("token") or _SERIES_TOKENS[s_idx % len(_SERIES_TOKENS)])
            series_out.append(
                {
                    "label": str(s.get("label") or f"序列 {s_idx + 1}"),
                    "color": _contrast_color(tok),
                    "points": norm_pts,
                    "note": str(s.get("note") or ""),
                }
            )
            if len(pts) > longest:
                longest = len(pts)
                x_labels = [_short_date(str(p.get("date") or p.get("label") or "")) for p in pts]
        vol_bars = list(raw.get("volume_bars") or raw.get("volumeBars") or raw.get("turnover_series") or [])
        if days and len(vol_bars) > days:
            vol_bars = vol_bars[-days:]
        daily_raw = list(raw.get("daily_bars") or raw.get("dailyBars") or raw.get("daily_chg_series") or [])
        if daily_raw:
            if days and len(daily_raw) > days:
                daily_raw = daily_raw[-days:]
            daily_bars = [float(_as_float(v) or 0.0) for v in daily_raw]
        elif series_out and series_out[0]["points"]:
            pts0 = series_out[0]["points"]
            daily_bars = [0.0]
            for i in range(1, len(pts0)):
                prev = float(pts0[i - 1]["y"])
                curr = float(pts0[i]["y"])
                daily_bars.append(((curr / prev - 1.0) * 100.0) if prev else 0.0)
        else:
            daily_bars = []
        self._chain_chart_series = series_out
        self._chain_x_labels = x_labels
        self._chain_volume_bars = [float(_as_float(v) or 0.0) for v in vol_bars]
        self._chain_daily_bars = daily_bars
        comps_raw = list(raw.get("components") or raw.get("members") or raw.get("top_movers") or [])
        self._chain_components = [_format_catalog_row(c) for c in comps_raw[:30]]
        movers_raw = list(raw.get("top_movers") or raw.get("topMovers") or [])
        self._chain_top_movers = [
            {
                "typeId": int(_as_float(m.get("typeId") or m.get("type_id")) or 0),
                "name": str(m.get("name") or ""),
                "role": str(m.get("role") or "product"),
                "roleLabel": "原料" if str(m.get("role") or "") == "material" else "成品",
                "roleToken": "ACCENT_YELLOW" if str(m.get("role") or "") == "material" else "ACCENT_CYAN",
                "chgText": _pct(
                    m.get("chg_7d") if "chg_7d" in m else (m.get("chg") if "chg" in m else m.get("chg_pct"))
                ),
                "chgToken": _chg_token(
                    m.get("chg_7d") if "chg_7d" in m else (m.get("chg") if "chg" in m else m.get("chg_pct"))
                ),
                "contribText": _pp_text(_as_float(m.get("contribution") if "contribution" in m else m.get("contrib"))),
                "contribToken": _chg_token(m.get("contribution") if "contribution" in m else m.get("contrib")),
            }
            for m in movers_raw[:5]
        ]

    def _apply_barometer(self, raw: dict[str, Any], *, update_cache: bool = True) -> None:
        if update_cache and isinstance(raw, dict) and raw.get("_raw_series"):
            self._raw_barometer_cache = dict(raw)
            # 若后台按 365 天加载，按当前选定天数/画像立刻内存裁剪
            try:
                recompute_fn = getattr(_chain_service(), "recompute_economic_barometer_in_memory", None)
                if callable(recompute_fn):
                    sliced = recompute_fn(
                        self._raw_barometer_cache,
                        days=self._barometer_days,
                        remap_mode=self._sp_remap_mode,
                        implant_bonus=self._sp_implant_bonus,
                        biology_level=self._sp_biology_level,
                        sp_tier=self._sp_tier,
                        sales_tax_pct=_calc_sales_tax_pct(self._tax_accounting),
                        monthly_plex=self._sp_monthly_plex,
                    )
                    if isinstance(sliced, dict) and sliced:
                        raw = sliced
            except Exception:
                log.debug("按窗口切片经济晴雨表失败，退回原数据", exc_info=True)
        if not raw:
            self._barometer = dict(_EMPTY_BAROMETER)
            return
        spread_series: list[dict] = []
        raw_series = list(raw.get("series") or [])
        if raw_series:
            for idx, s in enumerate(raw_series):
                pts = [
                    {"x": i, "y": float(_as_float(p.get("y") if "y" in p else p.get("value")) or 0.0)}
                    for i, p in enumerate(s.get("points") or [])
                ]
                tok = str(s.get("color") or s.get("token") or _SERIES_TOKENS[idx % len(_SERIES_TOKENS)])
                spread_series.append(
                    {
                        "label": str(s.get("label") or f"指标 {idx + 1}"),
                        "color": _contrast_color(tok),
                        "points": pts,
                        "note": str(s.get("note") or ""),
                    }
                )
        else:
            plex_seq = list(raw.get("plex_series") or [])
            if plex_seq:
                spread_series.append(
                    {
                        "label": "PLEX 均价",
                        "color": _contrast_color("PRIMARY"),
                        "points": [{"x": i, "y": float(v)} for i, v in enumerate(plex_seq) if v is not None],
                        "note": "",
                    }
                )
        plex_p = _as_float(raw.get("plex_price") if "plex_price" in raw else raw.get("plexPrice"))
        ext_p = _as_float(raw.get("extractor_price") if "extractor_price" in raw else raw.get("extractorPrice"))
        inj_p = _as_float(raw.get("injector_price") if "injector_price" in raw else raw.get("injectorPrice"))
        plex_chg1 = raw.get("plex_chg1") if "plex_chg1" in raw else raw.get("plexChg1")
        plex_chg7 = (
            raw.get("plex_chg_7d")
            if "plex_chg_7d" in raw
            else (raw.get("plex_chg7") if "plex_chg7" in raw else raw.get("plexChg7"))
        )
        inj_chg7 = (
            raw.get("injector_chg_7d")
            if "injector_chg_7d" in raw
            else (raw.get("injector_chg7") if "injector_chg7" in raw else raw.get("injectorChg7"))
        )
        ext_chg7 = (
            raw.get("extractor_chg_7d")
            if "extractor_chg_7d" in raw
            else (raw.get("extractor_chg7") if "extractor_chg7" in raw else raw.get("extractorChg7"))
        )
        net_yield = _as_float(
            raw.get("brain_net_profit")
            if "brain_net_profit" in raw
            else (raw.get("net_yield") if "net_yield" in raw else raw.get("netYield"))
        )

        # 500 PLEX 月卡成本（兼容 Track A `omega_monthly_isk` 与旧 `omega_monthly_cost`）
        omega_val = _as_float(
            raw.get("omega_monthly_isk")
            if "omega_monthly_isk" in raw
            else (raw.get("omega_monthly_cost") if "omega_monthly_cost" in raw else raw.get("omegaMonthlyCost"))
        )
        if omega_val is None and plex_p is not None and plex_p > 0:
            omega_val = plex_p * float(self._sp_monthly_plex or 500.0)
        omega_text = str(raw.get("omegaMonthlyText") or "").strip()
        if not omega_text:
            omega_text = f"{_isk_compact(omega_val)} ISK" if omega_val is not None else _DASH

        # 技能农场月净盈亏（兼容 Track A `skill_farm_monthly_net` 与旧 `skill_farm_net`）
        farm_val = _as_float(
            raw.get("skill_farm_monthly_net")
            if "skill_farm_monthly_net" in raw
            else (raw.get("skill_farm_net") if "skill_farm_net" in raw else raw.get("skillFarmNet"))
        )
        if farm_val is None and net_yield is not None and omega_val is not None:
            farm_val = net_yield * 3.89 - omega_val
        farm_text = str(raw.get("skillFarmNetText") or "").strip()
        if not farm_text:
            if farm_val is not None:
                sign = "+" if farm_val > 0 else ""
                farm_text = f"{sign}{_isk_compact(farm_val)} ISK"
            else:
                farm_text = _DASH
        farm_token = str(raw.get("skillFarmNetToken") or "").strip() or _chg_token(farm_val)

        # SP 训练画像
        raw_profile = raw.get("training_profile") or raw.get("trainingProfile") or {}
        if isinstance(raw_profile, dict) and raw_profile:
            imp_raw = _as_float(
                raw_profile.get("implant_bonus") if "implant_bonus" in raw_profile else raw_profile.get("implantBonus")
            )
            bio_raw = _as_float(
                raw_profile.get("biology_level") if "biology_level" in raw_profile else raw_profile.get("biologyLevel")
            )
            default_prof = _calc_training_profile_defaults(
                remap_mode=str(raw_profile.get("remap_mode") or raw_profile.get("remapMode") or self._sp_remap_mode),
                implant_bonus=int(imp_raw) if imp_raw is not None else self._sp_implant_bonus,
                biology_level=int(bio_raw) if bio_raw is not None else self._sp_biology_level,
                sp_tier=str(raw_profile.get("sp_tier") or raw_profile.get("spTier") or self._sp_tier),
                monthly_plex=self._sp_monthly_plex,
            )
            sp_h = _as_float(raw_profile.get("sp_per_hour") or raw_profile.get("spPerHour"))
            m_sp = _as_float(raw_profile.get("monthly_sp") or raw_profile.get("monthlySp"))
            m_ext = _as_float(raw_profile.get("monthly_extractions") or raw_profile.get("monthlyExtractions"))
            m_plex = _as_float(
                raw_profile.get("monthly_plex") if "monthly_plex" in raw_profile else raw_profile.get("monthlyPlex")
            )
            training_profile = {
                "remapMode": default_prof["remapMode"],
                "implantBonus": default_prof["implantBonus"],
                "biologyLevel": default_prof["biologyLevel"],
                "spTier": default_prof["spTier"],
                "monthlyPlex": float(m_plex) if m_plex is not None and m_plex > 0 else float(self._sp_monthly_plex),
                "spPerHourText": str(
                    raw_profile.get("spPerHourText")
                    or (f"{sp_h:,.0f} SP/h" if sp_h is not None else default_prof["spPerHourText"])
                ),
                "monthlySpText": str(
                    raw_profile.get("monthlySpText")
                    or (f"{m_sp:,.0f} SP" if m_sp is not None else default_prof["monthlySpText"])
                ),
                "monthlyExtractionsText": str(
                    raw_profile.get("monthlyExtractionsText")
                    or (f"{m_ext:.2f} 管/月" if m_ext is not None else default_prof["monthlyExtractionsText"])
                ),
            }
        else:
            training_profile = _calc_training_profile_defaults(
                remap_mode=self._sp_remap_mode,
                implant_bonus=self._sp_implant_bonus,
                biology_level=self._sp_biology_level,
                sp_tier=self._sp_tier,
                monthly_plex=self._sp_monthly_plex,
            )

        # SP 获取成本与加速器对照表（统一归一化成 camelCase）
        raw_sp_table = list(raw.get("sp_cost_table") or raw.get("spCostTable") or [])
        sp_table = [_format_sp_cost_row(r) for r in raw_sp_table if isinstance(r, dict)]
        if not sp_table:
            if omega_val is not None and omega_val > 0:
                sp_table.append(
                    _format_sp_cost_row(
                        {
                            "method": "Omega 月卡挂机（基础速率）",
                            "spText": "1,944,000",
                            "priceText": f"{_isk_compact(omega_val)} ISK",
                            "costPer100kText": _isk_compact(omega_val / 19.44),
                            "note": "500 PLEX / 30 天（2,700 SP/h 基准）",
                        }
                    )
                )
            if inj_p is not None and inj_p > 0:
                sp_table.append(
                    _format_sp_cost_row(
                        {
                            "method": "大型技能注入器（50M–80M）",
                            "spText": "300,000",
                            "priceText": f"{_isk_compact(inj_p)} ISK",
                            "costPer100kText": _isk_compact(inj_p / 3.0),
                            "note": "高技能角色递减档位参考",
                            "isUserTier": self._sp_tier == "50m_80m",
                        }
                    )
                )
                sp_table.append(
                    _format_sp_cost_row(
                        {
                            "method": "大型技能注入器（<5M 新号）",
                            "spText": "500,000",
                            "priceText": f"{_isk_compact(inj_p)} ISK",
                            "costPer100kText": _isk_compact(inj_p / 5.0),
                            "note": "满额 50 万 SP",
                            "isUserTier": self._sp_tier == "lt_5m",
                        }
                    )
                )

        brain_bars = [
            float(_as_float(v) or 0.0) for v in (raw.get("brain_profit_bars") or raw.get("brainProfitBars") or [])
        ]
        mg_raw = [float(_as_float(v) or 0.0) for v in (raw.get("brain_monthly_gross_series") or [])]
        mn_raw = [float(_as_float(v) or 0.0) for v in (raw.get("brain_monthly_net_series") or [])]
        self._brain_chart_series_raw = {
            "tube": brain_bars,
            "monthly_gross": mg_raw,
            "monthly_net": mn_raw,
        }
        mult = max(1, int(self._sp_char_count))
        if self._brain_chart_mode == "monthly_net" and mn_raw:
            vals = [round((float(_as_float(v) or 0.0) * mult) / 1e6, 2) for v in mn_raw]
            lbl = f"{mult}号月净利 (扣月卡, M ISK)" if mult > 1 else "单号月净利 (扣月卡, M ISK)"
            tok = "ACCENT_CYAN"
        elif self._brain_chart_mode == "monthly_gross" and mg_raw:
            vals = [round((float(_as_float(v) or 0.0) * mult) / 1e6, 2) for v in mg_raw]
            lbl = f"{mult}号月拔脑毛利 (M ISK)" if mult > 1 else "单号月拔脑毛利 (M ISK)"
            tok = "ACCENT_YELLOW"
        else:
            vals = [round(v / 1e6, 2) for v in brain_bars]
            lbl = "单管扣税净利 (M ISK)"
            tok = "ACCENT_GREEN"
        brain_profit_series = (
            [
                {
                    "label": lbl,
                    "color": _contrast_color(tok),
                    "points": [{"x": i, "y": y} for i, y in enumerate(vals)],
                }
            ]
            if vals
            else []
        )

        single_slot_gross = _as_float(
            raw.get("single_slot_monthly_gross")
            if "single_slot_monthly_gross" in raw
            else raw.get("singleSlotMonthlyGross")
        )
        breakeven_plex = _as_float(
            raw.get("breakeven_plex_isk") if "breakeven_plex_isk" in raw else raw.get("breakevenPlexIsk")
        )
        price_basis_text = str(raw.get("price_basis_text") or raw.get("priceBasisText") or "").strip()
        if not price_basis_text:
            price_basis_text = "Jita 成交均价 / 500 PLEX 月卡" if plex_p is not None else _DASH

        x_labels_raw = raw.get("x_labels") or raw.get("xLabels") or raw.get("dates") or []
        self._barometer = {
            "plexPriceText": _num(plex_p),
            "plexChg1Text": _pct(plex_chg1),
            "plexChg1Token": _chg_token(plex_chg1),
            "plexChg7Text": _pct(plex_chg7),
            "plexChg7Token": _chg_token(plex_chg7),
            "omegaMonthlyText": omega_text,
            "injectorPriceText": _num(inj_p),
            "injectorChg7Text": _pct(inj_chg7),
            "injectorChg7Token": _chg_token(inj_chg7),
            "extractorPriceText": _num(ext_p),
            "extractorChg7Text": _pct(ext_chg7),
            "extractorChg7Token": _chg_token(ext_chg7),
            "netYieldText": _isk_compact(net_yield) if net_yield is not None else _DASH,
            "netYieldToken": _chg_token(net_yield),
            "skillFarmNetText": farm_text,
            "skillFarmNetToken": farm_token,
            "singleSlotMonthlyGrossText": (
                f"{_isk_compact(single_slot_gross)} ISK" if single_slot_gross is not None else _DASH
            ),
            "breakevenPlexText": f"{_num(breakeven_plex)} ISK" if breakeven_plex is not None else _DASH,
            "priceBasisText": price_basis_text,
            "spCostTable": sp_table,
            "plexPct90dText": (f"{float(raw['plex_pct_90d']):.0f}%" if raw.get("plex_pct_90d") is not None else _DASH),
            "plexPct365dText": (
                f"{float(raw['plex_pct_365d']):.0f}%" if raw.get("plex_pct_365d") is not None else _DASH
            ),
            "plexRange365dText": (
                f"{_isk_compact(raw.get('plex_low_365d'))} ~ {_isk_compact(raw.get('plex_high_365d'))}"
                if (raw.get("plex_low_365d") and raw.get("plex_high_365d"))
                else _DASH
            ),
            "trainingProfile": training_profile,
            "spreadSeries": spread_series,
            "brainProfitBars": brain_bars,
            "brainProfitSeries": brain_profit_series,
            "plexCandles": list(raw.get("plex_candles") or raw.get("plexCandles") or []),
            "xLabels": [_short_date(str(d)) for d in x_labels_raw],
            "days": int(_as_float(raw.get("days")) or self._barometer_days),
            "note": str(raw.get("note") or f"PLEX / 脑浆提取与月卡成本 · 近 {self._barometer_days} 天"),
        }

    def _format_lp_row(self, r: dict[str, Any], *, price_mode: str, tax_rate: float) -> dict[str, Any] | None:
        faction_name = str(r.get("faction") or r.get("faction_name") or r.get("factionName") or "")
        corp_id = int(_as_float(r.get("corp_id") or r.get("corpId")) or 0)
        corp_name = str(r.get("corp_name") or r.get("corpName") or "")
        item_name = str(r.get("name") or r.get("item_name") or r.get("itemName") or "")
        sell_val = _as_float(r.get("sell_price") if "sell_price" in r else r.get("sellPrice"))
        buy_val = _as_float(r.get("buy_price") if "buy_price" in r else r.get("buyPrice"))
        price_val = (
            buy_val
            if (price_mode == "buy" and buy_val is not None and buy_val > 0)
            else (
                sell_val
                if (sell_val is not None and sell_val > 0)
                else _as_float(r.get("price") if "price" in r else r.get("unit_price"))
            )
        )
        req_val = _as_float(
            r.get("req_items_cost")
            if "req_items_cost" in r
            else (r.get("req_cost") if "req_cost" in r else (r.get("reqCost") or r.get("required_items_cost")))
        )
        daily_isk_val = _as_float(
            r.get("daily_isk_30d")
            if "daily_isk_30d" in r
            else (r.get("daily_isk") if "daily_isk" in r else r.get("dailyIsk"))
        )
        vol_val = _as_float(
            r.get("daily_vol_30d")
            if "daily_vol_30d" in r
            else (r.get("daily_volume") if "daily_volume" in r else r.get("volume"))
        )
        build_cost_val = _as_float(r.get("build_cost") if "build_cost" in r else r.get("buildCost"))
        lp_cost_val = _as_float(r.get("lp_cost") if "lp_cost" in r else r.get("lpCost")) or 0.0
        isk_cost_val = _as_float(r.get("isk_cost") if "isk_cost" in r else r.get("iskCost")) or 0.0
        qty_val = _as_float(r.get("quantity")) or 1.0

        raw_offer_type = str(r.get("offer_type") or r.get("offerType") or "").strip().lower()
        is_bpc = raw_offer_type == "bpc" or bool(r.get("is_bpc"))
        offer_type = "bpc" if is_bpc else "item"
        offer_type_label = "蓝图造船" if is_bpc else "直接兑换"
        product_name = str(r.get("product_name") or r.get("productName") or item_name)
        product_qty_val = _as_float(r.get("product_qty") if "product_qty" in r else r.get("productQty")) or 1.0
        rev_mult = (product_qty_val * qty_val) if is_bpc else qty_val

        def _calc_isk_per_lp(unit_price: float | None, fee_rate: float | None = None) -> float | None:
            if unit_price is None or unit_price <= 0 or lp_cost_val <= 0:
                return None
            rate = tax_rate if fee_rate is None else fee_rate
            gross_rev = unit_price * rev_mult
            net_rev = gross_rev * (1.0 - rate)
            net_profit = net_rev - isk_cost_val - (req_val or 0.0) - (build_cost_val or 0.0)
            return round(net_profit / lp_cost_val, 2)

        broker_lvl = max(0, min(5, int(getattr(self, "_tax_broker", 5))))
        broker_rate = 0.0
        try:
            from core.eve_formulas import calc_broker_rate
            from core.skill_keys import BROKER_RELATIONS

            broker_rate = max(0.0, float(calc_broker_rate({BROKER_RELATIONS: broker_lvl}, market_data={}))) / 100.0
        except Exception:
            broker_rate = max(0.0, 0.03 - 0.003 * broker_lvl)

        # 按当前 price_mode 与税率动态重算净 ISK/LP（支持纯内存切买/卖价和税率）
        sell_isk_per_lp_val = _calc_isk_per_lp(sell_val)
        buy_isk_per_lp_val = _calc_isk_per_lp(buy_val)
        instant_isk_per_lp_val = _as_float(
            r.get("instant_isk_per_lp") if "instant_isk_per_lp" in r else r.get("instantIskPerLp")
        )
        if instant_isk_per_lp_val is None:
            instant_isk_per_lp_val = _calc_isk_per_lp(buy_val, fee_rate=tax_rate)
        order_isk_per_lp_val = _as_float(
            r.get("order_isk_per_lp") if "order_isk_per_lp" in r else r.get("orderIskPerLp")
        )
        if order_isk_per_lp_val is None:
            order_isk_per_lp_val = _calc_isk_per_lp(sell_val, fee_rate=tax_rate + broker_rate)
        isk_per_lp_val = _as_float(r.get("isk_per_lp") if "isk_per_lp" in r else r.get("iskPerLp"))
        if "sell_price" in r and price_val is not None and price_val > 0 and lp_cost_val > 0:
            recomputed = (
                buy_isk_per_lp_val
                if (price_mode == "buy" and buy_isk_per_lp_val is not None)
                else _calc_isk_per_lp(price_val)
            )
            if recomputed is not None:
                isk_per_lp_val = recomputed

        liquidity_score_val = _as_float(r.get("liquidity_score") if "liquidity_score" in r else r.get("liquidityScore"))
        if liquidity_score_val is None:
            base_rate = max(
                0.0, float(order_isk_per_lp_val if order_isk_per_lp_val is not None else (isk_per_lp_val or 0.0))
            )
            liquidity_score_val = base_rate * math.log10(max(1.0, float(daily_isk_val or 0.0)))

        isk_per_lp_text = _num(isk_per_lp_val)
        sell_isk_per_lp_text = _num(sell_isk_per_lp_val if sell_isk_per_lp_val is not None else isk_per_lp_val)
        buy_isk_per_lp_text = _num(buy_isk_per_lp_val if buy_isk_per_lp_val is not None else isk_per_lp_val)
        instant_isk_per_lp_text = _num(instant_isk_per_lp_val)
        order_isk_per_lp_text = _num(order_isk_per_lp_val)
        liquidity_score_text = _num(liquidity_score_val)
        req_text = _isk_compact(req_val) if req_val is not None else _DASH
        price_text = _isk_compact(price_val) if price_val is not None else _DASH
        return {
            "faction": faction_name,
            "factionName": faction_name,
            "corpId": corp_id,
            "corpName": corp_name,
            "isFavoriteCorp": corp_name in getattr(self, "_favorite_lp_corps", ()),
            "name": item_name,
            "itemName": item_name,
            "productName": product_name,
            "productQty": product_qty_val,
            "offerType": offer_type,
            "offerTypeLabel": offer_type_label,
            "buildCost": build_cost_val if build_cost_val is not None else 0.0,
            "buildCostText": _isk_compact(build_cost_val) if build_cost_val is not None else _DASH,
            "typeId": int(_as_float(r.get("type_id") or r.get("typeId")) or 0),
            "iskPerLp": isk_per_lp_val if isk_per_lp_val is not None else -999999999.0,
            "iskPerLpText": isk_per_lp_text,
            "sellIskPerLpText": sell_isk_per_lp_text,
            "buyIskPerLpText": buy_isk_per_lp_text,
            "instantIskPerLpText": instant_isk_per_lp_text,
            "orderIskPerLpText": order_isk_per_lp_text,
            "liquidityScore": float(liquidity_score_val or 0.0),
            "liquidityScoreText": liquidity_score_text,
            "lpCost": lp_cost_val,
            "lpCostText": _int_text(lp_cost_val),
            "iskCost": isk_cost_val,
            "iskCostText": _isk_compact(isk_cost_val),
            "reqCost": req_val if req_val is not None else 0.0,
            "reqCostText": req_text,
            "materialCostText": req_text,
            "price": price_val if price_val is not None else 0.0,
            "priceText": price_text,
            "marketPriceText": price_text,
            "sellPriceText": _isk_compact(sell_val) if sell_val is not None else price_text,
            "buyPriceText": _isk_compact(buy_val) if buy_val is not None else price_text,
            "dailyIsk": daily_isk_val if daily_isk_val is not None else 0.0,
            "dailyIskText": _isk_compact(daily_isk_val) if daily_isk_val is not None else _DASH,
            "volume": vol_val if vol_val is not None else 0.0,
            "volumeText": _int_text(vol_val),
        }

    def _apply_lp_memory_filter(self, *, sales_tax_pct: float | None = None) -> None:
        tax_pct = _calc_sales_tax_pct(self._tax_accounting) if sales_tax_pct is None else float(sales_tax_pct)
        tax_rate = max(0.0, tax_pct) / 100.0
        fac_filter = self._lp_selected_faction
        corp_filter = self._lp_selected_corp_id
        min_daily = self._lp_min_daily_isk
        offer_filter = self._lp_offer_type
        q_low = self._lp_search_query.lower()
        fav_set = set(self._favorite_lp_corps) if self._lp_fav_only else set()

        matched: list[dict[str, Any]] = []
        for r in self._lp_full_rows:
            if not isinstance(r, dict):
                continue
            cid = int(_as_float(r.get("corp_id") or r.get("corpId")) or 0)
            if corp_filter > 0 and cid != corp_filter:
                continue
            cname = str(r.get("corp_name") or r.get("corpName") or "")
            if self._lp_fav_only and cname not in fav_set:
                continue
            fname = str(r.get("faction") or r.get("faction_name") or r.get("factionName") or "")
            if fac_filter and fname != fac_filter:
                continue
            raw_ot = str(r.get("offer_type") or r.get("offerType") or "item").strip().lower()
            ot = "bpc" if (raw_ot == "bpc" or bool(r.get("is_bpc"))) else "item"
            if offer_filter in ("item", "bpc") and ot != offer_filter:
                continue
            d_isk = _as_float(r.get("daily_isk_30d") if "daily_isk_30d" in r else r.get("daily_isk")) or 0.0
            if min_daily > 0 and d_isk < min_daily:
                continue
            if q_low:
                hay = (
                    str(r.get("name") or r.get("item_name") or "").lower()
                    + " "
                    + str(r.get("en_name") or "").lower()
                    + " "
                    + cname.lower()
                    + " "
                    + fname.lower()
                    + " "
                    + str(r.get("product_name") or r.get("productName") or "").lower()
                )
                if q_low not in hay:
                    continue
            row_fmt = self._format_lp_row(r, price_mode=self._lp_price_mode, tax_rate=tax_rate)
            if row_fmt is not None:
                matched.append(row_fmt)

        if self._lp_sort_by == "liquidity":
            matched.sort(key=lambda x: (-float(x["liquidityScore"]), -float(x["iskPerLp"]), int(x["typeId"])))
        else:
            matched.sort(key=lambda x: (-float(x["iskPerLp"]), -float(x["dailyIsk"]), int(x["typeId"])))
        self._lp_rates = {
            "synced": self._lp_synced,
            "updated_at": self._lp_updated_at,
            "rows": matched[:200],
            "total_matched": len(matched),
        }

    def _apply_lp_rates(self, raw: dict[str, Any], *, is_full_load: bool = True) -> None:
        if not isinstance(raw, dict):
            raw = {}
        rows = [r for r in list(raw.get("rows") or []) if isinstance(r, dict)]
        if is_full_load:
            self._lp_full_rows = rows
            self._lp_updated_at = str(raw.get("updated_at") or raw.get("updatedAt") or "")
            self._lp_synced = bool(raw.get("synced", bool(rows)))

        # 始终优先使用全量 factions / corps 元数据，绝不因当前筛选结果为空或窄化而丢失其他军团
        raw_factions = raw.get("factions")
        if isinstance(raw_factions, list) and raw_factions:
            parsed_f = [
                str(f.get("faction") if isinstance(f, dict) else f)
                for f in raw_factions
                if (f.get("faction") if isinstance(f, dict) else f)
            ]
            if parsed_f:
                self._lp_full_factions = parsed_f
                self._lp_factions = list(parsed_f)
        elif is_full_load and rows:
            f_seen: list[str] = []
            for r in rows:
                fn = str(r.get("faction") or r.get("faction_name") or r.get("factionName") or "")
                if fn and fn not in f_seen:
                    f_seen.append(fn)
            if f_seen:
                self._lp_full_factions = f_seen
                self._lp_factions = list(f_seen)

        raw_corps = raw.get("corps")
        if isinstance(raw_corps, list) and raw_corps:
            parsed_corps: list[dict[str, Any]] = []
            for c in raw_corps:
                if not isinstance(c, dict):
                    continue
                cid = int(_as_float(c.get("corp_id") or c.get("corpId")) or 0)
                if cid <= 0:
                    continue
                parsed_corps.append(
                    {
                        "corpId": cid,
                        "corpName": str(c.get("corp_name") or c.get("corpName") or cid),
                        "faction": str(c.get("faction") or c.get("faction_name") or c.get("factionName") or ""),
                    }
                )
            if parsed_corps:
                sorted_corps = sorted(parsed_corps, key=lambda c: (c["faction"], c["corpName"], c["corpId"]))
                self._lp_full_corps = sorted_corps
                self._lp_corps = list(sorted_corps)
        elif is_full_load and rows and not self._lp_full_corps:
            corps_map: dict[int, dict[str, Any]] = {}
            for r in rows:
                cid = int(_as_float(r.get("corp_id") or r.get("corpId")) or 0)
                cname = str(r.get("corp_name") or r.get("corpName") or "")
                fname = str(r.get("faction") or r.get("faction_name") or r.get("factionName") or "")
                if cid > 0 and cid not in corps_map:
                    corps_map[cid] = {"corpId": cid, "corpName": cname or str(cid), "faction": fname}
            if corps_map:
                sorted_corps = sorted(corps_map.values(), key=lambda c: (c["faction"], c["corpName"], c["corpId"]))
                self._lp_full_corps = sorted_corps
                self._lp_corps = list(sorted_corps)

        self._apply_lp_memory_filter()

    def _apply_filtered_movers(self, raw: dict[str, Any]) -> None:
        def _fmt_list(items: list[dict]) -> list[dict]:
            out: list[dict] = []
            for m in (items or [])[:_MOVER_DISPLAY_CAP]:
                if not isinstance(m, dict):
                    continue
                chg_v = m.get("chg") if "chg" in m else m.get("chg_pct")
                daily_isk = (
                    m.get("daily_isk")
                    if "daily_isk" in m
                    else (m.get("dailyIsk") if "dailyIsk" in m else m.get("turnover"))
                )
                spread_v = (
                    m.get("net_spread_pct")
                    if "net_spread_pct" in m
                    else (m.get("spread_pct") if "spread_pct" in m else m.get("spreadPct"))
                )
                vol_ratio_v = m.get("volume_ratio") if "volume_ratio" in m else m.get("ratio")
                price_v = m.get("price")
                out.append(
                    {
                        "typeId": int(_as_float(m.get("typeId") or m.get("type_id")) or 0),
                        "name": str(m.get("name") or ""),
                        "priceText": _num(price_v),
                        "priceVal": float(_as_float(price_v) or 0.0),
                        "chgText": _chg_display_text(chg_v),
                        "chgVal": float(_as_float(chg_v) or 0.0),
                        "chgToken": _chg_token(chg_v),
                        "dailyIskText": str(m.get("dailyIskText") or _isk_compact(daily_isk)),
                        "dailyIskVal": float(_as_float(daily_isk) or 0.0),
                        "volumeText": _int_text(m.get("volume")),
                        "ratioText": _ratio(vol_ratio_v),
                        "volRatio": float(_as_float(vol_ratio_v) or 0.0),
                        "spreadText": _pct(spread_v),
                        "spreadVal": float(_as_float(spread_v) or 0.0),
                        "signalNote": str(m.get("signalNote") or m.get("signal_note") or m.get("note") or ""),
                    }
                )
            return out

        self._filtered_movers = {
            "gainers": _fmt_list(list(raw.get("gainers") or [])),
            "losers": _fmt_list(list(raw.get("losers") or [])),
            "spread_expanders": _fmt_list(list(raw.get("spread_expanders") or raw.get("spreadExpanders") or [])),
            "pullback_materials": _fmt_list(list(raw.get("pullback_materials") or raw.get("pullbackMaterials") or [])),
            "volume_spikes": _fmt_list(list(raw.get("volume_spikes") or raw.get("volumeSpikes") or [])),
            "net_spread_ops": _fmt_list(list(raw.get("net_spread_ops") or raw.get("netSpreadOps") or [])),
        }

    def _apply_affected_alerts(self, raw: list[dict]) -> None:
        out: list[dict] = []
        for a in (raw or [])[:_MOVER_DISPLAY_CAP]:
            raw_source = str(a.get("source") or "")
            source_label = _ALERT_SOURCE_LABELS.get(raw_source, "") or str(
                a.get("plan_name") or raw_source or "产线/机库"
            )
            chg_v = a.get("chg_pct") if "chg_pct" in a else (a.get("chg") if "chg" in a else a.get("chg_7d"))
            chg_num = _as_float(chg_v)
            chg_text = _DASH if chg_num is None else f"{chg_num:+.1f}%"
            impact_val = _as_float(a.get("impact_isk") if "impact_isk" in a else a.get("impact"))
            if impact_val is not None:
                sign = "+" if impact_val > 0 else ""
                impact_text = f"{sign}{_isk_compact(impact_val)} ISK"
            else:
                impact_text = str(a.get("impact") or a.get("note") or _DASH)
            out.append(
                {
                    "typeId": int(_as_float(a.get("typeId") or a.get("type_id")) or 0),
                    "name": str(a.get("name") or ""),
                    "source": raw_source,
                    "sourceLabel": source_label,
                    "sourceText": source_label,
                    "chgText": chg_text,
                    "chgToken": _chg_token(chg_v),
                    "impactText": impact_text,
                    "impactToken": _chg_token(impact_val if impact_val is not None else chg_v),
                }
            )
        self._affected_alerts = out

    def _apply_plan_cost_impacts(self, raw: list[dict]) -> None:
        def _signed_isk(val: float | None) -> str:
            if val is None:
                return _DASH
            sign = "+" if val > 0 else ""
            return f"{sign}{_isk_compact(val)} ISK"

        out: list[dict[str, Any]] = []
        for p in (raw or [])[:_MOVER_DISPLAY_CAP]:
            if not isinstance(p, dict):
                continue
            runs_val = _as_float(p.get("runs"))
            bom_delta = _as_float(p.get("bom_delta_isk") if "bom_delta_isk" in p else p.get("bomDeltaIsk"))
            bom_delta_pct = _as_float(p.get("bom_delta_pct") if "bom_delta_pct" in p else p.get("bomDeltaPct"))
            prod_delta = _as_float(p.get("product_delta_isk") if "product_delta_isk" in p else p.get("productDeltaIsk"))
            net_impact = _as_float(p.get("net_impact_isk") if "net_impact_isk" in p else p.get("netImpactIsk"))
            top_chg = _as_float(
                p.get("top_driver_chg_7d")
                if "top_driver_chg_7d" in p
                else (p.get("top_driver_chg_pct") if "top_driver_chg_pct" in p else p.get("topDriverChgPct"))
            )
            top_delta = _as_float(
                p.get("top_driver_delta_isk") if "top_driver_delta_isk" in p else p.get("topDriverDeltaIsk")
            )
            # 成本上涨是利空（红），成本下降是利好（绿）
            bom_token = (
                "TEXT_SECONDARY"
                if bom_delta is None or bom_delta == 0
                else ("ACCENT_RED" if bom_delta > 0 else "ACCENT_GREEN")
            )
            out.append(
                {
                    "planName": str(
                        p.get("product_name") or p.get("plan_name") or p.get("planName") or p.get("name") or _DASH
                    ),
                    "productTypeId": int(_as_float(p.get("product_type_id") or p.get("productTypeId")) or 0),
                    "runsText": str(p.get("runsText") or (f"{int(runs_val):,} 批" if runs_val is not None else _DASH)),
                    "bomDeltaText": str(p.get("bomDeltaText") or _signed_isk(bom_delta)),
                    "bomDeltaToken": str(p.get("bomDeltaToken") or bom_token),
                    "bomDeltaPctText": str(
                        p.get("bomDeltaPctText") or (_DASH if bom_delta_pct is None else f"{bom_delta_pct:+.1f}%")
                    ),
                    "productDeltaText": str(p.get("productDeltaText") or _signed_isk(prod_delta)),
                    "productDeltaToken": str(p.get("productDeltaToken") or _chg_token(prod_delta)),
                    "netImpactText": str(p.get("netImpactText") or _signed_isk(net_impact)),
                    "netImpactToken": str(p.get("netImpactToken") or _chg_token(net_impact)),
                    "topDriverName": str(p.get("top_driver_name") or p.get("topDriverName") or _DASH),
                    "topDriverTypeId": int(_as_float(p.get("top_driver_type_id") or p.get("topDriverTypeId")) or 0),
                    "topDriverChgText": str(
                        p.get("topDriverChgText") or (_DASH if top_chg is None else f"{top_chg:+.1f}%")
                    ),
                    "topDriverChgToken": str(p.get("topDriverChgToken") or _chg_token(top_chg)),
                    "topDriverDeltaText": str(p.get("topDriverDeltaText") or _signed_isk(top_delta)),
                }
            )
        self._plan_cost_impacts = out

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
        """抽屉的唯一装配路径（成员行 / 异动行共用）。

        先把抽屉开出来并立刻 `detailChanged`（读得慢也知道点到了），再读传导链与建议。
        """
        self._detail_open = True
        self._detail_title = str(name)
        self._detail_type_id = int(type_id or 0)
        self._detail_status = "正在读本地数据…"
        self._detail_rows = []
        self._detail_ref_lines = []
        self._advice = dict(_EMPTY_ADVICE)
        self.detailRefLinesChanged.emit()
        self.detailChanged.emit()

        raw = self._safe(
            "读取 BOM 传导链",
            lambda: list(
                _chain_service().get_transmission_chain(type_id, depth=_CHAIN_DEPTH, region_id=self._region_id())
            ),
            [],
        )
        self._detail_rows = [_chain_view(row_) for row_ in raw]
        self._detail_status = _detail_note(raw)
        self._advice = self._load_advice(type_id)
        self._detail_ref_lines = self._load_industrial_anchors(type_id)
        self.detailRefLinesChanged.emit()
        # 走势图与传导链共用同一个抽屉：点开任意物品行都要能看「它自己」的价格曲线
        self._load_item_history(type_id, name)
        self.detailChanged.emit()

    # ── 行右键菜单 ──────────────────────────────────────────

    @Slot(str, int)
    def copyName(self, section: str, row: int) -> None:
        """右键「复制名称」：把这一行的物品名写进剪贴板。"""
        data = self._row_of(section, row)
        if data is None:
            return
        name = str(data.get("name") or "")
        if not name:
            # 不拿空串覆盖剪贴板（同 `manufacturable_items_bridge.copyBlueprintName` 的口径）
            self._set_action_status("这一行没有名称可复制")
            return
        QGuiApplication.clipboard().setText(name)
        self._set_action_status(f"已复制名称: {name}")

    def _insert_watchlist_item(self, type_id: int, name: str) -> None:
        tid = int(type_id or 0)
        label = str(name or tid)
        if tid <= 0:
            return
        try:
            wm = _watchlist_service()
            add_fn = getattr(wm, "add_item", None) or getattr(wm, "add_to_watchlist", None)
            if not callable(add_fn):
                raise RuntimeError("watchlist_manager 缺少添加关注接口")
            try:
                new_id = int(add_fn(tid, region_id=self._region_id()) or 0)
            except TypeError:
                new_id = int(add_fn(tid) or 0)
        except Exception as ex:
            # 吞的是 user.db 写失败（被写锁住 / 表还没建）与 market_prices 读失败：
            # 右键动作必须让用户知道成没成，不能静默失败
            log.exception("加入关注列表失败 type_id=%s", tid)
            self._set_action_status(f"加入关注列表失败：{ex}")
            return
        if new_id > 0:
            self._refresh_watched_ids(emit=False)
            if self._watched_ids is not None and tid not in self._watched_ids:
                self._watched_ids.append(tid)
            self.watchlistChanged.emit()
            self._set_action_status(f"已加入关注列表：{label}")
        else:
            self._set_action_status(f"加入关注列表失败：「{label}」没有写进关注表")

    @Slot(int, str)
    def addToWatchlistById(self, type_id: int, name: str = "") -> None:
        """按 type_id 与可选名称加入关注列表，并同步 watchedIds。"""
        self._insert_watchlist_item(int(type_id or 0), str(name or type_id or ""))

    @Slot(int)
    @Slot(str, int)
    def addToWatchlist(self, section_or_type_id: str | int, row: int | None = None) -> None:
        """加入关注列表：支持 `(typeId)` 或右键 `(section, row)` 两种调用签名。

        物品已经关注过时服务返回已存在的行 id（同样是成功），所以只有 id ≤ 0 才算失败。
        """
        if row is None:
            type_id = int(section_or_type_id or 0)
            name = str(type_id)
            if type_id <= 0:
                return
        else:
            data = self._row_of(str(section_or_type_id), int(row))
            if data is None:
                return
            type_id = int(data.get("typeId") or 0)
            name = str(data.get("name") or type_id)
        self._insert_watchlist_item(type_id, name)

    @Slot(str, int)
    def addToPlan(self, section: str, row: int) -> None:
        """右键「加入制造列表」：先确认这一行**是产物**，再落一条计划。

        成员表里的矿物（如三钛合金）不是产物 —— 服务侧没有它的制造蓝图，
        插进制造列表只会得到一条永远开不了工的计划。所以先查蓝图仓储，
        没有蓝图就把原因写进状态栏；落库失败（`insert_plan` 抛错）同样如实回报。
        """
        data = self._row_of(section, row)
        if data is None:
            return
        type_id = int(data.get("typeId") or 0)
        name = str(data.get("name") or type_id)
        try:
            blueprint = _blueprint_repo().get_blueprint_for_product(type_id)
        except Exception as ex:
            # 吞的是蓝图库读失败（blueprint.db 打不开 / 表还没建）—— 报原因，不当作成功
            log.exception("查询制造蓝图失败 type_id=%s", type_id)
            self._set_action_status(f"加入制造列表失败：{ex}")
            return
        if blueprint is None:
            self._set_action_status(f"「{name}」不是制造产物（没有制造蓝图），不能加入制造列表")
            return
        try:
            _add_to_plan(type_id, name)
        except Exception as ex:
            log.exception("加入制造列表失败 type_id=%s", type_id)
            self._set_action_status(f"加入制造列表失败：{ex}")
            return
        self._set_action_status(f"已加入制造列表：{name}（默认 1 批 × 1 并行，参数可在制造页调整）")

    @Slot(int, str, result=bool)
    def toggleWatchlistById(self, type_id: int, name: str = "") -> bool:
        """一键切换关注状态（已关注则取消关注，未关注则加入关注，同步 watchedIds）。"""
        tid = int(type_id or 0)
        label = str(name or tid)
        if tid <= 0:
            return False
        try:
            wm = _watchlist_service()
            rows = list(wm.get_watchlist() or []) if hasattr(wm, "get_watchlist") else []
            existing = [
                r
                for r in rows
                if int(r.get("type_id") or 0) == tid
                and int(r.get("region_id") or self._region_id()) == self._region_id()
            ]
            if not existing:
                existing = [r for r in rows if int(r.get("type_id") or 0) == tid]
            if existing:
                remove_fn = getattr(wm, "remove_from_watchlist", None) or getattr(wm, "remove_item", None)
                if not callable(remove_fn):
                    raise RuntimeError("watchlist_manager 缺少移除关注接口")
                for row in existing:
                    rid = int(row.get("id") or 0)
                    if rid > 0:
                        remove_fn(rid)
                self._refresh_watched_ids(emit=False)
                if self._watched_ids is not None:
                    self._watched_ids = [x for x in self._watched_ids if x != tid]
                self.watchlistChanged.emit()
                self._set_action_status(f"已取消关注：{label}")
                return True
            self._insert_watchlist_item(tid, label)
            return True
        except Exception as ex:
            log.exception("切换关注状态失败 type_id=%s", tid)
            self._set_action_status(f"切换关注状态失败：{ex}")
            return False

    @Slot(int, str, result=bool)
    def addToPlanById(self, type_id: int, name: str = "") -> bool:
        """一键将该物品加入制造计划列表（复用现有蓝图校验与 _add_to_plan 逻辑）。"""
        tid = int(type_id or 0)
        label = str(name or tid)
        if tid <= 0:
            return False
        try:
            blueprint = _blueprint_repo().get_blueprint_for_product(tid)
        except Exception as ex:
            log.exception("查询制造蓝图失败 type_id=%s", tid)
            self._set_action_status(f"加入制造列表失败：{ex}")
            return False
        if blueprint is None:
            self._set_action_status(f"「{label}」不是制造产物（没有制造蓝图），不能加入制造列表")
            return False
        try:
            _add_to_plan(tid, label)
        except Exception as ex:
            log.exception("加入制造列表失败 type_id=%s", tid)
            self._set_action_status(f"加入制造列表失败：{ex}")
            return False
        self._set_action_status(f"已加入制造列表：{label}（默认 1 批 × 1 并行，参数可在制造页调整）")
        return True

    def _set_action_status(self, text: str) -> None:
        """把行操作的结果写进页面状态栏（`statusText`）—— 成功与失败都要说清。"""
        self._status_text = str(text)
        self.refreshStateChanged.emit()

    def _load_advice(self, type_id: int) -> dict:
        """取该物品的挂单/卖单建议（带大盘方向修正）。

        `trend_30d` 用 **CPI 的近 30 天涨跌** —— 它就是「成品端在涨还是跌」，与诊断条同源；
        没有 CPI 数据就给 `None`（服务侧会跳过那句大盘话术）。
        """
        trend: float | None = None
        for card in self._cards:
            if card["key"] == "cpi":
                trend = _as_float(card.get("chg30"))
        raw = self._safe(
            "读取交易建议",
            lambda: dict(_advice_service().get_trade_advice(type_id, self._region_id(), trend_30d=trend)),
            {},
        )
        return _advice_view(raw or {})

    @Slot()
    def closeDetail(self) -> None:
        """关抽屉。"""
        if not self._detail_open:
            return
        self._detail_open = False
        self._detail_type_id = 0
        self._detail_rows = []
        self._detail_status = ""
        self._advice = dict(_EMPTY_ADVICE)
        self.detailChanged.emit()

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
        """主图上钉住第 index 天 → 明细条的数据（日期 + 各指数的点位与 1/7/30 日涨跌）。

        口径：点位是**指数自身**（基期=100）的值；涨跌按同一序列的前第 N 个点算百分比。
        开了「7 日均线」也只报原始点位 —— 均线是平滑结果，拿它当「那一天的真实值」会骗人。
        """
        idx = int(index)
        if idx < 0 or not self._series:
            return {}
        date = self._series_dates[idx] if idx < len(self._series_dates) else ""
        rows: list[dict] = []
        for line in self._series:
            points = line.get("points") or []
            if idx >= len(points):
                continue
            value = _as_float(points[idx].get("y"))
            chg1 = _change_at(points, idx, 1)
            chg7 = _change_at(points, idx, 7)
            chg30 = _change_at(points, idx, 30)
            rows.append(
                {
                    "key": str(line.get("key") or ""),
                    "label": str(line.get("label") or line.get("key") or ""),
                    "token": str(line.get("token") or ""),
                    "valueText": _num(value),
                    "chg1Text": _pct(chg1),
                    "chg1Token": _chg_token(chg1),
                    "chg7Text": _pct(chg7),
                    "chg7Token": _chg_token(chg7),
                    "chg30Text": _pct(chg30),
                    "chg30Token": _chg_token(chg30),
                }
            )
        return {"date": date, "shortDate": _short_date(date), "rows": rows}

    @Slot(int, int, result=dict)
    def rangeStats(self, fromIndex: int, toIndex: int) -> dict:
        """主图上框选一段 → 区间统计（起止日期 + 各指数的涨跌 / 最高 / 最低 / 波动幅度）。

        口径（与 `pointDetail` 同一套序列）：
          * 数据用**当前显示窗口**的 `_series`，日期取与点一一对应的 `_series_dates`；
          * 区间统计用**原始点位**，不是 7 日均线 —— 均线是平滑结果，拿它算最高/最低
            会把波动抹平（与 `pointDetail` 只报原始点位同一条理由）；
          * `days` 是区间内的**交易日个数**（`to − from + 1`），不是日历天；
          * 涨跌 = (末点 / 首点 − 1) × 100，首点为 0 或区间内不足 2 点 → `—`；
          * 波动幅度 = (最高 − 最低) / 最低，最低为 0 → `—`。

        下标先夹到 `[0, len-1]` 并保证 `from <= to`（越界/反向不报错，按最近的有效端点算）；
        完全没有序列（没加载/空态）才返回 `{"ok": False, "rows": []}`。
        """
        if not self._series or not self._series_dates:
            return {"ok": False, "rows": []}
        last = len(self._series_dates) - 1
        start = max(0, min(last, fromIndex))
        end = max(0, min(last, toIndex))
        if start > end:
            start, end = end, start
        rows: list[dict] = []
        for line in self._series:
            points = list(line.get("points") or [])[start : end + 1]
            values = [value for value in (_as_float(point.get("y")) for point in points) if value is not None]
            high = max(values) if values else None
            low = min(values) if values else None
            # 末点对首点：`back` 取整段长度；不足 2 点时 `_change_at` 自己返回 None
            chg = _change_at(points, len(points) - 1, len(points) - 1)
            # 波动幅度看最高/最低的相对差：首末涨跌为 0 的一段也可能上下大幅震荡
            spread = None if high is None or low is None or low == 0 else (high - low) / low
            rows.append(
                {
                    "key": str(line.get("key") or ""),
                    "label": str(line.get("label") or line.get("key") or ""),
                    "token": str(line.get("token") or ""),
                    "chgText": _pct(chg),
                    "chgToken": _chg_token(chg),
                    "highText": _num(high),
                    "lowText": _num(low),
                    "rangeText": _share(spread),
                }
            )
        return {
            "ok": True,
            "fromDate": str(self._series_dates[start]),
            "toDate": str(self._series_dates[end]),
            "days": end - start + 1,
            "rows": rows,
        }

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
        """切抽屉里物品走势的时间粒度（只切已读到的点，不重读库）。"""
        idx = max(0, min(len(ITEM_RANGE_DAYS) - 1, int(index)))
        if idx == self._item_range_index:
            return
        self._item_range_index = idx
        try:
            settings = _read_settings()
            settings["item_range_index"] = idx
            _write_settings(settings)
        except Exception:
            log.exception("保存物品走势粒度失败")
        self._rebuild_item_history()
        self.detailChanged.emit()

    def _load_item_history(self, type_id: int, name: str) -> None:
        """读一次该物品的 price_history（单 type ≤180 行，毫秒级，不必开线程）。"""
        self._item_name = str(name)
        self._item_raw = []
        try:
            from services.price_history import get_cached_history

            cached = get_cached_history(int(type_id), self._region_id())
            if cached:
                self._item_raw = [
                    (
                        str(r.get("date") or ""),
                        float(r.get("average") or 0.0),
                        float(r.get("volume") or 0.0),
                        float(r.get("highest") or r.get("average") or 0.0),
                        float(r.get("lowest") or r.get("average") or 0.0),
                    )
                    for r in cached
                ]
        except Exception:
            log.debug("读取物品高低价历史缓存失败，退回 read_history", exc_info=True)
        if not self._item_raw:
            try:
                from services.price_history import read_history

                raw = list(read_history(int(type_id), self._region_id()) or [])
                self._item_raw = [
                    (str(d), float(avg or 0.0), float(vol or 0.0), float(avg or 0.0), float(avg or 0.0))
                    for d, avg, vol in raw
                ]
            except Exception:
                log.exception("读取物品成交历史失败：%s", name)
                self._item_raw = []
        self._rebuild_item_history()

    def _rebuild_item_history(self) -> None:
        """按当前粒度切物品走势的点（与主图 _rebuild_series 同构）。"""
        days = ITEM_RANGE_DAYS[self._item_range_index]
        rows = self._item_raw[-days:] if days > 0 else list(self._item_raw)
        prices: list[dict] = []
        volumes: list[dict] = []
        band: list[dict] = []
        vol_bars: list[float] = []
        candles: list[dict] = []
        labels: list[str] = []
        prev_close: float | None = None
        for i, row in enumerate(rows):
            day = str(row[0])
            avg = float(row[1])
            vol = float(row[2])
            hi = float(row[3]) if len(row) > 3 else avg
            lo = float(row[4]) if len(row) > 4 else avg
            op = prev_close if (prev_close is not None and prev_close > 0) else avg
            chg_pct = ((avg / prev_close - 1.0) * 100.0) if (prev_close is not None and prev_close > 0) else 0.0
            prev_close = avg
            prices.append({"x": i, "y": avg})
            volumes.append({"x": i, "y": vol})
            band.append({"hi": hi, "lo": lo})
            vol_bars.append(vol)
            candles.append(
                {
                    "date": day,
                    "open": op,
                    "close": avg,
                    "high": max(hi, op, avg),
                    "low": min(lo, op, avg),
                    "volume": vol,
                    "turnover": avg * vol,
                    "chg_pct": chg_pct,
                }
            )
            labels.append(_short_date(day))
        self._item_history = [{"label": "成交均价", "token": "PRIMARY", "points": prices, "note": ""}] if prices else []
        self._item_volume = (
            [{"label": "成交量", "token": "ACCENT_CYAN", "points": volumes, "note": ""}] if volumes else []
        )
        self._item_price_band = band
        self._item_volume_bars = vol_bars
        self._item_candles = candles
        self._item_labels = labels
        ref_lines: list[dict] = []
        buy_p = _as_float(self._advice.get("buyPrice"))
        sell_p = _as_float(self._advice.get("sellPrice"))
        if buy_p is not None and buy_p > 0:
            ref_lines.append({"value": buy_p, "label": f"买一 {_num(buy_p)}", "color": _contrast_color("ACCENT_GREEN")})
        if sell_p is not None and sell_p > 0:
            ref_lines.append({"value": sell_p, "label": f"卖一 {_num(sell_p)}", "color": _contrast_color("ACCENT_RED")})
        self._item_ref_lines = ref_lines
        if rows:
            self._item_note = f"{self._item_name} · 成交均价（含高低带/成交量）· 最近 {len(rows)} 个交易日"
        else:
            self._item_note = f"{self._item_name}：本地没有成交历史（先在顶栏「更新价格」）"

    @Slot()
    def refreshChains(self) -> None:
        """快速刷新产业链物化缓存（只跑 `refresh_chain_daily`，不触碰 74 万行 MER 5 指数重算）。"""
        if self._chain_busy:
            return
        self._chain_busy = True
        self._status_text = "正在刷新产业链物化缓存…"
        self.refreshStateChanged.emit()

        from ui_qml.workers.trade_workers import spawn

        worker = ChainRefreshWorker(self._region_id(), barometer_days=self._barometer_days)
        self._chain_worker = worker
        worker.chains_ready_signal.connect(self._on_chains_ready)
        worker.barometer_ready_signal.connect(self._on_barometer_ready)
        worker.finished_signal.connect(self._on_chains_refreshed)
        worker.failed_signal.connect(self._on_chains_failed)
        spawn(worker)

    @Slot(object)
    def _on_barometer_ready(self, baro: object) -> None:
        if isinstance(baro, dict) and baro:
            self._apply_barometer(baro)
            self.dataChanged.emit()

    @Slot()
    def _on_chains_refreshed(self) -> None:
        self._chain_busy = False
        self._chain_worker = None
        self._status_text = "就绪"
        self.refreshStateChanged.emit()

    @Slot(str)
    def _on_chains_failed(self, message: str) -> None:
        self._chain_busy = False
        self._chain_worker = None
        self._status_text = f"刷新产业链失败：{message}"
        self.refreshStateChanged.emit()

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
        """`IndexRefreshWorker` / `ChainRefreshWorker` 算完产业链日线后立即刷新 UI。"""
        if isinstance(chains, list) and chains:
            self._apply_chains(chains)
            self.dataChanged.emit()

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
        tid = int(type_id or 0)
        if tid <= 0:
            return []
        try:
            chain_svc = _chain_service()
            fn = getattr(chain_svc, "get_item_industrial_anchors", None)
            if not callable(fn):
                return []
            hangar_id = self._active_hangar_id()
            try:
                res = fn(tid, region_id=self._region_id(), hangar_id=hangar_id)
            except TypeError:
                res = fn(tid, self._region_id(), hangar_id)
            if isinstance(res, list):
                return [x for x in res if isinstance(x, dict)]
            if isinstance(res, dict):
                lines = res.get("ref_lines") or res.get("refLines") or []
                return [x for x in lines if isinstance(x, dict)]
        except Exception:
            log.debug("读取工业成本/持仓锚点失败 type_id=%s", tid, exc_info=True)
        return []

    def _resolve_item_name(self, type_id: int) -> str:
        tid = int(type_id or 0)
        if tid <= 0:
            return ""
        for collection in (
            self._lp_full_rows,
            self._chain_catalog_rows,
            self._chain_components,
            self._qualified,
            self._market,
            self._members,
        ):
            for row in collection or []:
                if not isinstance(row, dict):
                    continue
                rtid = int(_as_float(row.get("typeId") or row.get("type_id")) or 0)
                if rtid == tid:
                    name = str(row.get("name") or row.get("itemName") or row.get("item_name") or "").strip()
                    if name:
                        return name
        try:
            from core.container import get_container

            db = get_container().db
            getter = getattr(db, "get_item_name", None)
            if callable(getter):
                name = str(getter(tid) or "").strip()
                if name:
                    return name
        except Exception:
            log.debug("读取物品名称失败: type_id=%s", tid, exc_info=True)
        return str(tid)

    @Slot(int, int, result=str)
    def copyMultibuyById(self, type_id: int, qty: int = 1) -> str:
        """按 type_id 生成 EVE 多重购买文本（`<名称> <数量>`）并写入剪贴板。"""
        tid = int(type_id or 0)
        if tid <= 0:
            return ""
        safe_qty = max(1, int(qty or 1))
        name = self._resolve_item_name(tid)
        text = f"{name} {safe_qty}"
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(text)
        self._set_action_status(f"已复制 Multibuy：{text}")
        return text

    @Slot(str, result=str)
    def copyMultibuyText(self, text: str) -> str:
        """将多行 EVE 多重购买文本写入剪贴板并提示用户。"""
        clean = str(text or "").strip()
        if not clean:
            self._set_action_status("没有可复制的 Multibuy 内容")
            return ""
        cb = QGuiApplication.clipboard()
        if cb is not None:
            cb.setText(clean)
        line_count = len([ln for ln in clean.splitlines() if ln.strip()])
        self._set_action_status(f"已复制 Multibuy（{line_count} 行）")
        return clean

    @Slot(int, int, result="QVariantMap")
    def getLpBpcBreakdown(self, bpc_type_id: int, runs: int = 1) -> dict[str, Any]:
        """调用 bom_cost_engine.get_bpc_material_gaps 获取 LP BPC 造船材料与机库缺口明细。"""
        tid = int(bpc_type_id or 0)
        safe_runs = max(1, int(runs or 1))
        if tid <= 0:
            return {"ok": False, "items": [], "note": "无效蓝图 ID"}
        try:
            from services import bom_cost_engine

            fn = getattr(bom_cost_engine, "get_bpc_material_gaps", None)
            if not callable(fn):
                return {"ok": False, "items": [], "note": "后端尚未提供 get_bpc_material_gaps"}
            hangar_id = self._active_hangar_id()
            try:
                res = fn(tid, hangar_id=hangar_id, region_id=self._region_id(), runs=safe_runs)
            except TypeError:
                res = fn(tid, hangar_id, self._region_id(), safe_runs)
            if isinstance(res, dict):
                return res
            return {"ok": True, "items": list(res or [])}
        except Exception as exc:
            log.debug("读取 LP BPC 材料缺口失败 type_id=%s", tid, exc_info=True)
            return {"ok": False, "items": [], "note": f"读取失败：{exc}"}

    @staticmethod
    def _favorite_lp_corps_path() -> str:
        return os.path.join(data_dir(), "lp_favorite_corps.json")

    def _load_favorite_lp_corps(self) -> list[str]:
        raw = _read_json(self._favorite_lp_corps_path())
        items = raw.get("corps") if isinstance(raw, dict) else []
        if not isinstance(items, list):
            return []
        return [str(x).strip() for x in items if str(x or "").strip()]

    def _save_favorite_lp_corps(self) -> None:
        try:
            _atomic_write_json(self._favorite_lp_corps_path(), {"corps": list(self._favorite_lp_corps)})
        except Exception:
            log.debug("保存收藏 LP 军团列表失败", exc_info=True)

    @Slot(str)
    def toggleFavoriteLpCorp(self, corp_name: str) -> None:
        """收藏或取消收藏指定 LP 军团并落盘。"""
        name = str(corp_name or "").strip()
        if not name:
            return
        if name in self._favorite_lp_corps:
            self._favorite_lp_corps = [c for c in self._favorite_lp_corps if c != name]
        else:
            self._favorite_lp_corps = [*self._favorite_lp_corps, name]
        self._save_favorite_lp_corps()
        self.favoriteLpCorpsChanged.emit()
        self._apply_lp_memory_filter()
        self.lpChanged.emit()

    @Slot(bool)
    def setLpFavOnly(self, enabled: bool) -> None:
        """切换「仅显示收藏军团」开关。"""
        flag = bool(enabled)
        if flag == self._lp_fav_only:
            return
        self._lp_fav_only = flag
        self.lpFavOnlyChanged.emit()
        self._apply_lp_memory_filter()
        self.lpChanged.emit()

    @Slot(str)
    def setLpSortBy(self, sort_by: str) -> None:
        """切换 LP 排序模式（'isk_per_lp' | 'liquidity'）。"""
        mode = "liquidity" if str(sort_by or "").strip().lower() == "liquidity" else "isk_per_lp"
        if mode == self._lp_sort_by:
            return
        self._lp_sort_by = mode
        self._apply_lp_memory_filter()
        self.lpChanged.emit()

    @Slot()
    def refreshAiAlerts(self) -> None:
        """0-Token 本地预警检测：调用 market_chain_service.compute_ai_alert_triggers，绝不调用 LLM。"""
        triggers: list[dict[str, Any]] = []
        summary = ""
        try:
            chain_svc = _chain_service()
            fn = getattr(chain_svc, "compute_ai_alert_triggers", None)
            if callable(fn):
                hangar_id = self._active_hangar_id()
                try:
                    res = fn(region_id=self._region_id(), hangar_id=hangar_id)
                except TypeError:
                    res = fn(self._region_id(), hangar_id)
                if isinstance(res, dict):
                    triggers = [x for x in list(res.get("triggers") or res.get("items") or []) if isinstance(x, dict)]
                    summary = str(res.get("summary") or "")
                elif isinstance(res, list):
                    triggers = [x for x in res if isinstance(x, dict)]
        except Exception:
            log.debug("本地 0-Token AI 预警计算失败", exc_info=True)
        if not summary:
            summary = f"{len(triggers)} 条异动/阈值预警" if triggers else "暂无异常预警"
        self._ai_alert_triggers = triggers
        self._ai_alert_summary = summary
        self.aiAlertsChanged.emit()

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
                drop_worker(worker)
                setattr(self, attr, None)
        for cworker in list(getattr(self, "_catalog_workers", None) or ()):
            drop_worker(cworker)
        if hasattr(self, "_catalog_workers"):
            self._catalog_workers.clear()
        self._loading = False
        self._chain_busy = False
        self._lp_sync_busy = False
        self._everef_busy = False
