"""ShellWindow 价格更新定时器、队列调度、价格时效与区域设置辅助函数。"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QSystemTrayIcon

from core.constants import TRADE_HUBS
from core.container import get_container
from core.logger import log
from services.event_bus import EVENT_PRICES_UPDATED, get_event_bus
from ui_qml.page_hooks import refresh_page_after_price_update
from ui_qml.theme import registry as theme


def load_interval() -> int:
    from services.user_settings import load_settings

    try:
        return max(0, min(1440, int(load_settings().get("update_interval", 30))))
    except (TypeError, ValueError):
        return 30


def load_auto_update() -> bool:
    from services.user_settings import load_settings

    return bool(load_settings().get("auto_update_enabled", True))


def load_update_regions() -> list[str]:
    from services.user_settings import load_settings

    regions = load_settings().get("update_regions", [])
    if isinstance(regions, list):
        valid = [r for r in regions if r in TRADE_HUBS]
        if valid:
            return valid
    return ["Jita"]


def save_price_settings(window: Any) -> None:
    from services.user_settings import save_settings

    try:
        save_settings(
            {
                "update_interval": window._update_interval_minutes,
                "auto_update_enabled": window._auto_update_enabled,
                "update_regions": list(window._update_regions),
            }
        )
    except Exception as e:
        window.set_status(f"保存设置失败: {e}")


def auto_update_text(enabled: bool, interval_minutes: int) -> str:
    if enabled and interval_minutes > 0:
        return f"每 {interval_minutes} 分钟"
    return "自动更新: 关"


def region_text(regions: list[str]) -> str:
    if set(regions) == set(TRADE_HUBS):
        return "区域: 全部"
    if not regions:
        return "区域: 无"
    if len(regions) <= 2:
        return f"区域: {', '.join(regions)}"
    return f"区域: {', '.join(regions[:2])} +{len(regions) - 2}"


def set_update_region(window: Any, name: str, checked: bool) -> None:
    if name not in TRADE_HUBS:
        return
    if checked and name not in window._update_regions:
        window._update_regions.append(name)
    elif not checked and name in window._update_regions:
        window._update_regions.remove(name)
    save_price_settings(window)
    window._bridge.notify_region()


def set_auto_update(window: Any, enabled: bool) -> None:
    window._auto_update_enabled = bool(enabled)
    save_price_settings(window)
    if enabled and window._update_interval_minutes > 0:
        start_price_timer(window)
        window.set_status(f"已开启自动更新（每 {window._update_interval_minutes} 分钟）")
    else:
        stop_price_timer(window)
        window.set_status("已关闭自动更新")
    window._bridge.notify_auto_update()


def start_price_timer(window: Any) -> None:
    stop_price_timer(window)
    if window._update_interval_minutes <= 0:
        return
    timer = QTimer(window)
    timer.timeout.connect(window._init_price_check)
    timer.start(window._update_interval_minutes * 60 * 1000)
    window._price_timer = timer


def stop_price_timer(window: Any) -> None:
    timer = window._price_timer
    if timer is not None:
        timer.stop()
        timer.deleteLater()
        window._price_timer = None


def init_price_check(window: Any) -> None:
    from ui_qml.workers.main_window_workers import PriceCheckWorker

    worker = PriceCheckWorker(window._update_interval_minutes, window)
    window._check_worker = worker
    worker.result.connect(window._on_price_check_done)
    worker.finished.connect(worker.deleteLater)
    worker.finished.connect(lambda w=worker: window._clear_worker_ref("_check_worker", w))
    worker.start()


def on_price_check_done(window: Any, needs_update: bool, status_text: str) -> None:
    window.set_status(status_text)
    refresh_price_age(window)
    if not needs_update:
        return
    if window._auto_update_enabled:
        window.set_status("正在自动更新价格...")
        QTimer.singleShot(1000, window.trigger_price_update)
    else:
        window.set_status("价格数据需要更新（自动更新已关闭）")


def trigger_price_update(window: Any) -> None:
    regions = None if set(window._update_regions) == set(TRADE_HUBS) else window._update_regions
    if regions is not None and not regions:
        window.set_status("请先在区域菜单勾选至少一个贸易中心")
        return
    window.request_price_update(regions)


def request_price_update(window: Any, regions: list[str] | None, on_done: Any = None) -> None:
    """请求更新指定区域的价格；已有更新在跑时串行排队。"""
    if window._price_worker is not None and window._price_worker.isRunning():
        window._price_queue.append((regions, on_done))
        window.set_status("价格更新已在运行中，本次已排队")
        return
    start_price_update(window, regions, on_done)


def start_price_update(window: Any, regions: list[str] | None, on_done: Any) -> None:
    window.set_status(f"正在更新 {', '.join(regions)}..." if regions else "正在从 ESI 获取市场价格...")
    window.show_progress(window._status_text, 0)

    from ui_qml.workers.main_window_workers import PriceUpdateWorker

    window._price_active = (regions, [on_done] if on_done is not None else [])
    worker = PriceUpdateWorker(regions, window)
    window._price_worker = worker
    worker.finished_signal.connect(window._on_price_update_done)
    worker.progress.connect(window._on_price_update_progress)
    worker.finished.connect(worker.deleteLater)
    worker.finished.connect(lambda w=worker: window._clear_worker_ref("_price_worker", w))
    worker.start()


def on_price_update_progress(window: Any, value: int, maximum: int, message: str) -> None:
    window.show_progress(message, maximum)
    window.update_progress(value)


def fire_price_callbacks(active: Any, message: str) -> None:
    """回调逐个隔离：一个炸了不该拖住队列里其余的。"""
    if not active:
        return
    regions, callbacks = active
    for cb in callbacks:
        try:
            cb(regions, message)
        except Exception:
            log.exception("价格更新完成回调失败")


def drain_price_queue(window: Any) -> None:
    if not window._price_queue:
        return
    regions, on_done = window._price_queue.pop(0)
    start_price_update(window, regions, on_done)


def on_price_update_done(
    window: Any,
    success: bool,
    message: str,
    *,
    container_getter: Callable[[], Any] = get_container,
) -> None:
    window.hide_progress("价格更新完成" if success else f"价格更新失败: {message}")
    active, window._price_active = window._price_active, None
    window._fire_price_callbacks(active, message)
    window._drain_price_queue()
    if not success:
        return
    try:
        from services.scoring_service import invalidate_cache

        invalidate_cache()
        container_getter().scoring_service().invalidate_cache()
    except Exception:
        log.exception("价格更新后清缓存失败")
    window._refresh_price_age()
    window._refresh_pages_after_price_update()
    get_event_bus().publish(EVENT_PRICES_UPDATED, {"message": message})
    window._check_and_notify_price_changes()


def refresh_pages_after_price_update(window: Any) -> None:
    current_key = getattr(window, "_current_key", "")
    dirty_pages = getattr(window, "_dirty_pages", None)
    for key, page in getattr(window, "_pages", {}).items():
        if key == current_key:
            if dirty_pages is not None:
                dirty_pages.discard(key)
            refresh_page_after_price_update(key, page)
        elif dirty_pages is not None:
            dirty_pages.add(key)


def refresh_price_age(window: Any, *, container_getter: Callable[[], Any] = get_container) -> None:
    try:
        latest = container_getter().market_repo.get_latest_fetch_time()
        if not latest:
            window._set_price_age("价格: 暂无数据", theme.TEXT_SECONDARY)
            return
        try:
            dt = datetime.strptime(latest, "%Y-%m-%d %H:%M:%S")
            now_utc = datetime.now(UTC).replace(tzinfo=None)
            diff_min = int((now_utc - dt).total_seconds() / 60)
            if diff_min < 10:
                color = theme.GREEN
            elif diff_min < 30:
                color = theme.ACCENT_YELLOW
            else:
                color = theme.ACCENT_RED
            bj_str = (dt.replace(tzinfo=UTC) + timedelta(hours=8)).strftime("%H:%M")
            window._set_price_age(f"价格: {diff_min} 分钟前 ({bj_str})", color)
        except Exception:
            window._set_price_age("价格: 解析异常", theme.TEXT_SECONDARY)
    except Exception:
        window._set_price_age("价格: 数据库未就绪", theme.TEXT_SECONDARY)


def check_and_notify_price_changes(window: Any) -> None:
    try:
        from services.watchlist_manager import check_price_changes

        changes = check_price_changes()
        if not changes:
            return
        parts = []
        for c in changes[:3]:
            name = c["name"]
            if c["old_buy"] and c["new_buy"] and abs(c["new_buy"] - c["old_buy"]) > 0.01:
                parts.append(f"{name}: 买 {c['old_buy']:.2f}→{c['new_buy']:.2f}")
            elif c["old_sell"] and c["new_sell"] and abs(c["new_sell"] - c["old_sell"]) > 0.01:
                parts.append(f"{name}: 卖 {c['old_sell']:.2f}→{c['new_sell']:.2f}")
        details = "; ".join(parts)
        count = len(changes)
        if count > 3:
            details += f" …等 {count} 个"
        msg = f"{count} 个物品价格发生变化"
        window.set_status(f"🔔 {msg}")
        tray_icon = window._tray_icon
        if tray_icon is not None and tray_icon.isVisible():
            tray_icon.showMessage(
                "EVE 商人助手 - 价格变化",
                details or msg,
                QSystemTrayIcon.MessageIcon.Information,
                5000,
            )
    except Exception as ex:
        window.set_status(f"价格变化检测失败: {ex}")


__all__ = [
    "auto_update_text",
    "check_and_notify_price_changes",
    "drain_price_queue",
    "fire_price_callbacks",
    "init_price_check",
    "load_auto_update",
    "load_interval",
    "load_update_regions",
    "on_price_check_done",
    "on_price_update_done",
    "on_price_update_progress",
    "refresh_pages_after_price_update",
    "refresh_price_age",
    "region_text",
    "request_price_update",
    "save_price_settings",
    "set_auto_update",
    "set_update_region",
    "start_price_timer",
    "start_price_update",
    "stop_price_timer",
    "trigger_price_update",
]
