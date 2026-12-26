"""后台调度器：复刻桌面壳的价格时效广播、自动备份与每日数据库维护。"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from api.events import publish_event
from api.jobs import get_job_manager
from core.logger import log
from services.infra.database_manager import get_db
from services.infra.user_settings import load_settings

_BJ_TZ = timezone(timedelta(hours=8))


def get_price_freshness() -> dict[str, Any]:
    """查询最新行情抓取时间与红黄绿状态（<10m 绿 / <30m 黄 / >=30m 红）。"""
    row = get_db().query_one("mkt", "SELECT MAX(fetch_time) AS last_ts FROM market_prices")
    raw = row["last_ts"] if row else None
    last_ts = 0.0
    if isinstance(raw, (int, float)):
        last_ts = float(raw)
    elif isinstance(raw, str) and raw.strip():
        try:
            dt = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            last_ts = dt.timestamp()
        except ValueError:
            last_ts = 0.0
    if last_ts <= 0:
        return {
            "level": "none",
            "color": "gray",
            "minutes_ago": None,
            "label": "价格: 暂无数据",
            "fetch_time": 0,
            "bj_time": "",
        }
    now = time.time()
    mins = max(0, int((now - last_ts) // 60))
    bj_str = datetime.fromtimestamp(last_ts, tz=_BJ_TZ).strftime("%H:%M")
    if mins < 10:
        level, color = "fresh", "green"
    elif mins < 30:
        level, color = "warn", "yellow"
    else:
        level, color = "stale", "red"
    return {
        "level": level,
        "color": color,
        "minutes_ago": mins,
        "label": f"{mins} 分钟前 ({bj_str})",
        "fetch_time": last_ts,
        "bj_time": bj_str,
    }


class BackgroundScheduler:
    """进程级轻量后台调度器，随 FastAPI lifespan 启停。"""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._last_sync_at = 0.0

    def start(self) -> None:
        """启动后台调度线程（幂等）。"""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True, name="eve-api-scheduler")
            self._thread.start()

    def stop(self) -> None:
        """请求停止后台调度线程。"""
        self._stop.set()

    def _run_daily_maintenance(self) -> None:
        try:
            settings = load_settings()
            if settings.get("backup_enabled", True):
                from services.infra.db_backup import maybe_daily_backup

                maybe_daily_backup()
        except Exception:
            log.debug("后台每日自动备份执行失败", exc_info=True)
        try:
            from services.infra.db_maintenance import maybe_run_daily_maintenance

            maybe_run_daily_maintenance()
        except Exception:
            log.debug("后台每日数据库维护执行失败", exc_info=True)

    def _check_auto_price_update(self) -> None:
        settings = load_settings()
        if not settings.get("auto_update_enabled", True):
            return
        interval_min = int(settings.get("update_interval", 30) or 0)
        if interval_min <= 0:
            return
        if time.time() - self._last_sync_at < interval_min * 60:
            return
        fresh = get_price_freshness()
        mins_ago = fresh["minutes_ago"]
        if mins_ago is not None and mins_ago < interval_min:
            return
        self._last_sync_at = time.time()
        regions_raw = settings.get("update_regions")
        regions = [str(r) for r in regions_raw if r] if isinstance(regions_raw, list) and regions_raw else ["Jita"]

        def _job(token: Any, report: Any) -> dict[str, Any]:
            report(0, 1, f"正在自动同步行情价格（{', '.join(regions)}）...")
            from services.esi.data_sync_service import (
                _emit_sync_event,
                _record_sync_meta,
                bump_cache_generation,
            )
            from services.importers import getprices

            def _pct_cb(_pct: int, msg: str) -> None:
                if msg:
                    report(0, 1, str(msg))

            res = getprices.run_price_update(
                regions=regions,
                progress_cb=_pct_cb,
                should_stop=lambda: token.cancelled,
            )
            if isinstance(res, dict) and res.get("cancelled"):
                return {"ok": False, "cancelled": True, "regions": regions}
            summary = f"实时市场价格已更新（{', '.join(regions)}）"
            _record_sync_meta("prices", "ok", summary)
            gen = bump_cache_generation(_emit=False)
            try:
                from services.market.market_chain_service import clear_market_chain_caches

                clear_market_chain_caches()
            except Exception:
                log.debug("清理 market_chain 缓存失败", exc_info=True)
            _emit_sync_event(["prices"], gen)
            publish_event("prices_updated", {"regions": regions, "auto": True})
            publish_event("price_freshness", get_price_freshness())
            return {"ok": True, "regions": regions, "summary": summary}

        get_job_manager().submit("data_sync", "自动更新市场行情", _job, dedup_key="data_sync:prices")

    def _loop(self) -> None:
        started_at = time.monotonic()
        if not self._stop.wait(2.5):
            self._run_daily_maintenance()
        while not self._stop.is_set():
            try:
                publish_event("price_freshness", get_price_freshness())
                # 启动后至少等待 30s 再做首次自动行情检查，避免与前端冷启动争抢 I/O
                if time.monotonic() - started_at >= 30.0:
                    self._check_auto_price_update()
            except Exception:
                log.debug("后台调度循环执行异常", exc_info=True)
            finally:
                try:
                    get_db().close_thread_connections()
                except Exception:
                    log.debug("调度器回收 DB 连接失败", exc_info=True)
            self._stop.wait(60.0)


_scheduler = BackgroundScheduler()


def get_scheduler() -> BackgroundScheduler:
    """获取进程级全局后台调度器单例。"""
    return _scheduler
