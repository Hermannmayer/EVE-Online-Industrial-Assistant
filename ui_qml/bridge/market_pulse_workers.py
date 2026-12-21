"""市场大盘后台 QThread worker 与整页数据并行读取。"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from PySide6.QtCore import QObject, Signal

from core.logger import log
from ui_qml.bridge.market_pulse_formatters import (
    _HUB_MIN_DAYS,
    _MOVER_DAYS,
    _MOVER_LIMIT,
    _TURNOVER_DAYS,
    DEFAULT_BAROMETER_DAYS,
    _format_catalog_row,
)
from ui_qml.workers.managed_worker import ManagedWorker

__all__ = [
    "ChainRefreshWorker",
    "EverefSyncWorker",
    "IndexRefreshWorker",
    "LpSyncWorker",
    "PulseLoadWorker",
    "_CatalogSearchWorker",
    "_run_with_db_cleanup",
    "load_payload",
]


def _default_index_service() -> Any:
    from services import market_index_service

    return market_index_service


def _default_movers_service() -> Any:
    from services import market_movers_service

    return market_movers_service


def _default_chain_service() -> Any:
    from services import market_chain_service

    return market_chain_service


def _default_lp_store_service() -> Any:
    from services.importers import getlpstore

    return getlpstore


def _default_hub_snapshot_rows() -> list[dict]:
    from services.market_pulse_service import get_hub_snapshot_rows

    return get_hub_snapshot_rows(_HUB_MIN_DAYS)


def _default_turnover_series(region_id: int, days: int = _TURNOVER_DAYS) -> list[dict]:
    from services.market_pulse_service import get_turnover_series

    return get_turnover_series(region_id, days)


def _run_with_db_cleanup(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """在后台线程里执行 `fn`，退出时关闭当前线程的 SQLite 连接。"""
    try:
        return fn(*args, **kwargs)
    finally:
        try:
            from services.database_manager import get_db

            get_db().close_thread_connections()
        except Exception:
            log.debug("关闭后台线程数据库连接失败", exc_info=True)


def _close_thread_db_connections() -> None:
    try:
        from core.container import get_container

        get_container().db.close_thread_connections()
    except Exception:
        log.debug("关闭后台线程数据库连接失败", exc_info=True)


class IndexRefreshWorker(ManagedWorker):
    """「刷新指数」后台线程 —— 重算 `market_index_daily` 物化表。"""

    finished_signal = Signal(int)  # 写入的日指数行数
    chains_ready_signal = Signal(object)  # list[dict] refreshed dynamic chains
    failed_signal = Signal(str)

    def __init__(
        self,
        region_id: int,
        parent: QObject | None = None,
        *,
        index_service_fn: Callable[[], Any] | None = None,
        chain_service_fn: Callable[[], Any] | None = None,
    ) -> None:
        super().__init__(parent)
        self._region_id = int(region_id)
        self._index_service_fn = index_service_fn or _default_index_service
        self._chain_service_fn = chain_service_fn or _default_chain_service

    def run(self) -> None:
        try:
            written = self._index_service_fn().refresh_index_daily(self._region_id)
            try:
                chain_svc = self._chain_service_fn()
                refresh_chain = getattr(chain_svc, "refresh_chain_daily", None)
                if callable(refresh_chain):
                    refresh_chain(self._region_id)
                get_chains = getattr(chain_svc, "get_dynamic_chains", None)
                if callable(get_chains):
                    refreshed = get_chains(region_id=self._region_id)
                    if refreshed:
                        self.chains_ready_signal.emit(list(refreshed))
            except Exception:
                log.exception("重算产业链日线失败（忽略，不影响基础指数）")
            self.finished_signal.emit(int(written or 0))
        except Exception as ex:
            log.exception("重算市场指数失败")
            self.failed_signal.emit(str(ex))
        finally:
            _close_thread_db_connections()


class ChainRefreshWorker(ManagedWorker):
    """快速刷新产业链物化缓存（只跑 `refresh_chain_daily`，不触碰 74 万行 MER 5 指数重算）。"""

    chains_ready_signal = Signal(object)  # list[dict] refreshed dynamic chains
    barometer_ready_signal = Signal(object)  # dict refreshed barometer
    finished_signal = Signal()
    failed_signal = Signal(str)

    def __init__(
        self,
        region_id: int,
        barometer_days: int = DEFAULT_BAROMETER_DAYS,
        parent: QObject | None = None,
        *,
        chain_service_fn: Callable[[], Any] | None = None,
    ) -> None:
        super().__init__(parent)
        self._region_id = int(region_id)
        self._barometer_days = int(barometer_days)
        self._chain_service_fn = chain_service_fn or _default_chain_service

    def run(self) -> None:
        try:
            chain_svc = self._chain_service_fn()
            refresh_chain = getattr(chain_svc, "refresh_chain_daily", None)
            if callable(refresh_chain):
                refresh_chain(self._region_id)
            get_chains = getattr(chain_svc, "get_dynamic_chains", None)
            if callable(get_chains):
                refreshed = get_chains(region_id=self._region_id)
                if refreshed:
                    self.chains_ready_signal.emit(list(refreshed))
            get_baro = getattr(chain_svc, "get_economic_barometer", None)
            if callable(get_baro):
                try:
                    baro = get_baro(region_id=self._region_id, days=self._barometer_days)
                except TypeError:
                    baro = get_baro(region_id=self._region_id)
                if baro:
                    self.barometer_ready_signal.emit(dict(baro))
            self.finished_signal.emit()
        except Exception as ex:
            log.exception("刷新产业链物化缓存失败")
            self.failed_signal.emit(str(ex))
        finally:
            _close_thread_db_connections()


class LpSyncWorker(ManagedWorker):
    """「同步公开 LP 表」后台线程（调用 `services.importers.getlpstore.sync_lp_store_offers`）。"""

    finished_signal = Signal(object)  # dict result from get_lp_exchange_rates / sync
    failed_signal = Signal(str)

    def __init__(
        self,
        region_id: int,
        parent: QObject | None = None,
        *,
        lp_store_service_fn: Callable[[], Any] | None = None,
    ) -> None:
        super().__init__(parent)
        self._region_id = int(region_id)
        self._lp_store_service_fn = lp_store_service_fn or _default_lp_store_service

    def run(self) -> None:
        try:
            lp_svc = self._lp_store_service_fn()
            sync_fn = getattr(lp_svc, "sync_lp_store_offers", None)
            if not callable(sync_fn):
                raise RuntimeError("LP 同步服务尚未就绪（services.importers.getlpstore.sync_lp_store_offers）")
            sync_fn()
            rates_fn = getattr(lp_svc, "get_lp_exchange_rates", None)
            if callable(rates_fn):
                try:
                    rates = rates_fn(region_id=self._region_id, limit=0)
                except TypeError:
                    rates = rates_fn(region_id=self._region_id)
            else:
                rates = {}
            self.finished_signal.emit(dict(rates or {}))
        except Exception as ex:
            log.exception("同步 LP 商店数据失败")
            self.failed_signal.emit(str(ex))
        finally:
            _close_thread_db_connections()


class EverefSyncWorker(ManagedWorker):
    """EVE Ref 历史行情快速补齐后台线程。"""

    finished_signal = Signal(object)  # int or dict result
    failed_signal = Signal(str)

    def __init__(self, region_id: int, days: int = 90, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._region_id = int(region_id)
        self._days = max(1, int(days or 90))

    def run(self) -> None:
        try:
            from services.importers import everef_history

            sync_fn = getattr(everef_history, "sync_everef_history", None)
            if not callable(sync_fn):
                raise RuntimeError("EVE Ref 历史补齐服务尚未就绪（services.importers.everef_history）")
            result = sync_fn(region_ids=[self._region_id, 19000001], days=self._days)
            self.finished_signal.emit(result)
        except Exception as ex:
            log.exception("EVE Ref 历史同步失败")
            self.failed_signal.emit(str(ex))
        finally:
            _close_thread_db_connections()


def load_payload(
    region_id: int,
    barometer_days: int = DEFAULT_BAROMETER_DAYS,
    *,
    index_service_fn: Callable[[], Any] | None = None,
    chain_service_fn: Callable[[], Any] | None = None,
    movers_service_fn: Callable[[], Any] | None = None,
    lp_store_service_fn: Callable[[], Any] | None = None,
    hub_snapshot_fn: Callable[[], list[dict]] | None = None,
    turnover_fn: Callable[[int], list[dict]] | None = None,
) -> dict[str, Any]:
    """整页要用的本地数据，一次并行读全（在后台线程里跑，绝不碰网络）。"""
    get_index = index_service_fn or _default_index_service
    get_chain = chain_service_fn or _default_chain_service
    get_movers = movers_service_fn or _default_movers_service
    get_lp = lp_store_service_fn or _default_lp_store_service
    get_hubs = hub_snapshot_fn or _default_hub_snapshot_rows
    get_turnover = turnover_fn or _default_turnover_series

    def read(what: str, load: Callable[[], Any], default: Any) -> Any:
        try:
            return load()
        except Exception:
            log.exception("%s 失败", what)
            return default

    try:
        api = get_index()
    except Exception:
        log.exception("大盘后端未落地，整页退化成空态")
        return {}

    def _load_dashboard() -> tuple[list, list]:
        dashboard = read("读取指数卡片与序列", lambda: dict(api.get_dashboard(region_id)), {})
        if dashboard:
            return list(dashboard.get("cards") or []), list(dashboard.get("series") or [])
        return (
            list(read("读取指数卡片", lambda: api.get_index_cards(region_id), [])),
            list(read("读取指数序列", lambda: api.get_index_series(keys=None, region_id=region_id), [])),
        )

    def _opt_call(mod_fn: Callable[[], Any], attr: str, *args: Any, default: Any = None, **kwargs: Any) -> Any:
        try:
            mod = mod_fn()
            fn = getattr(mod, attr, None)
            if callable(fn):
                return fn(*args, **kwargs)
        except Exception:
            log.debug("可选接口 %s 暂不可用或失败", attr, exc_info=True)
        return default

    def _load_barometer() -> dict[str, Any]:
        fetch_days = max(365, int(barometer_days))
        res = _opt_call(get_chain, "get_economic_barometer", region_id=region_id, days=fetch_days, default={})
        if not res:
            res = _opt_call(get_chain, "get_economic_barometer", region_id=region_id, default={})
        return dict(res or {})

    def _load_lp() -> dict[str, Any]:
        res = _opt_call(get_lp, "get_lp_exchange_rates", region_id=region_id, limit=0, default={})
        if not res:
            res = _opt_call(get_lp, "get_lp_exchange_rates", region_id=region_id, default={})
        return dict(res or {})

    def _load_filtered_movers() -> dict[str, Any]:
        res = _opt_call(get_chain, "get_filtered_movers", region_id=region_id, default={})
        if not res:
            res = _opt_call(get_movers, "get_filtered_movers", region_id=region_id, default={})
        return dict(res or {})

    with ThreadPoolExecutor(max_workers=5, thread_name_prefix="pulse-load") as pool:
        f_dash = pool.submit(_run_with_db_cleanup, _load_dashboard)
        f_chains = pool.submit(
            _run_with_db_cleanup, _opt_call, get_chain, "get_dynamic_chains", region_id=region_id, default=[]
        )
        f_baro = pool.submit(_run_with_db_cleanup, _load_barometer)
        f_lp = pool.submit(_run_with_db_cleanup, _load_lp)
        f_macro = pool.submit(
            _run_with_db_cleanup, _opt_call, get_chain, "get_macro_sector_matrix", region_id=region_id, default=[]
        )
        f_alerts = pool.submit(
            _run_with_db_cleanup, _opt_call, get_chain, "get_affected_plan_alerts", region_id=region_id, default=[]
        )
        f_impacts = pool.submit(
            _run_with_db_cleanup, _opt_call, get_chain, "get_plan_cost_impacts", region_id=region_id, default=[]
        )
        f_fmovers = pool.submit(_run_with_db_cleanup, _load_filtered_movers)
        f_breadth = pool.submit(_run_with_db_cleanup, read, "读取市场广度", lambda: api.get_breadth(region_id), {})
        f_turn = pool.submit(_run_with_db_cleanup, read, "读取日成交额序列", lambda: get_turnover(region_id), [])
        f_movers = pool.submit(
            _run_with_db_cleanup,
            read,
            "读取市场异动榜",
            lambda: get_movers().get_movers(
                days=_MOVER_DAYS, limit=_MOVER_LIMIT, region_id=region_id, qualified_only=False
            ),
            [],
        )
        f_status = pool.submit(_run_with_db_cleanup, read, "读取各中心快照天数", get_hubs, [])

        cards_raw, series_raw = f_dash.result()
        dynamic_chains = f_chains.result()
        barometer = f_baro.result()
        lp_rates = f_lp.result()
        macro_sectors = f_macro.result()
        affected_alerts = f_alerts.result()
        plan_cost_impacts = f_impacts.result()
        filtered_movers = f_fmovers.result()
        breadth_val = dict(f_breadth.result() or {})
        turnover_val = list(f_turn.result() or [])
        movers_val = list(f_movers.result() or [])
        status_val = list(f_status.result() or [])

    raw_macro_list = macro_sectors.get("sectors", []) if isinstance(macro_sectors, dict) else (macro_sectors or [])
    macro_sectors_clean = [s for s in list(raw_macro_list) if isinstance(s, dict)]

    return {
        "cards": cards_raw,
        "series": series_raw,
        "breadth": breadth_val,
        "turnover": turnover_val,
        "movers": movers_val,
        "status": status_val,
        "dynamic_chains": list(dynamic_chains or []),
        "barometer": dict(barometer or {}),
        "affected_alerts": list(affected_alerts or []),
        "plan_cost_impacts": list(plan_cost_impacts or []),
        "filtered_movers": dict(filtered_movers or {}),
        "lp_rates": dict(lp_rates or {}),
        "macro_sectors": macro_sectors_clean,
    }


class PulseLoadWorker(ManagedWorker):
    """整页数据后台读取（卡片/曲线/篮子成员/广度/成交额/异动/数据状态行）。"""

    loaded_signal = Signal(object)  # dict payload
    failed_signal = Signal(str)

    def __init__(
        self,
        region_id: int,
        barometer_days: int = DEFAULT_BAROMETER_DAYS,
        parent: QObject | None = None,
        *,
        loader_fn: Callable[..., dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(parent)
        self._region_id = int(region_id)
        self._barometer_days = int(barometer_days)
        self._loader_fn = loader_fn or load_payload

    def run(self) -> None:
        try:
            self.loaded_signal.emit(self._loader_fn(self._region_id, barometer_days=self._barometer_days))
        except Exception as ex:
            log.exception("读取大盘页数据失败")
            self.failed_signal.emit(str(ex))
        finally:
            _close_thread_db_connections()


class _CatalogSearchWorker(ManagedWorker):
    """后台检索产业链目录（防止点击产业链卡片时阻塞主线程 2-3s）。"""

    loaded_signal = Signal(int, object, list, int)  # (seq, cache_key, formatted_rows, cache_gen)

    def __init__(
        self,
        seq: int,
        chain_key: str,
        query: str,
        role: str,
        region_id: int,
        cache_gen: int,
        fallback_components: list[dict[str, Any]],
        parent: QObject | None = None,
        *,
        chain_service_fn: Callable[[], Any] | None = None,
    ) -> None:
        super().__init__(parent)
        self._seq = int(seq)
        self._chain_key = str(chain_key or "")
        self._query = str(query or "")
        self._role = str(role or "product")
        self._region_id = int(region_id)
        self._cache_gen = int(cache_gen)
        self._fallback_components = list(fallback_components)
        self._chain_service_fn = chain_service_fn or _default_chain_service

    def _search_impl(self) -> None:
        raw_rows: list[dict[str, Any]] | None = None
        try:
            chain_svc = self._chain_service_fn()
            fn = getattr(chain_svc, "search_chain_catalog", None)
            if callable(fn) and self._chain_key:
                try:
                    raw_rows = list(
                        fn(
                            self._chain_key,
                            query=self._query,
                            role=self._role,
                            region_id=self._region_id,
                        )
                        or []
                    )
                except TypeError:
                    raw_rows = list(fn(self._chain_key, query=self._query, role=self._role) or [])
        except Exception:
            log.debug("search_chain_catalog 后台调用失败，退回内存过滤", exc_info=True)
            raw_rows = None

        if raw_rows is not None:
            formatted = [_format_catalog_row(item) for item in raw_rows]
        else:
            q_low = self._query.lower()
            filtered = [
                c
                for c in self._fallback_components
                if (self._role in ("all", "") or str(c.get("role") or "") == self._role)
                and (not q_low or q_low in str(c.get("name") or "").lower() or q_low == str(c.get("typeId") or ""))
            ]
            formatted = [_format_catalog_row(item) for item in filtered]

        cache_key = (self._chain_key, self._query, self._role, self._region_id)
        self.loaded_signal.emit(self._seq, cache_key, formatted, self._cache_gen)

    def run(self) -> None:
        _run_with_db_cleanup(self._search_impl)
