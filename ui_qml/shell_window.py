"""QML 外壳窗口 —— 顶替 Widgets 版主窗口。

Win32 无边框装饰/拖动已拆分至 `ui_qml.shell_native_chrome`，
价格同步/定时器/区域设置已拆分至 `ui_qml.shell_price_sync`，
页面生命周期钩子契约已定义于 `ui_qml.page_hooks`。
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    Property,
    QObject,
    QRect,
    QRunnable,
    QSize,
    Qt,
    QThread,
    QThreadPool,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QAction, QColor, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtQuick import QQuickItem, QQuickView
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from core.constants import TRADE_HUBS
from core.container import get_container
from core.logger import log
from core.paths import ensure_dirs_exist, window_geometry_file
from domain.theme_contrast import ensure_contrast
from services.event_bus import (
    EVENT_CHAR_CONFIG_CHANGED,
    EVENT_HANGAR_CONFIG_CHANGED,
    get_event_bus,
)
from ui_qml import shell_native_chrome as _chrome
from ui_qml import shell_price_sync as _price_sync
from ui_qml.app_icon import ASSETS_DIR
from ui_qml.bridge import CONTEXT_NAME, theme_singleton
from ui_qml.constants import NAV_TREE
from ui_qml.host import QML_ROOT
from ui_qml.icon_provider import PROVIDER_ID, PhosphorIconProvider
from ui_qml.icons import ICON_MAP
from ui_qml.page_hooks import (
    HOOK_RESTORE_STATE,
    HOOK_SAVE_STATE,
    HOOK_SET_ACTIVE,
    HOOK_SHOWN,
    HOOK_SHUTDOWN,
    HOOK_STATUS,
    call_optional,
    call_page_hook,
    find_market_pulse,
    get_market_pulse,
    prepare_settings_dialog,
    refresh_page_after_char_change,
)
from ui_qml.registry import QmlPage, build_qml_page, register_migrated_pages
from ui_qml.theme import registry as theme
from ui_qml.workers.managed_worker import ManagedWorker

__all__ = ["ShellWindow", "ShellWindowBridge"]

_SHELL_QML = "shell/Main.qml"

#: 系统设置里「AI」标签的下标（与 SettingsDialog.qml 的 TabButton 顺序一致）。
_AI_SETTINGS_TAB = 4


class _ShellRunnable(QRunnable):
    """基于 QThreadPool 的轻量后台任务包装（自动释放 + 线程 DB 连接清理）。"""

    def __init__(self, fn: Callable[[], None]) -> None:
        super().__init__()
        self._fn = fn
        self.setAutoDelete(True)

    def run(self) -> None:
        try:
            self._fn()
        finally:
            try:
                from services.database_manager import get_db

                get_db().close_thread_connections()
            except Exception:
                log.debug("_ShellRunnable 线程连接释放跳过", exc_info=True)


class _StatusLabelShim:
    """`mw._status_label.setText(...)` 的薄壳替身，转发到状态栏。"""

    def __init__(self, window: ShellWindow) -> None:
        self._window = window

    def setText(self, text: str) -> None:
        self._window.set_status(text)


class _DailyBackupWorker(ManagedWorker):
    """后台执行每日 user.db 自动备份，避免阻塞 UI 主线程。"""

    def __init__(self, keep: int, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._keep = keep

    def run(self) -> None:
        from services import db_backup

        try:
            db_backup.maybe_daily_backup(keep=self._keep)
        except Exception:
            log.exception("每日自动备份线程失败")


class ShellWindowBridge(QObject):
    """外壳自己的桥：导航 / 窗口控制 / 状态栏 / 价格信息，全部面向 `shell/Main.qml`。"""

    stateChanged = Signal()
    navChanged = Signal()
    statusChanged = Signal()
    progressChanged = Signal()
    priceAgeChanged = Signal()
    regionChanged = Signal()
    autoUpdateChanged = Signal()
    pinnedChanged = Signal()
    maximizedChanged = Signal()
    syncStateChanged = Signal()
    themeChanged = Signal()

    def __init__(self, window: ShellWindow) -> None:
        super().__init__(window)
        self._window = window
        self._logo_source_cache: dict[str, str] = {}
        self._sync_domains_cache: list[dict] = []
        self._sync_domains_refreshing = False

    # ── QML 读 ────────────────────────────────────────────────

    appTitle = Property(str, lambda self: "EVE 商人助手", constant=True)

    @Property(list, notify=themeChanged)
    def navItems(self) -> list[dict]:
        return [
            {
                "key": key,
                "label": label,
                "icon": self.iconFile(icon),
                "color": self.navIconColor(color_token),
            }
            for key, label, icon, color_token in NAV_TREE
        ]

    @Slot(str, result=str)
    def navIconColor(self, token: str) -> str:
        color = getattr(theme, token, None)
        if not isinstance(color, str):
            log.warning("导航配色 token 不存在：%s", token)
            return theme.TEXT_SECONDARY
        return ensure_contrast(color, theme.BG_SURFACE)

    @Property(str, notify=themeChanged)
    def logoSource(self) -> str:
        name = "logo_dark.png" if theme.is_dark_mode() else "logo_light.png"
        cached = self._logo_source_cache.get(name)
        if cached is not None:
            return cached
        path = Path(ASSETS_DIR) / name
        url = QUrl.fromLocalFile(str(path)).toString() if path.exists() else ""
        self._logo_source_cache[name] = url
        return url

    @Slot(str, result=str)
    def iconFile(self, key: str) -> str:
        return ICON_MAP.get(key, key)

    @Property(str, notify=navChanged)
    def currentKey(self) -> str:
        return self._window.current_page_key()

    @Property(str, notify=statusChanged)
    def statusText(self) -> str:
        return self._window._status_text

    @Property(bool, notify=progressChanged)
    def progressVisible(self) -> bool:
        return self._window._progress_visible

    @Property(int, notify=progressChanged)
    def progressValue(self) -> int:
        return self._window._progress_value

    @Property(int, notify=progressChanged)
    def progressMaximum(self) -> int:
        return self._window._progress_maximum

    @Property(str, notify=priceAgeChanged)
    def priceAgeText(self) -> str:
        return self._window._price_age_text

    @Property(QColor, notify=priceAgeChanged)
    def priceAgeColor(self) -> QColor:
        return self._window._price_age_color

    @Property(str, notify=regionChanged)
    def regionText(self) -> str:
        return self._window.region_text()

    @Property(list, notify=regionChanged)
    def regions(self) -> list[dict]:
        return [{"name": name, "checked": name in self._window._update_regions} for name in TRADE_HUBS]

    @Property(bool, notify=autoUpdateChanged)
    def autoUpdate(self) -> bool:
        return self._window._auto_update_enabled

    @Property(str, notify=autoUpdateChanged)
    def autoUpdateText(self) -> str:
        return self._window.auto_update_text()

    @Property(bool, notify=pinnedChanged)
    def pinned(self) -> bool:
        return self._window.is_pinned()

    @Property(bool, notify=maximizedChanged)
    def maximized(self) -> bool:
        return self._window.windowState() == Qt.WindowState.WindowMaximized

    # ── QML 写 ────────────────────────────────────────────────

    @Slot(str)
    def navigate(self, key: str) -> None:
        self._window.navigate_to(key)

    @Property("QVariantList", notify=syncStateChanged)  # type: ignore[arg-type]
    def syncDomains(self) -> list[dict]:
        return list(self._sync_domains_cache)

    @Property(bool, notify=syncStateChanged)
    def syncBusy(self) -> bool:
        return bool(self._window._data_sync_busy)

    @Slot()
    def refreshSyncStatus(self) -> None:
        if self._sync_domains_refreshing or self._window._closing:
            return
        self._sync_domains_refreshing = True

        def _fetch() -> None:
            domains: list[dict] = []
            try:
                from services.data_sync_service import get_sync_status

                domains = get_sync_status()
            except Exception:
                log.debug("异步刷新同步状态失败", exc_info=True)

            def _apply() -> None:
                self._sync_domains_refreshing = False
                if self._window._closing:
                    return
                self._sync_domains_cache = domains
                self._emit(self.syncStateChanged)

            QTimer.singleShot(0, self, _apply)

        QThreadPool.globalInstance().start(_ShellRunnable(_fetch))

    @Slot()
    def refreshPrice(self) -> None:
        self._window.trigger_price_update()

    @Slot(str, bool)
    def runDataSync(self, domain: str, force: bool = False) -> None:
        """统一数据同步中心入口：domain='' 表示全部智能增量同步，否则同步指定领域。"""
        dom = str(domain or "").strip()
        if dom == "prices":
            self._window.trigger_price_update()
            return
        if self._window._data_sync_busy:
            self._window.set_status("数据同步正在进行中，请稍候…")
            return
        self._window._data_sync_busy = True
        self.syncStateChanged.emit()
        self._window.set_status("正在执行统一数据同步…")

        def _job() -> None:
            statuses: list[dict] | None = None
            try:
                from services.data_sync_service import run_data_sync

                domains_arg = [dom] if dom else None
                res = run_data_sync(
                    domains=domains_arg,
                    force=bool(force),
                    price_trigger=(lambda: QTimer.singleShot(0, self, self._window.trigger_price_update))
                    if (not dom or dom == "prices")
                    else None,
                    progress_cb=lambda msg: QTimer.singleShot(
                        0, self, lambda m=msg: self._window.set_status(m) if not self._window._closing else None
                    ),
                )
                if isinstance(res.get("statuses"), list):
                    statuses = res["statuses"]
                outcomes = res.get("outcomes") or {}
                parts = [f"{k}:{v.get('status')}" for k, v in outcomes.items()]
                done_msg = "统一数据同步完成（" + " · ".join(parts) + "）" if parts else "数据均为最新，无需重复同步"
            except Exception as exc:
                done_msg = f"数据同步失败：{exc}"

            def _finish() -> None:
                self._window._data_sync_busy = False
                if self._window._closing:
                    return
                if statuses is not None:
                    self._sync_domains_cache = statuses
                self._emit(self.syncStateChanged)
                if statuses is None:
                    self.refreshSyncStatus()
                self._window.set_status(done_msg)
                mp = find_market_pulse(self._window)
                if mp is not None:
                    try:
                        mp.refresh(True)
                    except Exception:
                        log.debug("数据同步完成后刷新 MarketPulseBridge 失败", exc_info=True)

            QTimer.singleShot(0, self, _finish)

        QThreadPool.globalInstance().start(_ShellRunnable(_job))

    @Slot(bool)
    def setAutoUpdate(self, enabled: bool) -> None:
        self._window.set_auto_update(enabled)

    @Slot(str, bool)
    def setRegion(self, name: str, checked: bool) -> None:
        self._window.set_update_region(name, checked)

    @Slot()
    def openSysSettings(self) -> None:
        self._window.show_sys_settings()

    @Slot()
    def openAiSettings(self) -> None:
        self._window.show_sys_settings(initial_tab=_AI_SETTINGS_TAB)

    @Slot()
    def openCharSettings(self) -> None:
        self._window.show_char_settings()

    @Slot()
    def openHangarSettings(self) -> None:
        self._window.show_hangar_settings()

    @Slot()
    def togglePin(self) -> None:
        self._window.set_pinned(not self._window.is_pinned())

    @Slot()
    def minimize(self) -> None:
        self._window.showMinimized()

    @Slot()
    def maximizeOrRestore(self) -> None:
        if self.maximized:
            self._window.showNormal()
        else:
            self._window.showMaximized()

    @Slot()
    def closeWindow(self) -> None:
        QTimer.singleShot(0, self._window.close)

    @Slot(float, float, float, float, result=bool)
    def beginMove(self, press_x: float, press_y: float, x: float, y: float) -> bool:
        return self._window.begin_move(press_x, press_y, x, y)

    @Slot()
    def endMove(self) -> None:
        self._window.end_move()

    @Slot(int)
    def startResize(self, edges: int) -> None:
        self._window.startSystemResize(Qt.Edge(edges))

    def _emit(self, signal: Any) -> None:
        from core.qt_noise import shutting_down

        if shutting_down():
            return
        signal.emit()

    def notify(self) -> None:
        self._emit(self.stateChanged)

    def notify_nav(self) -> None:
        self._emit(self.navChanged)

    def notify_status(self) -> None:
        self._emit(self.statusChanged)

    def notify_progress(self) -> None:
        self._emit(self.progressChanged)

    def notify_price_age(self) -> None:
        self._emit(self.priceAgeChanged)

    def notify_region(self) -> None:
        self._emit(self.regionChanged)

    def notify_auto_update(self) -> None:
        self._emit(self.autoUpdateChanged)

    def notify_pinned(self) -> None:
        self._emit(self.pinnedChanged)

    def notify_maximized(self) -> None:
        self._emit(self.maximizedChanged)

    def notify_theme(self) -> None:
        self._emit(self.themeChanged)


class ShellWindow(QQuickView):
    """QML 外壳窗口。对页面的公开接口与 `MainWindow` 一致。"""

    def __init__(self, hot_reload: bool = False) -> None:
        super().__init__()

        theme.set_geometry_file(window_geometry_file())
        ensure_dirs_exist()

        self.setTitle("EVE 商人助手")
        self.setFlags(self.flags() | Qt.WindowType.FramelessWindowHint)
        self.setMinimumSize(QSize(1200, 700))
        self.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)

        # ── 主题 ──
        theme.apply_theme(theme.load_theme_preference())
        theme.add_theme_listener(self._on_theme_changed)
        self._sync_window_color()

        # ── 状态（QML 只读，见 ShellWindowBridge）──
        self._status_text = "就绪"
        self._progress_visible = False
        self._progress_value = 0
        self._progress_maximum = 0
        self._price_age_text = "价格: —"
        self._price_age_color = QColor(theme.TEXT_SECONDARY)
        self._update_regions: list[str] = self._load_update_regions()
        self._update_interval_minutes = self._load_interval()
        self._auto_update_enabled = self._load_auto_update()
        self._pinned = False
        self._data_sync_busy = False
        self._price_timer: QTimer | None = None
        self._price_worker: Any = None
        self._check_worker: Any = None
        self._backup_worker: QThread | None = None
        self._price_active: tuple[Any, list[Any]] | None = None
        self._price_queue: list[tuple[Any, Any]] = []
        self._trade_cart: Any = None
        self._tray_icon: QSystemTrayIcon | None = None
        self._pages: dict[str, QmlPage] = {}
        self._dirty_pages: set[str] = set()
        self._settings_dialog: Any = None
        self._market_pulse_bridge: Any = None
        self._current_key = ""
        self._status_label = _StatusLabelShim(self)
        self._closing = False

        # ── QML ──
        self._bridge = ShellWindowBridge(self)
        self.rootContext().setContextProperty(CONTEXT_NAME, theme_singleton())
        self.rootContext().setContextProperty("shell", self._bridge)

        from ui_qml.bridge.ai_bridge import AiBridge

        self._ai_bridge = AiBridge(self)
        self._ai_bridge.navigateRequested.connect(lambda key, _meta: self.navigate_to(key))  # type: ignore[call-overload]
        self.rootContext().setContextProperty("ai", self._ai_bridge)

        self._icon_provider = PhosphorIconProvider()
        engine = self.engine()
        if engine is not None:
            engine.addImageProvider(PROVIDER_ID, self._icon_provider)

        self.setSource(QUrl.fromLocalFile(str(QML_ROOT / _SHELL_QML)))
        if self.status() == QQuickView.Status.Error:
            errors = "; ".join(err.toString() for err in self.errors())
            log.error("外壳 QML 加载失败 %s: %s", _SHELL_QML, errors)
            raise RuntimeError(f"外壳 QML 加载失败：{errors}")

        root = self.rootObject()
        content_area = root.property("contentArea") if root is not None else None
        if not isinstance(content_area, QQuickItem):
            raise RuntimeError("shell/Main.qml 没有给出 contentArea（页面无处安放）")
        self._content_area: QQuickItem = content_area
        self._content_area.widthChanged.connect(self._resize_pages)
        self._content_area.heightChanged.connect(self._resize_pages)

        # 建页面前先整包导入 `services.importers`，避免与工作线程惰性导入撞锁死锁。
        import services.importers  # noqa: F401

        self._register_pages()

        # ── 窗口状态 ──
        self.windowStateChanged.connect(lambda _state: self._bridge.notify_maximized())
        theme.restore_window_geometry(self)
        self._normal_rect = QRect(self.geometry())
        self._drag_handed_off = False

        # ── 价格 ──
        self._price_age_timer = QTimer(self)
        self._price_age_timer.timeout.connect(self.refresh_price_time)
        self._price_age_timer.start(60 * 1000)
        self._init_price_check()
        if self._auto_update_enabled and self._update_interval_minutes > 0:
            self._start_price_timer()

        # ── 热重载 / 托盘 / 每日备份 ──
        self._hot_reload_enabled = hot_reload
        if hot_reload:
            self._hot_reload_timer = QTimer(self)
            self._hot_reload_timer.timeout.connect(self._check_hot_reload)
            self._hot_reload_timer.start(500)
            from core import hot_reload as _hr

            state = _hr.read_state()
            if state:
                self.restore_state(state)
                _hr.clear_state()

        # 启动期 init_check.check_all() 已由 Main.py 的 StartupCheckWorker 在后台线程执行完成，
        # 此处不再重复在主线程同步扫描。
        QTimer.singleShot(100, self._init_tray_icon)
        QTimer.singleShot(1200, self._maybe_daily_backup)
        QTimer.singleShot(2500, self._maybe_daily_maintenance)

        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._stop_running_threads)

        first = NAV_TREE[0][0]
        if first:
            self.navigate_to(first)

    # ══════════════════════════════════════════════════════════
    #  窗口级（Win32 无边框逻辑委托至 ui_qml.shell_native_chrome）
    # ══════════════════════════════════════════════════════════

    def _sync_window_color(self) -> None:
        if theme.theme_material() == "solid":
            self.setColor(QColor(theme.BG_DARK))
        else:
            self.setColor(Qt.GlobalColor.transparent)

    def _on_theme_changed(self) -> None:
        try:
            self._sync_window_color()
            self._apply_window_backdrop()
            self._bridge.notify_theme()
        except RuntimeError:
            log.debug("窗口已销毁，注销主题监听器")
            theme.remove_theme_listener(self._on_theme_changed)

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)  # type: ignore[arg-type]
        self._apply_window_backdrop()
        if self._pinned:
            self._apply_pin(True)

    def _apply_window_backdrop(self) -> None:
        _chrome.apply_window_backdrop(self)

    def nativeEvent(self, eventType: Any, message: Any) -> Any:
        handled = _chrome.handle_native_event(self, message)
        if handled is not None:
            return handled
        return super().nativeEvent(eventType, message)

    def _minmax_info(self, lParam: int) -> int:
        return _chrome.minmax_info(self, lParam)

    @staticmethod
    def _resize_border_width() -> int:
        return _chrome.resize_border_width()

    def _nchittest(self, lParam: int) -> int:
        return _chrome.nchittest(self, lParam)

    def moveEvent(self, event: Any) -> None:
        super().moveEvent(event)  # type: ignore[arg-type]
        self._normal_rect = _chrome.remember_normal_rect(self, self._normal_rect)

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)  # type: ignore[arg-type]
        self._normal_rect = _chrome.remember_normal_rect(self, self._normal_rect)

    def begin_move(self, press_x: float, press_y: float, x: float, y: float) -> bool:
        if not _chrome.should_start_move(press_x, press_y, x, y):
            return False
        if self._drag_handed_off:
            return True
        self._drag_handed_off = True
        if self.windowState() == Qt.WindowState.WindowMaximized:
            ratio = (x / self.width()) if self.width() else 0.5
            _chrome.restore_before_move(self, self._normal_rect, ratio)
        _chrome.start_native_drag(self)
        return True

    def end_move(self) -> None:
        self._drag_handed_off = False

    def closeEvent(self, event: Any) -> None:
        from core import hot_reload as _hr
        from core.qt_noise import begin_shutdown

        begin_shutdown()
        _hr.clear_trigger()
        self._closing = True
        # 顺序：_stop_running_threads() 必须先于 _teardown_qml()（后者会清空 _pages）。
        self._stop_running_threads()
        self._teardown_qml()
        theme.remove_theme_listener(self._on_theme_changed)
        theme.save_window_geometry(self)
        for w in QApplication.topLevelWidgets():
            if w is not self and w.isVisible():
                w.close()
        for win in QGuiApplication.topLevelWindows():
            if win is not self and win.isVisible():
                win.close()
        if self._tray_icon:
            self._tray_icon.hide()
        super().closeEvent(event)  # type: ignore[arg-type]

    def _teardown_qml(self) -> None:
        dlg, self._settings_dialog = self._settings_dialog, None
        if dlg is not None:
            try:
                dlg.close()
                dlg.deleteLater()
            except Exception:
                log.debug("关闭缓存设置对话框失败", exc_info=True)
        for page in self._pages.values():
            if page.item is not None:
                page.item.deleteLater()
        self._pages.clear()
        self._dirty_pages.clear()
        if self.rootObject() is not None:
            self.setSource(QUrl())

    def _stop_running_threads(self) -> None:
        from core.qt_noise import begin_shutdown
        from ui_qml.workers.lifecycle import drop_worker

        begin_shutdown()
        for page in self._pages.values():
            try:
                call_page_hook(page.hooks, HOOK_SHUTDOWN)
            except Exception:
                log.exception("页面关机钩子失败")
        if self._ai_bridge is not None:
            try:
                call_optional(self._ai_bridge, HOOK_SHUTDOWN)
            except Exception:
                log.exception("AI 桥关机钩子失败")
        if self._market_pulse_bridge is not None:
            try:
                call_optional(self._market_pulse_bridge, HOOK_SHUTDOWN)
            except Exception:
                log.exception("市场大盘桥关机钩子失败")
        cart, self._trade_cart = self._trade_cart, None
        if cart is not None:
            try:
                cart.dispose()
            except Exception:
                log.exception("购物车窗口关闭失败")
        from ui_qml.workers.lifecycle import wait_detached

        seen: set[int] = set()
        explicit_workers = [
            getattr(self, "_price_worker", None),
            getattr(self, "_price_check_worker", None),
            getattr(self, "_backup_worker", None),
        ]
        for worker in [*explicit_workers, *self.findChildren(QThread)]:
            if worker is None or id(worker) in seen:
                continue
            seen.add(id(worker))
            drop_worker(worker, cancel=True, wait_ms=3000)
        try:
            QThreadPool.globalInstance().waitForDone(3000)
        except Exception:
            log.debug("ShellWindow QThreadPool waitForDone 跳过", exc_info=True)
        try:
            wait_detached(timeout_ms=3000)
        except Exception:
            log.debug("ShellWindow wait_detached 跳过", exc_info=True)

    # ══════════════════════════════════════════════════════════
    #  外壳公开 API
    # ══════════════════════════════════════════════════════════

    def set_status(self, text: str) -> None:
        self._status_text = str(text)
        self._bridge.notify_status()

    def show_progress(self, text: str = "", maximum: int = 0) -> None:
        self._status_text = text or "处理中..."
        self._progress_visible = True
        self._progress_maximum = max(0, int(maximum))
        self._progress_value = 0
        self._bridge.notify_status()
        self._bridge.notify_progress()

    def update_progress(self, value: int, text: str = "") -> None:
        self._progress_value = int(value)
        if text:
            self._status_text = text
            self._bridge.notify_status()
        self._bridge.notify_progress()

    def hide_progress(self, text: str = "就绪") -> None:
        self._progress_visible = False
        self._progress_maximum = 0
        self._status_text = text
        self._bridge.notify_status()
        self._bridge.notify_progress()

    def navigate_to(self, key: str) -> bool:
        """切到某个导航页（找不到返回 False）。"""
        page = self._ensure_page(key)
        if page is None:
            return False
        self._current_key = key
        call_optional(
            self._ai_bridge,
            "setPageContext",
            key,
            str(self._titles.get(key, key) if hasattr(self, "_titles") else getattr(page, "title", key) or key),
        )
        for pkey, other in self._pages.items():
            other.item.setVisible(pkey == key)
            call_page_hook(other.hooks, HOOK_SET_ACTIVE, pkey == key)
        hooks = page.hooks
        call_page_hook(hooks, HOOK_STATUS)
        if key in self._dirty_pages:
            self._dirty_pages.discard(key)
            self._refresh_single_page(key, page)
        call_page_hook(hooks, HOOK_SHOWN)
        self._refresh_ai_panels()
        if key == "watchlist":
            call_page_hook(hooks, "trigger_price_check")
        self._bridge.notify_nav()
        return True

    def _refresh_ai_panels(self) -> None:
        bridge = self._ai_bridge
        if bridge is None:
            return
        if not bool(getattr(bridge, "chatOpened", False)):
            try:
                call_optional(bridge, "mark_dirty")
            except Exception:
                log.debug("标记 AI 面板 dirty 失败", exc_info=True)
            return
        try:
            call_optional(bridge, "refresh", False)
        except Exception:
            log.exception("AI 面板刷新失败，本页面板可能停在旧数据")

    def current_page_key(self) -> str:
        return self._current_key

    # ══════════════════════════════════════════════════════════
    #  页面
    # ══════════════════════════════════════════════════════════

    def _ensure_page(self, key: str) -> QmlPage | None:
        """按需懒加载导航页（已构建则直接复用）。"""
        existing = self._pages.get(key)
        if existing is not None:
            return existing
        valid_keys = {k for k, _label, _icon, _color in NAV_TREE}
        if key not in valid_keys:
            return None
        engine = self.engine()
        if engine is None:
            raise RuntimeError("外壳没有 QQmlEngine，无法建页面")
        register_migrated_pages()
        page = build_qml_page(key, self, engine, self._content_area)
        if page is None:
            log.warning("页面 %s 未迁移到 QML 或加载失败，本页暂缺", key)
            return None
        page.item.setVisible(False)
        if self._content_area is not None:
            page.item.setWidth(self._content_area.width())
            page.item.setHeight(self._content_area.height())
        self._pages[key] = page
        if key == "watchlist":
            pulse = get_market_pulse(page.hooks)
            ask_sig = getattr(pulse, "aiAskRequested", None) if pulse is not None else None
            ask_handler = getattr(self._ai_bridge, "askWithContext", None) if self._ai_bridge is not None else None
            if ask_sig is not None and callable(getattr(ask_sig, "connect", None)) and callable(ask_handler):
                ask_sig.connect(ask_handler)
        return page

    def _register_pages(self) -> None:
        register_migrated_pages()
        engine = self.engine()
        if engine is None:
            raise RuntimeError("外壳没有 QQmlEngine，无法建页面")
        landing_key = NAV_TREE[0][0] if NAV_TREE else ""
        if landing_key:
            self._ensure_page(landing_key)
        self._resize_pages()
        log.info("QML 外壳已预载 %d/%d 个页面（其余按需懒加载）", len(self._pages), len(NAV_TREE))

    def _resize_pages(self) -> None:
        from core.qt_noise import shutting_down

        if shutting_down() or not self._pages:
            return
        w = self._content_area.width()
        h = self._content_area.height()
        for page in self._pages.values():
            page.item.setWidth(w)
            page.item.setHeight(h)

    # ══════════════════════════════════════════════════════════
    #  状态保存 / 恢复（热重载与退出用）
    # ══════════════════════════════════════════════════════════

    def save_state(self) -> dict:
        pages: dict[str, Any] = {}
        state = {"version": 1, "current_page": self._current_key, "pages": pages}
        for key, page in self._pages.items():
            try:
                called, result = call_page_hook(page.hooks, HOOK_SAVE_STATE)
                if called:
                    pages[key] = result
            except Exception:
                log.exception("保存页面状态失败: %s", key)
        return state

    def restore_state(self, data: dict | None) -> None:
        if not data:
            return
        key = data.get("current_page")
        if key:
            self.navigate_to(key)
        for pkey, pdata in data.get("pages", {}).items():
            page = self._pages.get(pkey)
            if page is None:
                continue
            try:
                call_page_hook(page.hooks, HOOK_RESTORE_STATE, pdata)
            except Exception:
                log.exception("恢复页面状态失败: %s", pkey)

    # ══════════════════════════════════════════════════════════
    #  价格（逻辑委托至 ui_qml.shell_price_sync）
    # ══════════════════════════════════════════════════════════

    def _clear_worker_ref(self, attr: str, worker: QThread) -> None:
        if getattr(self, attr, None) is worker:
            setattr(self, attr, None)

    def _init_price_check(self) -> None:
        _price_sync.init_price_check(self)

    def _on_price_check_done(self, needs_update: bool, status_text: str) -> None:
        _price_sync.on_price_check_done(self, needs_update, status_text)

    def trigger_price_update(self) -> None:
        _price_sync.trigger_price_update(self)

    def request_price_update(self, regions: list[str] | None, on_done: Any = None) -> None:
        _price_sync.request_price_update(self, regions, on_done)

    def _start_price_update(self, regions: list[str] | None, on_done: Any) -> None:
        _price_sync.start_price_update(self, regions, on_done)

    def _on_price_update_progress(self, value: int, maximum: int, message: str) -> None:
        _price_sync.on_price_update_progress(self, value, maximum, message)

    def _on_price_update_done(self, success: bool, message: str) -> None:
        _price_sync.on_price_update_done(self, success, message, container_getter=get_container)

    def _refresh_single_page(self, key: str, page: QmlPage) -> None:
        from ui_qml.page_hooks import refresh_page_after_price_update

        refresh_page_after_price_update(key, page)

    def _refresh_pages_after_price_update(self) -> None:
        _price_sync.refresh_pages_after_price_update(self)

    @staticmethod
    def _fire_price_callbacks(active: Any, message: str) -> None:
        _price_sync.fire_price_callbacks(active, message)

    def _drain_price_queue(self) -> None:
        _price_sync.drain_price_queue(self)

    def trade_cart(self) -> Any:
        if self._trade_cart is None:
            from ui_qml.views.trade_cart_window import TradeCartController

            self._trade_cart = TradeCartController(self)
        return self._trade_cart

    def _check_and_notify_price_changes(self) -> None:
        _price_sync.check_and_notify_price_changes(self)

    def refresh_price_time(self) -> None:
        _price_sync.refresh_price_age(self, container_getter=get_container)

    def _set_price_age(self, text: str, color: str) -> None:
        self._price_age_text = text
        self._price_age_color = QColor(color)
        self._bridge.notify_price_age()

    def _refresh_price_age(self) -> None:
        _price_sync.refresh_price_age(self, container_getter=get_container)

    def auto_update_text(self) -> str:
        return _price_sync.auto_update_text(self._auto_update_enabled, self._update_interval_minutes)

    def region_text(self) -> str:
        return _price_sync.region_text(self._update_regions)

    def set_update_region(self, name: str, checked: bool) -> None:
        _price_sync.set_update_region(self, name, checked)

    def set_auto_update(self, enabled: bool) -> None:
        _price_sync.set_auto_update(self, enabled)

    def _start_price_timer(self) -> None:
        _price_sync.start_price_timer(self)

    def _stop_price_timer(self) -> None:
        _price_sync.stop_price_timer(self)

    def _load_interval(self) -> int:
        return _price_sync.load_interval()

    def _load_auto_update(self) -> bool:
        return _price_sync.load_auto_update()

    def _load_update_regions(self) -> list[str]:
        return _price_sync.load_update_regions()

    def _save_settings(self) -> None:
        _price_sync.save_price_settings(self)

    # ── 置顶 ──────────────────────────────────────────────────

    def is_pinned(self) -> bool:
        return self._pinned

    def set_pinned(self, pinned: bool) -> None:
        self._pinned = bool(pinned)
        self._apply_pin(self._pinned)
        self._bridge.notify_pinned()

    def _apply_pin(self, checked: bool) -> None:
        _chrome.apply_window_pin(self, checked)

    # ══════════════════════════════════════════════════════════
    #  设置对话框 / 托盘 / 热重载 / 每日备份
    # ══════════════════════════════════════════════════════════

    def show_char_settings(self) -> None:
        from ui_qml.bridge.char_settings_bridge import CharSettingsQmlDialog

        dlg = CharSettingsQmlDialog(self)
        dlg.accepted.connect(self._on_char_settings_accepted)
        dlg.exec()

    def _on_char_settings_accepted(self) -> None:
        get_event_bus().publish(EVENT_CHAR_CONFIG_CHANGED, {})
        refreshed_hooks: set[int] = set()
        pages = self._pages
        current_key = self._current_key

        def _refresh_page(key: str) -> None:
            page = pages.get(key)
            hooks = page.hooks if page is not None else None
            if hooks is None or id(hooks) in refreshed_hooks:
                return
            refreshed_hooks.add(id(hooks))
            refresh_page_after_char_change(hooks)

        if current_key:
            _refresh_page(current_key)
        _refresh_page("industry")
        _refresh_page("estimate")
        call_optional(self._ai_bridge, "refresh")

    def show_sys_settings(self, initial_tab: int = 0) -> None:
        from ui_qml.bridge.settings_bridge import SettingsQmlDialog

        dlg = self._settings_dialog
        if dlg is None:
            dlg = SettingsQmlDialog(self, self, initial_tab=initial_tab)
            self._settings_dialog = dlg
        else:
            prepare_settings_dialog(dlg, initial_tab)
        dlg.exec()

    def show_hangar_settings(self) -> None:
        from ui_qml.bridge.hangar_settings_bridge import HangarSettingsQmlDialog

        HangarSettingsQmlDialog(self).exec()
        page = self._pages.get("industry")
        if page is not None:
            call_page_hook(page.hooks, "load_plans")
        storage = self._pages.get("storage")
        if storage is not None:
            call_page_hook(storage.hooks, "refreshAll")
        get_event_bus().publish(EVENT_HANGAR_CONFIG_CHANGED, {})

    def _show_init_wizard(self, auto_mode: bool = False) -> None:
        from ui_qml.bridge.init_wizard_bridge import InitWizardQmlDialog

        InitWizardQmlDialog(auto_mode=auto_mode).exec()

    def _show_about(self) -> None:
        from core.version import __version__
        from ui_qml.bridge.message_dialog import FMessageDialog

        FMessageDialog.about(
            None,
            "关于 EVE 商人助手",
            f"EVE 商人助手 v{__version__}\n\n"
            "基于 PySide6 重构\n"
            "为 EVE Online 玩家提供工业制造、市场贸易辅助工具。\n\n"
            "数据来源: EVE Swagger Interface (ESI)\n"
            "© 2026",
        )

    def _maybe_daily_backup(self) -> None:
        if self._closing:
            return
        if self._backup_worker is not None and self._backup_worker.isRunning():
            return
        from services import user_settings

        if not user_settings.get_backup_enabled():
            return
        worker = _DailyBackupWorker(user_settings.get_backup_keep(), self)
        self._backup_worker = worker
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(lambda w=worker: self._clear_worker_ref("_backup_worker", w))
        worker.start()

    def _maybe_daily_maintenance(self) -> None:
        import os

        if self._closing or os.environ.get("EVE_DISABLE_GEOMETRY_SAVE") == "1":
            return

        def _job() -> None:
            try:
                from services.db_maintenance import maybe_run_daily_maintenance

                maybe_run_daily_maintenance()
            except Exception:
                log.debug("每日数据库自动维护失败（不影响主流程）", exc_info=True)

        QThreadPool.globalInstance().start(_ShellRunnable(_job))

    def _check_hot_reload(self) -> None:
        from core import hot_reload as _hr

        if not _hr.is_triggered():
            return
        state = self.save_state()
        _hr.write_state(state)
        _hr.clear_trigger()
        QApplication.quit()

    def _init_tray_icon(self) -> None:
        import os

        if not QSystemTrayIcon.isSystemTrayAvailable():
            self._tray_icon = None
            return

        from core.paths import ICON_DIR

        icon: QIcon | None = None
        if os.path.isdir(ICON_DIR):
            for fname in sorted(os.listdir(ICON_DIR)):
                fpath = os.path.join(ICON_DIR, fname)
                if os.path.isfile(fpath) and fname.lower().endswith((".png", ".ico", ".svg", ".xpm")):
                    icon = QIcon(fpath)
                    if not icon.isNull():
                        break
        if icon is None or icon.isNull():
            pixmap = QPixmap(64, 64)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.PRIMARY))
            painter.drawRoundedRect(4, 4, 56, 56, 12, 12)
            painter.setBrush(QColor(theme.TEXT_ON_PRIMARY))
            font = painter.font()
            font.setPointSize(28)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "E")
            painter.end()
            icon = QIcon(pixmap)

        self._tray_icon = QSystemTrayIcon(self)
        self._tray_icon.setIcon(icon)
        self._tray_icon.setToolTip("EVE 商人助手")

        menu = QMenu()
        self._tray_menu = menu
        menu.setObjectName("sys_menu")
        show_action = QAction("打开主窗口", self)
        show_action.triggered.connect(self._tray_show_window)
        menu.addAction(show_action)
        menu.addSeparator()
        exit_action = QAction("退出", self)
        exit_action.triggered.connect(QApplication.quit)
        menu.addAction(exit_action)
        self._tray_icon.setContextMenu(menu)
        self._tray_icon.activated.connect(self._on_tray_activated)
        self._tray_icon.show()

    def _tray_show_window(self) -> None:
        self.show()
        self.raise_()
        self.requestActivate()

    def _on_tray_activated(self, reason: Any) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._tray_show_window()
