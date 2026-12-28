"""后台调度器：统一多域自动同步调度、价格时效广播、自动备份与每日数据库维护。"""

from __future__ import annotations

import sqlite3
import threading
import time
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from api.events import publish_event
from api.jobs import get_job_manager
from api.routes.system.common import _format_status_row, _invalidate_scoring_caches
from core.logger import log
from services.infra.database_manager import get_db
from services.infra.event_bus import EVENT_PRICES_UPDATED, get_event_bus
from services.infra.user_settings import load_settings

_BJ_TZ = timezone(timedelta(hours=8))
_DOMAIN_TRIGGER_COOLDOWN_SEC = 180.0
_STARTUP_CHECK_DELAY_SEC = 10.0


def get_price_freshness() -> dict[str, Any]:
    """查询最新行情抓取时间与红黄绿状态（<10m 绿 / <30m 黄 / >=30m 红）。"""
    try:
        row = get_db().query_one("mkt", "SELECT MAX(fetch_time) AS last_ts FROM market_prices")
    except sqlite3.OperationalError as exc:
        if "no such table" in str(exc).lower():
            log.debug("market_prices 表尚未初始化，价格时效降级为空", exc_info=True)
            row = None
        else:
            raise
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
        self._last_domain_trigger: dict[str, float] = {}

    def start(self) -> None:
        """启动后台调度线程（幂等）。"""
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, daemon=True, name="eve-api-scheduler")
            self._thread.start()

    def stop(self, timeout: float = 3.0) -> None:
        """请求停止后台调度线程并等待退出（避免与关库竞态）。"""
        self._stop.set()
        with self._lock:
            thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=max(0.0, float(timeout)))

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

    def _check_auto_domain_updates(self) -> None:
        from services.esi import data_sync_service

        cfg = data_sync_service.get_sync_config()
        if not cfg.get("auto_sync_enabled", True):
            return

        now = time.time()
        statuses = data_sync_service.get_sync_status()
        due_domains: list[str] = []
        for item in statuses:
            key = str(item.get("key") or "")
            if not key or not item.get("autoEnabled") or item.get("isFresh"):
                continue
            last_trig = self._last_domain_trigger.get(key, 0.0)
            if now - last_trig >= _DOMAIN_TRIGGER_COOLDOWN_SEC:
                due_domains.append(key)

        if not due_domains:
            return

        for key in due_domains:
            self._last_domain_trigger[key] = now

        def _job(token: Any, report: Any) -> dict[str, Any]:
            report(0, 1, f"正在自动同步过期数据域（{', '.join(due_domains)}）...")

            def _msg_cb(msg: str) -> None:
                if msg:
                    report(0, 1, str(msg))

            res = data_sync_service.run_data_sync(
                due_domains,
                force=False,
                progress_cb=_msg_cb,
                should_stop=lambda: bool(token.cancelled),
            )
            outcomes = res.get("outcomes") if isinstance(res, dict) else {}
            if isinstance(outcomes, dict):
                prices_out = outcomes.get("prices")
                if isinstance(prices_out, dict) and prices_out.get("status") in ("ok", "partial"):
                    _invalidate_scoring_caches()
                    get_event_bus().publish(EVENT_PRICES_UPDATED, {"auto": True, "domains": due_domains})
                    publish_event("price_freshness", get_price_freshness())
                contracts_out = outcomes.get("contracts")
                if isinstance(contracts_out, dict) and contracts_out.get("status") in ("ok", "partial"):
                    publish_event("contracts_updated", {"auto": True, "domains": due_domains})
                    publish_event("courier_contracts_updated", {"auto": True, "domains": due_domains})

            publish_event(
                "data_sync_status",
                {"domains": [_format_status_row(r) for r in data_sync_service.get_sync_status()]},
            )
            report(1, 1, f"自动同步完成（{', '.join(due_domains)}）")
            return {"ok": True, "domains": due_domains, "result": res}

        get_job_manager().submit(
            "data_sync",
            f"自动同步数据（{len(due_domains)} 项）",
            _job,
            dedup_key="data_sync:auto",
        )

    def _loop(self) -> None:
        started_at = time.monotonic()
        if not self._stop.wait(2.5):
            self._run_daily_maintenance()
        while not self._stop.is_set():
            try:
                publish_event("price_freshness", get_price_freshness())
                if time.monotonic() - started_at >= _STARTUP_CHECK_DELAY_SEC:
                    self._check_auto_domain_updates()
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
