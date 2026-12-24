"""后台调度器：复刻桌面壳的价格时效广播、自动备份与每日数据库维护。"""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from api.events import publish_event
from api.jobs import get_job_manager
from core.logger import log
from services.database_manager import get_db
from services.user_settings import load_settings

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
                from services.db_backup import maybe_daily_backup

                maybe_daily_backup()
        except Exception:
            log.debug("后台每日自动备份执行失败", exc_info=True)
        try:
            from services.db_maintenance import maybe_run_daily_maintenance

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
        regions = settings.get("update_regions") or ["Jita"]

        def _job(_token: Any, report: Any) -> dict[str, Any]:
            report(0, 1, "正在自动同步行情价格...")
            from services.data_sync_service import run_data_sync

            res = run_data_sync(["prices"], force=False)
            publish_event("prices_updated", {"regions": regions, "auto": True})
            publish_event("price_freshness", get_price_freshness())
            return {"ok": True, "result": res}

        get_job_manager().submit("price_sync", "自动更新市场行情", _job)

    def _loop(self) -> None:
        if not self._stop.wait(2.5):
            self._run_daily_maintenance()
        while not self._stop.is_set():
            try:
                publish_event("price_freshness", get_price_freshness())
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
