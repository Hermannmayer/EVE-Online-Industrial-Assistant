"""QML 外壳窗口 —— 顶替 Widgets 版主窗口。

**为什么必须是 `QQuickWindow`（这里是它的子类 `QQuickView`）**：外壳一旦由 QML 绘制，
页面就不能再是 `QQuickWidget`（它是 QWidget，Qt 明确不支持嵌进 `QQuickWindow`），
所以页面改成 `Item`（见 `ui_qml/registry.build_qml_page`）——这一步是**连带的**，
不是可选的。

`QQuickView` 而不是裸 `QQuickWindow`：要 `setSource()` 加载 `shell/Main.qml`。
`nativeEvent` 是 `QWindow` 的虚函数，子类照样能重写，无边框窗口那套（`WM_NCCALCSIZE` /
`WM_NCHITTEST` / `WM_GETMINMAXINFO`）逐行照搬原实现，行为不变。

**启动链路的约束（见 `Main.py`）一条都不能破**：单实例锁、`QQuickStyle` 先于任何 QML、
splash → 主窗时序、`aboutToQuit` 的两条清理、以及「用 QObject 绑定槽接收 QThread 信号」
（普通函数会被 DirectConnection 投到工作线程，在那里造窗口会死锁）。
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from PySide6.QtCore import Property, QObject, QRect, QSize, Qt, QThread, QTimer, QUrl, Signal, Slot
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
    EVENT_PRICES_UPDATED,
    get_event_bus,
)
from ui_qml.app_icon import ASSETS_DIR
from ui_qml.bridge import CONTEXT_NAME, theme_singleton
from ui_qml.constants import NAV_TREE
from ui_qml.host import QML_ROOT
from ui_qml.icon_provider import PROVIDER_ID, PhosphorIconProvider
from ui_qml.icons import ICON_MAP
from ui_qml.registry import QmlPage, build_qml_page, register_migrated_pages
from ui_qml.theme import registry as theme

__all__ = ["ShellWindow", "ShellWindowBridge"]

_SHELL_QML = "shell/Main.qml"

#: 系统设置里「AI」标签的下标（与 SettingsDialog.qml 的 TabButton 顺序一致）。
#: AI 的全部配置项都只在系统设置里做，不再有独立的「AI 配置」对话框。
_AI_SETTINGS_TAB = 4

#: 「按下 vs 拖动」的判定阈值（px）。优先用系统 SM_CXDRAG/SM_CYDRAG，取不到才用这个兜底。
_DRAG_THRESHOLD = 4


def _drag_threshold() -> int:
    """系统拖动阈值（SM_CXDRAG/SM_CYDRAG 取较大者）。非 Win32 或取不到 → 兜底 4px。

    取系统值是必要的：Windows 上鼠标的「手抖」幅度是可调的，写死会出现
    「我明明只是点了一下，窗口却还原了」。
    """
    if sys.platform == "win32":
        try:
            import ctypes

            user32 = ctypes.windll.user32
            SM_CXDRAG, SM_CYDRAG = 68, 69
            return max(int(user32.GetSystemMetrics(SM_CXDRAG)), int(user32.GetSystemMetrics(SM_CYDRAG)))
        except Exception:
            log.debug("读系统拖动阈值失败，回落 %dpx", _DRAG_THRESHOLD)
    return _DRAG_THRESHOLD


#: 页面钩子里「切页时外壳会顺手调」的那几个。
#: 批次 7.4 之前这组由 `SpecPageHost` 转发（那条路已随 Widgets 回退脚手架删除），现在这里是唯一定义处。
_HOOK_REFRESH = "refresh_display"
_HOOK_STATUS = "update_status_bar"
#: 页面**被切到前台**时同步一次（工业页用它重读价格设置）。
#: 批次 7.4 起工业页控制器是 `QObject`、没有 `showEvent` 可依赖，这条分发是**唯一**唤醒路径 ——
#: 钩子名改了或这里删了都是静默失效：从仓库页改完材料倍率切回工业页，工具栏旋钮停在旧值且不报错。
_HOOK_SHOWN = "on_shown"


class _StatusLabelShim:
    """`mw._status_label.setText(...)` 的替身。

    设置对话框那族桥按 Widgets 版的形状取状态栏文案
    （`getattr(mw, "_status_label", None)` 后 `.setText(...)`），
    QML 外壳没有 QLabel，用这个薄壳转发到状态栏 —— 免得为一行文案去改所有桥。
    """

    def __init__(self, window: ShellWindow) -> None:
        self._window = window

    def setText(self, text: str) -> None:
        self._window.set_status(text)


class _DailyBackupWorker(QThread):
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
    """外壳自己的桥：导航 / 窗口控制 / 状态栏 / 价格信息，全部面向 `shell/Main.qml`。

    这里的属性都是**外壳的真实状态**（如 `pinned` / `maximized` / `autoUpdate`），
    QML 只读它、点击回传 —— 不让 QML 自己存一份，避免「按钮亮了但外壳没真置顶」。
    """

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
        # `icon` 一律发**文件名**（不是 NAV_TREE 里的语义键），见 `iconFile`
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
        """导航条目配色的 token 名 → 当前主题的实际色值（已做对比度兜底）。

        `NAV_TREE` 里存的是 `"ACCENT_YELLOW"` 这类**名字**，不是色值 —— 那样这份
        常量表就不必依赖 Qt/主题。到这里才解析成颜色，并且**必须过一遍
        `ensure_contrast`**：浅色主题的琥珀 `#ffb300` 对白底只有 1.79:1，
        远低于 WCAG 1.4.11 对图形要求的 3:1，直接画会糊成一片。

        对照底色取 `BG_SURFACE`（侧栏自身底色）。实际渲染用的是它 90% 不透明叠在
        `BG_DARK` 上（`Main.qml` 的 `chromeColor`），与本值只差几个色阶，
        对比度影响 <2%，不值得为它把那个 0.9 再复制一份过来。
        """
        color = getattr(theme, token, None)
        if not isinstance(color, str):
            log.warning("导航配色 token 不存在：%s", token)
            return theme.TEXT_SECONDARY
        return ensure_contrast(color, theme.BG_SURFACE)

    @Property(str, notify=themeChanged)
    def logoSource(self) -> str:
        """侧栏 logo 的 `file://` URL —— 按深/浅主题二选一。

        和 `iconFile` 是同一条约定：**文件系统的事归桥管，QML 不拼路径**。
        侧栏 QML 在 `ui_qml/qml/shell/` 下，`Qt.resolvedUrl("../assets/…")` 会解析到
        `ui_qml/qml/assets/`（不存在），资产实际在 `ui_qml/assets/` —— 拼相对路径会静默空白。

        两张图由 `scripts/make_app_icon.py` 生成（透明底，笔画色分深/浅，品牌红点保留）。
        文件缺失时返回 `""`：`Image` 空 source 只是不画，不报错。
        """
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
        """语义键 → Phosphor **文件名**（唯一来源是 `ui_qml.icons.ICON_MAP`）。

        QML 拼的是 `image://phosphor/<文件名>`，而导航树与图标键给的是**语义键**
        （`search` / `close` / `hangar`…），两者不是一回事：直接把语义键当文件名拼，
        取不到图时 provider 返回空白图，**不报错，图标整片消失** ——
        实测只有 `user` / `gear-six` / `coins` 这类「键恰好等于文件名」的能显示出来。
        """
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

    @Property("QVariantList", notify=syncStateChanged)
    def syncDomains(self) -> list[dict]:
        return list(self._sync_domains_cache)

    @Property(bool, notify=syncStateChanged)
    def syncBusy(self) -> bool:
        return bool(getattr(self._window, "_data_sync_busy", False))

    @Slot()
    def refreshSyncStatus(self) -> None:
        if self._sync_domains_refreshing or getattr(self._window, "_closing", False):
            return
        self._sync_domains_refreshing = True

        import threading

        def _fetch() -> None:
            domains: list[dict] = []
            try:
                from services.data_sync_service import get_sync_status

                domains = get_sync_status()
            except Exception:
                log.debug("异步刷新同步状态失败", exc_info=True)
            finally:
                try:
                    from services.database_manager import get_db

                    get_db().close_thread_connections()
                except Exception:
                    pass

            def _apply() -> None:
                self._sync_domains_refreshing = False
                if getattr(self._window, "_closing", False):
                    return
                self._sync_domains_cache = domains
                self._emit(self.syncStateChanged)

            QTimer.singleShot(0, self, _apply)

        threading.Thread(target=_fetch, daemon=True, name="sync-status-refresh").start()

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
        if getattr(self._window, "_data_sync_busy", False):
            self._window.set_status("数据同步正在进行中，请稍候…")
            return
        self._window._data_sync_busy = True
        self.syncStateChanged.emit()
        self._window.set_status("正在执行统一数据同步…")

        import threading

        from PySide6.QtCore import QTimer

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
                    progress_cb=lambda msg: QTimer.singleShot(0, self, lambda m=msg: self._window.set_status(m)),
                )
                if isinstance(res.get("statuses"), list):
                    statuses = res["statuses"]
                outcomes = res.get("outcomes") or {}
                parts = [f"{k}:{v.get('status')}" for k, v in outcomes.items()]
                done_msg = "统一数据同步完成（" + " · ".join(parts) + "）" if parts else "数据均为最新，无需重复同步"
            except Exception as exc:
                done_msg = f"数据同步失败：{exc}"
            finally:
                try:
                    from services.database_manager import get_db

                    get_db().close_thread_connections()
                except Exception:
                    pass

            def _finish() -> None:
                self._window._data_sync_busy = False
                if statuses is not None:
                    self._sync_domains_cache = statuses
                self._emit(self.syncStateChanged)
                if statuses is None:
                    self.refreshSyncStatus()
                self._window.set_status(done_msg)
                # 若市场监控桥已加载，触发缓存刷新（兼容 _market_pulse_bridge 属性与页面钩子查找）
                mp = getattr(self._window, "_market_pulse_bridge", None)
                if mp is None:
                    for _page in getattr(self._window, "_pages", {}).values():
                        _hooks = getattr(_page, "hooks", None)
                        _cand = getattr(_hooks, "pulse", None) or getattr(_hooks, "_pulse", None)
                        if _cand is not None and hasattr(_cand, "refresh"):
                            mp = _cand
                            break
                if mp is not None and hasattr(mp, "refresh"):
                    try:
                        mp.refresh(True)
                    except Exception:
                        log.debug("数据同步完成后刷新 MarketPulseBridge 失败", exc_info=True)

            QTimer.singleShot(0, self, _finish)

        threading.Thread(target=_job, daemon=True, name="unified-data-sync").start()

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
        """直接落到系统设置的「AI」标签（聊天浮层的齿轮用这个）。

        不再单独开「AI 配置」对话框：AI 的全部配置项都只在系统设置里做。
        """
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
        """关闭主窗口 —— **必须延迟一拍**。

        本槽是从 QML 的 `onClicked` 里调进来的，而关闭会同步拆掉 QML 场景
        （页面 Item + 根对象）。在信号处理器还没返回时就销毁它自己所属的对象，
        Qt 会直接报 CRITICAL：

            Object 0x… destroyed while one of its QML signal handlers is in progress.
            … ShellTitleBar.qml:63: function() { [native code] }

        排到下一个事件循环，处理器先返回，再关。（与「二级菜单弹出延迟一拍」同因。）
        """
        QTimer.singleShot(0, self._window.close)

    @Slot(float, float, float, float, result=bool)
    def beginMove(self, press_x: float, press_y: float, x: float, y: float) -> bool:
        """标题栏拖动：超过系统拖动阈值再起拖；最大化时先还原再跟手。见 `ShellWindow.begin_move`。"""
        return self._window.begin_move(press_x, press_y, x, y)

    @Slot()
    def endMove(self) -> None:
        """标题栏拖动结束（抬起 / 取消 / 新的一次按下）。见 `ShellWindow.end_move`。"""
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
        """外壳状态变了 → 让 QML 重新取一遍（绑定靠这个信号）。

        **退出期直接不发**：那一刻 QML 上下文正在被拆，让场景重算只会在
        `Theme` / `shell` 已经取不到的时候求值，成片抛
        「Cannot read property 'xxx' of null」（实测退出时能刷出两百多行）。
        """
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
    """QML 外壳窗口。对页面的公开接口与 `MainWindow` 一致（鸭子类型，见 `ShellBridge`）。"""

    def __init__(self, hot_reload: bool = False) -> None:
        super().__init__()

        theme.set_geometry_file(window_geometry_file())
        ensure_dirs_exist()

        self.setTitle("EVE 商人助手")
        # 无边框：标题行/边缘缩放全在 QML + nativeEvent 里处理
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
        # 只记本次会话的置顶态，**不持久化**：窗口一律以不置顶启动，只有点了置顶按钮才置顶。
        # 旧配置里的 `window_pin` 键不再读写（残留值就是死数据，不去删用户配置）。
        self._pinned = False
        self._price_timer: QTimer | None = None
        self._price_worker: Any = None
        self._check_worker: Any = None
        self._backup_worker: QThread | None = None
        #: 正在跑的那一轮价格更新：(regions, 完成回调列表)
        self._price_active: tuple[Any, list[Any]] | None = None
        #: 排队等着的下一轮 —— 串行化，避免两处同时写 market.db / 撞 ESI 限流
        self._price_queue: list[tuple[Any, Any]] = []
        #: 购物车控制器（懒建；页面与独立窗口共用同一实例）
        self._trade_cart: Any = None
        self._tray_icon: QSystemTrayIcon | None = None
        self._pages: dict[str, QmlPage] = {}
        self._dirty_pages: set[str] = set()
        self._settings_dialog: Any = None
        self._current_key = ""
        self._status_label = _StatusLabelShim(self)
        self._closing = False

        # ── QML ──
        self._bridge = ShellWindowBridge(self)
        self.rootContext().setContextProperty(CONTEXT_NAME, theme_singleton())
        self.rootContext().setContextProperty("shell", self._bridge)

        # AI 桥做成**全局** context property：悬浮钮（Main.qml）、盘点抽屉（仓库页）、
        # 可开工（工业页）、投资建议（监控页）共用同一个实例，才能共享「当前机库」上下文。
        from ui_qml.bridge.ai_bridge import AiBridge

        self._ai_bridge = AiBridge(self)
        self._ai_bridge.navigateRequested.connect(lambda key, _meta: self.navigate_to(key))
        self.rootContext().setContextProperty("ai", self._ai_bridge)

        # Phosphor 图标：外壳的引擎上注册一次（页面共用同一个引擎，不再是每页一个）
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

        # ── 页面 ──
        # ⚠️ 建页面之前先把 `services.importers` 整包导入完（此刻只有主线程在跑）。
        # 这个包一次导入 10 个子模块，而页面建起来就有 worker 线程开始惰性导入 ——
        # 谁先抢到包锁谁定序，两边顺序相反时撞 `_DeadlockError`（实测「开始计算」
        # 触发价格刷新时偶发：价格没刷上，界面不报错，只留一行 traceback）。
        # 详见 `ui_qml/workers/main_window_workers.py` 顶部同名说明。
        import services.importers  # noqa: F401

        self._register_pages()

        # ── 窗口状态 ──
        self.windowStateChanged.connect(lambda _state: self._bridge.notify_maximized())
        theme.restore_window_geometry(self)
        #: 「最大化前的尺寸」——`showMaximized()` 不改 geometry()，所以这里读到的就是
        #: 还原后该回的尺寸；`QWindow` 没有 `normalGeometry()`（实测），只能自己记。
        self._normal_rect = QRect(self.geometry())
        #: 本次按下是否已交棒给系统拖动循环 —— 详见 `begin_move`
        self._drag_handed_off = False

        # ── 价格 ──
        self._price_age_timer = QTimer(self)
        self._price_age_timer.timeout.connect(self.refresh_price_time)
        self._price_age_timer.start(60 * 1000)
        self._init_price_check()
        if self._auto_update_enabled and self._update_interval_minutes > 0:
            self._start_price_timer()

        # ── 热重载 / 首次启动 / 托盘 ──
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

        QTimer.singleShot(500, self._check_first_run)
        QTimer.singleShot(100, self._init_tray_icon)
        # 每天最多一次的用户数据备份。扔进事件循环而不是在 __init__ 里同步做：
        # `VACUUM INTO` 是阻塞的，别拖首帧（user.db 一般只有几 MB，延迟 1.2s 足够）。
        QTimer.singleShot(1200, self._maybe_daily_backup)

        # 退出时必须**两条路都**等线程收尾：关窗走 closeEvent，而托盘菜单的「退出」
        # 直接调 `QApplication.quit()` —— 它只退出事件循环，**不会关窗**，
        # `closeEvent` 根本不被调用。少了这条，仍在跑的 QThread 会随 QApplication
        # 析构被删，Qt 直接报 `QThread: Destroyed while thread is still running`
        # （本仓反复踩过的硬崩形态）。实测：托盘退出正是走的这条路。
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._stop_running_threads)

        # 默认页 = 导航首项（`NAV_TREE` 的顺序即显示顺序）
        first = NAV_TREE[0][0]
        if first:
            self.navigate_to(first)

    # ══════════════════════════════════════════════════════════
    #  窗口级
    # ══════════════════════════════════════════════════════════

    def _sync_window_color(self) -> None:
        """窗口底色：solid 材质用主题底色，其余设为透明好让 DWM 毛玻璃透出来。

        QML 根节点不画不透明底（见 `shell/Main.qml`），所以这一步决定「透不透」。
        """
        if theme.theme_material() == "solid":
            self.setColor(QColor(theme.BG_DARK))
        else:
            self.setColor(Qt.GlobalColor.transparent)

    def _on_theme_changed(self) -> None:
        """主题切换时同步窗口。**必须容忍「自己已经被销毁」**。

        `closeEvent` 会注销这条监听器，但那条路只覆盖「正常关闭」。**没走 `closeEvent`
        就被销毁**的情况拦不住 —— 测试与截图工具里大量存在（建窗后直接 `deleteLater()`，
        从不 `close()`）。那种情况下监听器还活着、窗口的 C++ 对象已经没了，而下一次
        `apply_theme` 就会在 `setColor` 上撞 `RuntimeError: Internal C++ object already
        deleted`，日志成片刷「主题监听器回调失败」。

        所以这里接住它并**顺手注销**：一条已经没救的监听器，不该每次切主题都重撞一遍。
        用 debug 而不是 warning 记一笔 —— 这是已知且无害的收尾路径，不是需要用户注意的故障。
        """
        try:
            self._sync_window_color()
            self._apply_window_backdrop()
            self._bridge.notify_theme()
        except RuntimeError:
            # 这三个调用里唯一会抛 RuntimeError 的情形就是「底层 C++ 对象已被销毁」，
            # 而 PySide 的包装器还活着（弱引用因此尚未失效，剪除逻辑够不到它）。
            log.debug("窗口已销毁，注销主题监听器")
            theme.remove_theme_listener(self._on_theme_changed)

    def showEvent(self, event: Any) -> None:
        super().showEvent(event)  # type: ignore[arg-type]
        self._apply_window_backdrop()
        if self._pinned:
            self._apply_pin(True)

    def _apply_window_backdrop(self) -> None:
        """恢复原生缩放/吸附样式 + 应用 DWM 毛玻璃/暗色（失败自动降级）。"""
        try:
            hwnd = int(self.winId())
            from ui_qml.dwm import apply_dwm_backdrop, enable_native_resize

            enable_native_resize(hwnd)
            spec = theme.current_theme_spec()
            dark = bool(spec and spec["mode"] == "dark")
            apply_dwm_backdrop(hwnd, theme.theme_material(), dark)
        except Exception:
            log.exception("应用 DWM 毛玻璃失败（降级 solid）")

    def nativeEvent(self, eventType: Any, message: Any) -> Any:
        """Windows 无边框窗口消息：逐行照搬 `MainWindow.nativeEvent`（行为不能变）。"""
        if sys.platform == "win32":
            try:
                import ctypes
                import ctypes.wintypes

                msg = ctypes.wintypes.MSG.from_address(int(message))
                WM_NCCALCSIZE, WM_NCHITTEST, WM_NCACTIVATE, WM_GETMINMAXINFO = 0x0083, 0x0084, 0x0086, 0x0024
                if msg.message == WM_NCCALCSIZE:
                    return True, 0  # 隐藏原生非客户区（保持无边框外观）
                if msg.message == WM_NCACTIVATE:
                    return True, 1  # 阻止激活/失活时绘制原生边框
                if msg.message == WM_NCHITTEST:
                    return True, self._nchittest(msg.lParam)
                if msg.message == WM_GETMINMAXINFO:
                    return True, self._minmax_info(msg.lParam)
            except Exception:
                log.exception("nativeEvent 处理失败")
        return super().nativeEvent(eventType, message)

    def _minmax_info(self, lParam: int) -> int:
        """`WM_GETMINMAXINFO`：把最大化尺寸/位置钳制到**本窗口所在显示器**的工作区。

        ⚠️ 原先用 `SystemParametersInfoW(SPI_GETWORKAREA)` —— 那是**主显示器**的工作区，
        于是副屏上点最大化会把窗口整块搬到主屏去（用户看到的「最大化后尺寸/位置不对」）。
        换成 `MonitorFromWindow(MONITOR_DEFAULTTONEAREST)` 拿当前显示器。
        """
        import ctypes
        import ctypes.wintypes

        MONITOR_DEFAULTTONEAREST = 2

        class MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.wintypes.DWORD),
                ("rcMonitor", ctypes.wintypes.RECT),
                ("rcWork", ctypes.wintypes.RECT),
                ("dwFlags", ctypes.wintypes.DWORD),
            ]

        user32 = ctypes.windll.user32
        monitor = user32.MonitorFromWindow(int(self.winId()), MONITOR_DEFAULTTONEAREST)
        mon_info = MONITORINFO()
        mon_info.cbSize = ctypes.sizeof(MONITORINFO)
        if not monitor or not user32.GetMonitorInfoW(monitor, ctypes.byref(mon_info)):
            return 0
        work = mon_info.rcWork

        class MINMAXINFO(ctypes.Structure):
            _fields_ = [
                ("ptReserved", ctypes.wintypes.POINT),
                ("ptMaxSize", ctypes.wintypes.POINT),
                ("ptMaxPosition", ctypes.wintypes.POINT),
                ("ptMinTrackSize", ctypes.wintypes.POINT),
                ("ptMaxTrackSize", ctypes.wintypes.POINT),
            ]

        info = MINMAXINFO.from_address(int(lParam))
        info.ptMaxSize.x = work.right - work.left
        info.ptMaxSize.y = work.bottom - work.top
        info.ptMaxPosition.x = work.left
        info.ptMaxPosition.y = work.top
        return 0

    @staticmethod
    def _resize_border_width() -> int:
        """边缘缩放的命中带宽 —— **必须**取系统的，不能写死。

        原先写死 `6`：本机 `SM_CXSIZEFRAME(5) + SM_CXPADDEDBORDER(6) = 11`，也就是只有
        标准带宽的一半略多。用户按系统习惯去拖边框，得精准落在 6px 以内才生效 ——
        感受就是「窗口边缘拖不动、改不了大小」。
        """
        if sys.platform != "win32":
            return 6
        try:
            import ctypes

            user32 = ctypes.windll.user32
            SM_CXSIZEFRAME, SM_CXPADDEDBORDER = 32, 92
            frame = int(user32.GetSystemMetrics(SM_CXSIZEFRAME))
            padded = int(user32.GetSystemMetrics(SM_CXPADDEDBORDER))
            return max(6, frame + padded)
        except Exception:
            return 6

    def _nchittest(self, lParam: int) -> int:
        """WM_NCHITTEST 命中码：边缘缩放；标题栏一律 HTCLIENT 交给 QML 拖动。

        与原实现同因：拖动统一走 `startSystemMove`（一次性 SC_MOVE），
        逐帧重判命中码会让拖动抖动。
        """
        HTCLIENT = 1
        HTLEFT, HTRIGHT, HTTOP = 10, 11, 12
        HTTOPLEFT, HTTOPRIGHT = 13, 14
        HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = 15, 16, 17

        if self.windowState() in (Qt.WindowState.WindowMaximized, Qt.WindowState.WindowFullScreen):
            return HTCLIENT
        from PySide6.QtGui import QCursor

        pt = self.mapFromGlobal(QCursor.pos())
        margin = self._resize_border_width()
        w, h = self.width(), self.height()
        if pt.y() <= margin:
            if pt.x() <= margin:
                return HTTOPLEFT
            if pt.x() >= w - margin:
                return HTTOPRIGHT
            return HTTOP
        if pt.y() >= h - margin:
            if pt.x() <= margin:
                return HTBOTTOMLEFT
            if pt.x() >= w - margin:
                return HTBOTTOMRIGHT
            return HTBOTTOM
        if pt.x() <= margin:
            return HTLEFT
        if pt.x() >= w - margin:
            return HTRIGHT
        return HTCLIENT

    def closeEvent(self, event: Any) -> None:
        from core import hot_reload as _hr
        from core.qt_noise import begin_shutdown

        begin_shutdown()
        _hr.clear_trigger()
        self._closing = True
        # ⚠️ 顺序：`_stop_running_threads()` **必须在前**。它靠遍历 `self._pages` 找页面控制器
        # 的关机钩子（工业页那两个工具窗的 QML 场景就挂在那个钩子里拆），而 `_teardown_qml()`
        # 会把 `_pages.clear()` 掉 —— 顺序反了钩子就是**静默空转**：采购窗/产线小助手的
        # `QQmlEngine` 与 QML 树活到解释器收尾，`Theme` 单例一被回收，场景里的绑定重算就
        # 成片对着 null 求值（实测 183 行 `Cannot read property 'xxx' of null`，全出自
        # `ProcurementWindow.qml` 及其组件）。
        self._stop_running_threads()
        self._teardown_qml()  # 拆场景（含 `_pages.clear()`），见该方法说明
        theme.remove_theme_listener(self._on_theme_changed)
        theme.save_window_geometry(self)
        for w in QApplication.topLevelWidgets():
            if w is not self and w.isVisible():
                w.close()
        # 工业那两个工具窗（产线小助手 / 采购）在批次 7.4 之后是 **QWindow**，
        # 而 `topLevelWidgets()` **不含 QWindow**（实测）—— 少了这一段，关主窗后
        # 它们仍然可见，`quitOnLastWindowClosed` 永不触发，表现为「点了关闭但进程不退」。
        for win in QGuiApplication.topLevelWindows():
            if win is not self and win.isVisible():
                win.close()
        if self._tray_icon:
            self._tray_icon.hide()
        super().closeEvent(event)  # type: ignore[arg-type]

    def _teardown_qml(self) -> None:
        """先把 QML 场景拆干净，再让引擎/窗口析构。

        顺序很要紧：反过来（引擎先走、场景还在）时，任何一次绑定重算都会撞上
        已经被拆掉的上下文，抛 `Cannot read property 'xxx' of null`。
        页面 Item 与根对象都在引擎**还活着**的时候显式删掉，绑定就不会有机会
        对着死上下文求值。

        与 `closeEvent` 一样不做幂等保护：重复调用时 `setSource(QUrl())` 是空操作。
        """
        dlg, self._settings_dialog = getattr(self, "_settings_dialog", None), None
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
            self.setSource(QUrl())  # 丢掉根对象（QQuickView 的公开做法）

    def _stop_running_threads(self) -> None:
        """等所有后台线程退出（可重入：closeEvent 与 aboutToQuit 都会调）。

        页面内的 QThread 在**仍运行时被销毁**，Qt 会直接报
        `QThread: Destroyed while thread is still running` —— 那是硬崩前的最后一次警告，
        所以两条退出路径都要走到这里。
        """
        from PySide6.QtCore import QThread

        from core.qt_noise import begin_shutdown
        from ui_qml.workers.lifecycle import drop_worker

        # 托盘「退出」走 app.quit()，不经过 closeEvent —— 这里补上同一个标记
        begin_shutdown()
        # 页面控制器里那些**不是外壳子对象**的线程要单独关：工业页的 worker 挂在
        # `IndustryPage` 之下，而它没有 QObject 父（`main_window` 是位置参数、不是 parent），
        # 所以下面那句 `findChildren(QThread)` 根本找不到它们 —— 漏掉的后果是
        # 「QThread 运行中被析构 → Qt 直接 abort()」，静默死进程且不留日志。
        for page in getattr(self, "_pages", {}).values():
            shutdown = getattr(page.hooks, "shutdown", None)
            if callable(shutdown):
                try:
                    shutdown()
                except Exception:
                    log.exception("页面关机钩子失败")
        # 购物车窗口不在 `_pages` 里（它是外壳持有的独立窗口），上面的循环扫不到它 ——
        # 漏掉的后果是关主窗后它仍可见，且退出时主题单例已拆、绑定重算刷告警。
        ai_bridge = getattr(self, "_ai_bridge", None)
        if ai_bridge is not None and callable(getattr(ai_bridge, "shutdown", None)):
            try:
                ai_bridge.shutdown()
            except Exception:
                log.exception("AI 桥关机钩子失败")
        mp_bridge = getattr(self, "_market_pulse_bridge", None)
        if mp_bridge is not None and callable(getattr(mp_bridge, "shutdown", None)):
            try:
                mp_bridge.shutdown()
            except Exception:
                log.exception("市场大盘桥关机钩子失败")
        cart, self._trade_cart = self._trade_cart, None
        if cart is not None:
            try:
                cart.dispose()
            except Exception:
                log.exception("购物车窗口关闭失败")
        # 线程收尾走 `lifecycle.drop_worker`，**不要**内联写 `requestInterruption()+wait()`。
        #
        # 内联写法漏掉的是「摘出」这一步：`wait(3000)` 超时后什么也不做，worker 仍是本窗的
        # 子对象 —— 紧接着 `super().closeEvent()` 拆窗，子线程被**连带析构**。Qt 对「运行中的
        # QThread 被析构」的处理是直接 `abort()`：实测进程以 `0xC0000409` 退出、连一行
        # Python traceback 都不留（复现法：造一个不响应中断的 QThread 挂到外壳下，关窗即可；
        # 护栏见 `tests/test_qml_shell.py::test_shutdown_detaches_uninterruptible_worker`）。
        # 与日志里那对告警是同一件事：
        #     QObject::killTimer: Timers cannot be stopped from another thread
        #     QThread: Destroyed while thread '' is still running
        # 前两行是先兆（Qt 已在另一个线程上拆事件分发器），最后一行是临终通告。
        #
        # `drop_worker` 超时后调 `_detach()`：`setParent(None)` 摘出对话树 + 挂进模块级
        # 强引用集合保活，等它自己 `finished` 再放掉。这样窗口怎么拆都不会碰到它。
        #
        # 为什么不能只靠 `requestInterruption()`：`PriceUpdateWorker.run` 跑的是
        # `getprices.run_price_update()`（实测一次拉 809 页订单簿），中途**不查**中断标志 ——
        # 中断请求对它无效，只能等或摘出去。
        for worker in self.findChildren(QThread):
            drop_worker(worker, wait_ms=3000)

    # ══════════════════════════════════════════════════════════
    #  外壳公开 API（页面的桥按鸭子类型调，与 MainWindow 同形）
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
        # 告诉 AI 用户现在在哪一页：它据此把回答落到这一页的数据上（不用用户口述）
        notify = getattr(getattr(self, "_ai_bridge", None), "setPageContext", None)
        if callable(notify):
            notify(key, str(getattr(page, "title", "") or key))
        for pkey, other in self._pages.items():
            other.item.setVisible(pkey == key)
            set_active = getattr(other.hooks, "set_active", None)
            if callable(set_active):
                set_active(pkey == key)
        hooks = page.hooks
        target = getattr(hooks, _HOOK_STATUS, None)
        if callable(target):
            target()
        if key in self._dirty_pages:
            self._dirty_pages.discard(key)
            self._refresh_single_page(key, page)
        # 「页面被切到前台」的同步。放在状态栏之后：钩子实现里可能改状态文案，
        # 让状态栏先落地再让页面同步。
        shown = getattr(hooks, _HOOK_SHOWN, None)
        if callable(shown):
            shown()
        # AI 页内面板（仓库页盘点 / 工业页可开工 / 监控页投资建议）的数据来自全局 AI 桥，
        # 桥不监听切页，所以由这里推一次；它只读本机库、不调模型，重复调用不会花 token。
        self._refresh_ai_panels()
        if key == "watchlist":
            trigger = getattr(hooks, "trigger_price_check", None)
            if callable(trigger):
                trigger()
        self._bridge.notify_nav()
        return True

    def _refresh_ai_panels(self) -> None:
        """让全局 AI 桥按当前机库重算页内面板（幂等；没有 AI 桥时静默跳过）。

        抽屉关闭时只标记 dirty，待抽屉打开再刷新。
        """
        bridge = getattr(self, "_ai_bridge", None)
        if bridge is None:
            return
        if not getattr(bridge, "chatOpened", False):
            mark_dirty = getattr(bridge, "mark_dirty", None)
            if callable(mark_dirty):
                try:
                    mark_dirty()
                except Exception:
                    log.debug("标记 AI 面板 dirty 失败", exc_info=True)
            return
        refresh = getattr(bridge, "refresh", None)
        if not callable(refresh):
            return
        try:
            refresh(False)
        except Exception:  # 吞的是「AI 面板重算失败」：它不该拖垮切页，界面另有状态文案兜底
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
            pulse = getattr(page.hooks, "_pulse", None)
            ask_sig = getattr(pulse, "aiAskRequested", None)
            ai_bridge = getattr(self, "_ai_bridge", None)
            if (
                ask_sig is not None
                and callable(getattr(ask_sig, "connect", None))
                and ai_bridge is not None
                and callable(getattr(ai_bridge, "askWithContext", None))
            ):
                ask_sig.connect(ai_bridge.askWithContext)
        return page

    def _register_pages(self) -> None:
        register_migrated_pages()
        engine = self.engine()
        if engine is None:
            raise RuntimeError("外壳没有 QQmlEngine，无法建页面")
        # 启动期只预建首屏默认页，其余页面在首次 navigate_to 时由 _ensure_page 懒加载。
        landing_key = NAV_TREE[0][0] if NAV_TREE else ""
        if landing_key:
            self._ensure_page(landing_key)
        self._resize_pages()
        log.info("QML 外壳已预载 %d/%d 个页面（其余按需懒加载）", len(self._pages), len(NAV_TREE))

    def _resize_pages(self) -> None:
        """页面尺寸跟随内容区（Item 之间的尺寸同步得显式做，QML 里写锚点也行，
        但页面是 Python 造的，拿不到那段 QML，所以在这里连信号）。"""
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
            save = getattr(page.hooks, "save_state", None)
            if callable(save):
                try:
                    pages[key] = save()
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
            restore = getattr(page.hooks, "restore_state", None) if page else None
            if callable(restore):
                try:
                    restore(pdata)
                except Exception:
                    log.exception("恢复页面状态失败: %s", pkey)

    # ══════════════════════════════════════════════════════════
    #  价格
    # ══════════════════════════════════════════════════════════

    def _clear_worker_ref(self, attr: str, worker: QThread) -> None:
        if getattr(self, attr, None) is worker:
            setattr(self, attr, None)

    def _init_price_check(self) -> None:
        from ui_qml.workers.main_window_workers import PriceCheckWorker

        worker = PriceCheckWorker(self._update_interval_minutes, self)
        self._check_worker = worker
        worker.result.connect(self._on_price_check_done)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(lambda w=worker: self._clear_worker_ref("_check_worker", w))
        worker.start()

    def _on_price_check_done(self, needs_update: bool, status_text: str) -> None:
        self.set_status(status_text)
        self._refresh_price_age()
        if not needs_update:
            return
        if self._auto_update_enabled:
            self.set_status("正在自动更新价格...")
            QTimer.singleShot(1000, self.trigger_price_update)
        else:
            self.set_status("价格数据需要更新（自动更新已关闭）")

    def trigger_price_update(self) -> None:
        regions = None if set(self._update_regions) == set(TRADE_HUBS) else self._update_regions
        if regions is not None and not regions:
            self.set_status("请先在区域菜单勾选至少一个贸易中心")
            return
        self.request_price_update(regions)

    def request_price_update(self, regions: list[str] | None, on_done: Any = None) -> None:
        """请求更新指定区域的价格，跑完调 `on_done(regions, message)`。

        `regions=None` 表示全部贸易中心（与主工具栏的「更新价格」同义）。

        **已有更新在跑时排队，不并发、也不挂信号**：挂信号等到的完成事件可能属于
        另一组区域（那组里没有本次要的中心），回调会拿到旧价还以为刷新过了。

        回调在主线程执行（worker 的 parent 是本窗口，跨线程连接自动是 Queued），
        所以回调里可以放心碰模型与 QML。
        """
        if self._price_worker is not None and self._price_worker.isRunning():
            self._price_queue.append((regions, on_done))
            self.set_status("价格更新已在运行中，本次已排队")
            return
        self._start_price_update(regions, on_done)

    def _start_price_update(self, regions: list[str] | None, on_done: Any) -> None:
        self.set_status(f"正在更新 {', '.join(regions)}..." if regions else "正在从 ESI 获取市场价格...")
        self.show_progress(self._status_text, 0)

        from ui_qml.workers.main_window_workers import PriceUpdateWorker

        self._price_active = (regions, [on_done] if on_done is not None else [])
        worker = PriceUpdateWorker(regions, self)
        self._price_worker = worker
        worker.finished_signal.connect(self._on_price_update_done)
        worker.progress.connect(self._on_price_update_progress)
        worker.finished.connect(worker.deleteLater)
        worker.finished.connect(lambda w=worker: self._clear_worker_ref("_price_worker", w))
        worker.start()

    def _on_price_update_progress(self, value: int, maximum: int, message: str) -> None:
        """价格更新中途的进度 → 状态栏（不确定态 → 确定态）。

        `_start_price_update` 先 `show_progress(text, 0)`（转圈）；第一次收到进度就带
        最大值重设一次，之后只推进数值。收尾仍走 `_on_price_update_done` 的
        `hide_progress`，这里不碰完成路径。
        """
        self.show_progress(message, maximum)
        self.update_progress(value)

    def _on_price_update_done(self, success: bool, message: str) -> None:
        self.hide_progress("价格更新完成" if success else f"价格更新失败: {message}")
        active, self._price_active = self._price_active, None
        self._fire_price_callbacks(active, message)
        self._drain_price_queue()
        if not success:
            return
        try:
            from services.scoring_service import invalidate_cache

            invalidate_cache()
            get_container().scoring_service().invalidate_cache()
        except Exception:
            log.exception("价格更新后清缓存失败")
        self._refresh_price_age()
        self._refresh_pages_after_price_update()
        get_event_bus().publish(EVENT_PRICES_UPDATED, {"message": message})
        self._check_and_notify_price_changes()

    def _refresh_single_page(self, key: str, page: QmlPage) -> None:
        hooks = getattr(page, "hooks", None)
        if hooks is None:
            return
        if key == "query":
            detail = getattr(hooks, "detail", None)
            reload_detail = getattr(detail, "reload", None) if detail is not None else None
            if callable(reload_detail):
                reload_detail()
            dashboard = getattr(hooks, "dashboard", None)
            refresh_dash = getattr(dashboard, "refresh", None) if dashboard is not None else None
            if callable(refresh_dash):
                refresh_dash()
            return
        if key == "watchlist":
            refresh_watch = getattr(hooks, "refresh", None)
            if callable(refresh_watch):
                refresh_watch()
            pulse = getattr(hooks, "_pulse", None)
            refresh_pulse = getattr(pulse, "refresh", None) if pulse is not None else None
            if callable(refresh_pulse):
                refresh_pulse(force=True)
            return
        if key == "industry":
            refresh_industry = getattr(hooks, _HOOK_REFRESH, None)
            if callable(refresh_industry):
                refresh_industry()
            return
        if key in ("estimate", "trade", "storage"):
            for attr in ("recalculate", "refreshAll", "refresh"):
                fn = getattr(hooks, attr, None)
                if callable(fn):
                    fn()
                    break

    def _refresh_pages_after_price_update(self) -> None:
        # 仅立即刷新当前可见页；其余已实例化页面记入 _dirty_pages，切过去时再刷。
        # AiBridge 已订阅 EVENT_PRICES_UPDATED，无需在此处重复手动调用 ai_bridge.refresh()。
        current_key = getattr(self, "_current_key", "")
        for key, page in getattr(self, "_pages", {}).items():
            if key == current_key:
                self._dirty_pages.discard(key)
                self._refresh_single_page(key, page)
            else:
                self._dirty_pages.add(key)

    @staticmethod
    def _fire_price_callbacks(active: Any, message: str) -> None:
        """回调逐个隔离：一个炸了不该拖住队列里其余的。"""
        if not active:
            return
        regions, callbacks = active
        for cb in callbacks:
            try:
                cb(regions, message)
            except Exception:
                log.exception("价格更新完成回调失败")

    def _drain_price_queue(self) -> None:
        """起下一轮排队的更新。

        不检查 `isRunning()`：`finished_signal` 是在 `run()` **内部**发的，排队连接下
        这个槽执行时线程可能还没完全退栈 —— 照 `isRunning` 判断会把队首又塞回去，
        排队的更新永远起不来。上一轮此时已跑完 `run_price_update`，不会再有写库动作。
        """
        if not self._price_queue:
            return
        regions, on_done = self._price_queue.pop(0)
        self._start_price_update(regions, on_done)

    def trade_cart(self) -> Any:
        """购物车控制器（懒建单例）—— 贸易页与购物车窗口共用同一份。"""
        if self._trade_cart is None:
            from ui_qml.views.trade_cart_window import TradeCartController

            self._trade_cart = TradeCartController(self)
        return self._trade_cart

    def _check_and_notify_price_changes(self) -> None:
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
            self.set_status(f"🔔 {msg}")
            if self._tray_icon is not None and self._tray_icon.isVisible():
                self._tray_icon.showMessage(
                    "EVE 商人助手 - 价格变化",
                    details or msg,
                    QSystemTrayIcon.MessageIcon.Information,
                    5000,
                )
        except Exception as ex:
            self.set_status(f"价格变化检测失败: {ex}")

    def refresh_price_time(self) -> None:
        self._refresh_price_age()

    def _set_price_age(self, text: str, color: str) -> None:
        self._price_age_text = text
        self._price_age_color = QColor(color)
        self._bridge.notify_price_age()

    def _refresh_price_age(self) -> None:
        try:
            latest = get_container().market_repo.get_latest_fetch_time()
            if not latest:
                self._set_price_age("价格: 暂无数据", theme.TEXT_SECONDARY)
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
                self._set_price_age(f"价格: {diff_min} 分钟前 ({bj_str})", color)
            except Exception:
                self._set_price_age("价格: 解析异常", theme.TEXT_SECONDARY)
        except Exception:
            self._set_price_age("价格: 数据库未就绪", theme.TEXT_SECONDARY)

    # ── 自动更新 / 区域 ────────────────────────────────────────

    def auto_update_text(self) -> str:
        if self._auto_update_enabled and self._update_interval_minutes > 0:
            return f"每 {self._update_interval_minutes} 分钟"
        return "自动更新: 关"

    def region_text(self) -> str:
        regions = self._update_regions
        if set(regions) == set(TRADE_HUBS):
            return "区域: 全部"
        if not regions:
            return "区域: 无"
        if len(regions) <= 2:
            return f"区域: {', '.join(regions)}"
        return f"区域: {', '.join(regions[:2])} +{len(regions) - 2}"

    def set_update_region(self, name: str, checked: bool) -> None:
        if name not in TRADE_HUBS:
            return
        if checked and name not in self._update_regions:
            self._update_regions.append(name)
        elif not checked and name in self._update_regions:
            self._update_regions.remove(name)
        self._save_settings()
        self._bridge.notify_region()

    def set_auto_update(self, enabled: bool) -> None:
        self._auto_update_enabled = bool(enabled)
        self._save_settings()
        if enabled and self._update_interval_minutes > 0:
            self._start_price_timer()
            self.set_status(f"已开启自动更新（每 {self._update_interval_minutes} 分钟）")
        else:
            self._stop_price_timer()
            self.set_status("已关闭自动更新")
        self._bridge.notify_auto_update()

    def _start_price_timer(self) -> None:
        self._stop_price_timer()
        if self._update_interval_minutes <= 0:
            return
        self._price_timer = QTimer(self)
        self._price_timer.timeout.connect(self._init_price_check)
        self._price_timer.start(self._update_interval_minutes * 60 * 1000)

    def _stop_price_timer(self) -> None:
        if self._price_timer is not None:
            self._price_timer.stop()
            self._price_timer.deleteLater()
            self._price_timer = None

    # ── 设置读写（与 Widgets 版同一套键，来回切外壳不会丢设置）──

    def _load_interval(self) -> int:
        from services.user_settings import load_settings

        try:
            return max(0, min(1440, int(load_settings().get("update_interval", 30))))
        except (TypeError, ValueError):
            return 30

    def _load_auto_update(self) -> bool:
        from services.user_settings import load_settings

        return bool(load_settings().get("auto_update_enabled", True))

    def _load_update_regions(self) -> list[str]:
        from services.user_settings import load_settings

        regions = load_settings().get("update_regions", [])
        if isinstance(regions, list):
            valid = [r for r in regions if r in TRADE_HUBS]
            if valid:
                return valid
        return ["Jita"]

    # ── 标题栏拖动（最大化即还原并跟手）───────────────────────

    def moveEvent(self, event: Any) -> None:
        """记录「最大化前的尺寸」—— 只有常规态才记（详见 `_normal_rect`）。"""
        super().moveEvent(event)  # type: ignore[arg-type]
        self._remember_normal_rect()

    def resizeEvent(self, event: Any) -> None:
        """同上。`QWindow` 没有 `normalGeometry()`，这个字段就是我们的「normal」。"""
        super().resizeEvent(event)  # type: ignore[arg-type]
        self._remember_normal_rect()

    def _remember_normal_rect(self) -> None:
        """常规态下把当前几何存成「最大化前的尺寸」。

        必须**持续**记录而不是构造时记一次：用户先调整窗口大小、再最大化、再拖标题栏时，
        要还原到「最大化前那一刻的尺寸」，不是启动时的尺寸。
        最大化/最小化/全屏期间不记 —— 那些状态下的 `geometry()` 是屏幕尺寸，记进去
        会让下次还原直接铺满屏幕。
        """
        if self.windowState() != Qt.WindowState.WindowNoState:
            return
        if self.geometry().isValid():
            self._normal_rect = QRect(self.geometry())

    def begin_move(self, press_x: float, press_y: float, x: float, y: float) -> bool:
        """标题栏拖动：越过阈值才起拖；最大化时先还原再跟手。

        为什么不在按下时直接 `startSystemMove()`：那样最大化窗口会被整体拖走。原生标题
        栏的「拖动即还原成最大化前的尺寸、并把窗口压到光标下」是**系统拖动循环**
        （`WM_NCLBUTTONDOWN` + `HTCAPTION`）的附带行为；`startSystemMove` 内部只走
        `SC_MOVE`，**不带还原**，所以这一步得自己补。

        坐标是窗口内坐标；阈值取系统 `SM_CXDRAG/SM_CYDRAG` —— 单纯单击（未越阈值）
        不会还原，与 Windows 判定「点击 vs 拖动」的标准一致。

        Returns:
            是否已交棒给系统拖动循环（True 时 QML 侧不必再处理后续移动事件）。
        """
        threshold = _drag_threshold()
        if abs(x - press_x) < threshold and abs(y - press_y) < threshold:
            return False
        # 同一次按下只起拖一次。`startSystemMove()` 内部先 `ReleaseCapture()` 再投递
        # `WM_SYSCOMMAND/SC_DRAGMOVE`：系统拖动循环已经跑起来之后再调一次，那次
        # `ReleaseCapture()` 会把正在进行的循环掐断（窗口刚跟手就停，看起来像拖不动）。
        # QML 侧每次移动都会调进来，所以守卫必须落在这里。
        if self._drag_handed_off:
            return True
        self._drag_handed_off = True
        if self.windowState() == Qt.WindowState.WindowMaximized:
            ratio = (x / self.width()) if self.width() else 0.5
            self._restore_before_move(ratio)
        self._start_native_drag()
        return True

    def _start_native_drag(self) -> None:
        """把这段拖动交棒给**Windows 原生标题栏拖动循环**。

        为什么不用 `QWindow.startSystemMove()`（用户报的「拖到屏幕边缘不吸附」就是它）：
        Qt 在 Windows 上投的是 `WM_SYSCOMMAND / SC_MOVE` —— 那条路**没有 Aero Snap**，
        贴边吸附、拖到顶部最大化、拖动时跟随的半透明预览全都不会出现。

        原生标题栏拖动是 `ReleaseCapture()` + `WM_NCLBUTTONDOWN(HTCAPTION)`：系统把整段
        拖动当作「拖标题栏」处理，上面那套行为**全部跟着回来**，而且与真实标题栏的观感一致。

        非 Windows 退回 Qt 的实现（那边 `startSystemMove` 本来就是对的）。
        """
        if sys.platform != "win32":
            self.startSystemMove()
            return
        import ctypes

        HTCAPTION, WM_NCLBUTTONDOWN = 2, 0x00A1
        user32 = ctypes.windll.user32
        user32.ReleaseCapture()
        # PostMessage（不是 Send）：拖动循环会阻塞到鼠标抬起，Send 会把当前这次
        # QML 移动事件的处理器一并卡在里面。
        user32.PostMessageW(int(self.winId()), WM_NCLBUTTONDOWN, HTCAPTION, 0)

    def end_move(self) -> None:
        """本次按下结束（抬起 / 取消 / 新的一次按下）—— 复位交棒标记。

        不复位的话，同一次拖动结束后再按标题栏就永远起不了拖了。
        """
        self._drag_handed_off = False

    def _restore_before_move(self, ratio: float) -> None:
        """还原为最大化前的尺寸，并把窗口摆到光标下（照 Windows 标题栏拖动的做法）。

        `QWindow` 没有 `normalGeometry()`（实测，那是 `QWidget` 的），所以「最大化前的
        尺寸」只能自己记：构造时读一次持久化几何 —— `showMaximized()` 不改 `geometry()`，
        因此那里记下的就是该还原到的尺寸。

        ratio: 光标在最大化窗口内的横向比例（0~1），用来决定还原后光标停在窗口的哪一处，
        这样拖动跟手时窗口不会「跳」到光标右边。
        """
        from PySide6.QtGui import QCursor

        rect = self._normal_rect
        width = max(int(rect.width()), self.minimumWidth())
        height = max(int(rect.height()), self.minimumHeight())
        self.showNormal()
        self.resize(width, height)
        cur = QCursor.pos()
        left = cur.x() - int(width * min(max(ratio, 0.0), 1.0))
        # 纵向让光标落在标题行上（标题行高 32，取其中点附近），与原生观感一致
        top = cur.y() - 16
        # 夹进「光标所在屏幕（取不到则主屏）」的可用区域 —— 只夹位置，**不动尺寸**：
        # 尺寸是最大化前的既定值，这里改它会违背「还原到最大化前的大小」这条语义。
        # 负坐标是合法的（左侧副屏就在 x<0），所以判据是屏幕矩形而不是 `x >= 0`。
        screen = QGuiApplication.screenAt(cur) or QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            left = max(avail.left(), min(left, avail.right() - width + 1))
            top = max(avail.top(), min(top, avail.bottom() - height + 1))
        self.setPosition(left, top)

    def _save_settings(self) -> None:
        from services.user_settings import save_settings

        try:
            save_settings(
                {
                    "update_interval": self._update_interval_minutes,
                    "auto_update_enabled": self._auto_update_enabled,
                    "update_regions": list(self._update_regions),
                }
            )
        except Exception as e:
            self.set_status(f"保存设置失败: {e}")

    # ── 置顶 ──────────────────────────────────────────────────

    def is_pinned(self) -> bool:
        return self._pinned

    def set_pinned(self, pinned: bool) -> None:
        """只改本次会话状态 —— 不落盘，窗口一律以不置顶启动（见 `_pinned` 的初始化注释）。"""
        self._pinned = bool(pinned)
        self._apply_pin(self._pinned)
        self._bridge.notify_pinned()

    def _apply_pin(self, checked: bool) -> None:
        from ui_qml.pin_utils import apply_window_pin

        try:
            apply_window_pin(self, checked)
        except Exception:
            log.exception("应用窗口置顶失败")
        self._apply_window_backdrop()

    # ══════════════════════════════════════════════════════════
    #  设置对话框 / 首次启动 / 托盘 / 热重载
    # ══════════════════════════════════════════════════════════

    def show_char_settings(self) -> None:
        from ui_qml.bridge.char_settings_bridge import CharSettingsQmlDialog

        dlg = CharSettingsQmlDialog(self)
        dlg.accepted.connect(self._on_char_settings_accepted)
        dlg.exec()

    def _on_char_settings_accepted(self) -> None:
        """人物配置保存后发射领域事件并联动刷新当前页与工业/估价/AI 状态。"""
        get_event_bus().publish(EVENT_CHAR_CONFIG_CHANGED, {})
        refreshed_hooks: set[int] = set()
        pages = getattr(self, "_pages", {})
        current_key = getattr(self, "_current_key", "")

        def _refresh_page(key: str) -> None:
            page = pages.get(key)
            hooks = getattr(page, "hooks", None) if page is not None else None
            if hooks is None or id(hooks) in refreshed_hooks:
                return
            refreshed_hooks.add(id(hooks))
            for attr in ("on_shown", _HOOK_REFRESH, "refresh", _HOOK_STATUS):
                fn = getattr(hooks, attr, None)
                if callable(fn):
                    fn()
            char_changed = getattr(hooks, "characterChanged", None)
            emit_fn = getattr(char_changed, "emit", None) if char_changed is not None else None
            if callable(emit_fn):
                emit_fn()

        if current_key:
            _refresh_page(current_key)
        _refresh_page("industry")
        _refresh_page("estimate")

        ai_bridge = getattr(self, "_ai_bridge", None)
        if ai_bridge is not None:
            refresh_ai = getattr(ai_bridge, "refresh", None)
            if callable(refresh_ai):
                refresh_ai()

    def show_sys_settings(self, initial_tab: int = 0) -> None:
        from ui_qml.bridge.settings_bridge import SettingsQmlDialog

        dlg = getattr(self, "_settings_dialog", None)
        if dlg is None:
            dlg = SettingsQmlDialog(self, self, initial_tab=initial_tab)
            self._settings_dialog = dlg
        else:
            if callable(getattr(dlg, "prepare_show", None)):
                dlg.prepare_show(initial_tab)
            else:
                sb = getattr(dlg, "_settings_bridge", None)
                if sb is not None:
                    if callable(getattr(sb, "selectTab", None)):
                        sb.selectTab(initial_tab)
                    elif callable(getattr(sb, "select_tab", None)):
                        sb.select_tab(initial_tab)
                    elif hasattr(sb, "currentTab"):
                        try:
                            sb.currentTab = initial_tab
                        except Exception:
                            pass
                    if callable(getattr(sb, "reload_state", None)):
                        sb.reload_state()
        dlg.exec()

    def show_hangar_settings(self) -> None:
        from ui_qml.bridge.hangar_settings_bridge import HangarSettingsQmlDialog

        HangarSettingsQmlDialog(self).exec()
        # 机库增/删/改只落在 DB 里，**不发任何信号** —— 把机库列表缓存在内存里的页面
        # 各自重取一次。原先只刷工业页，漏了仓库管理页：它的机库下拉是构造时算好的，
        # 于是「新建的机库在仓库管理里看不见」（用户 2026-10-06 报，而用户未必是从
        # 那个页面进的设置，所以不能只靠 storage 页自己的 `on_shown`）。
        page = self._pages.get("industry")
        load_plans = getattr(page.hooks, "load_plans", None) if page else None
        if callable(load_plans):
            load_plans()
        storage = self._pages.get("storage")
        refresh_all = getattr(storage.hooks, "refreshAll", None) if storage else None
        if callable(refresh_all):
            refresh_all()
        get_event_bus().publish(EVENT_HANGAR_CONFIG_CHANGED, {})

    def _show_init_wizard(self, auto_mode: bool = False) -> None:
        from ui_qml.bridge.init_wizard_bridge import InitWizardQmlDialog

        InitWizardQmlDialog(auto_mode=auto_mode).exec()

    def _show_about(self) -> None:
        """「关于」—— 走 `FMessageDialog.about`（自绘 QML，批次 7.1）。"""
        from core.version import __version__
        from ui_qml.bridge.message_dialog import FMessageDialog

        # 父窗口传 None：`QmlDialog`（QDialog）要 QWidget 父，传 QQuickView 会在运行时炸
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
        """启动时的「每天一次」用户数据备份（设置页的「每天自动备份」可关）。

        只备份 user.db —— 生产计划 / 机库 / 库存 / 蓝图绑定 / ESI 令牌才是用户自己的
        东西；行情与 SDE 是可重下发的缓存，重建即可。失败只记日志：备份没成功
        不该影响启动，也不该挡住任何界面。
        """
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

    def _check_first_run(self) -> None:
        from services.init_check import check_all

        status = check_all()
        has_items = status.get("items", False)
        missing = sum(1 for v in status.values() if not v)
        if missing == 0 and has_items:
            self.set_status("就绪")
        else:
            failed = [k for k, v in status.items() if not v]
            msg = "⚠️ 1 项未初始化" if len(failed) == 1 else f"⚠️ {missing} 项未初始化"
            self.set_status(f"{msg} ({', '.join(failed)})")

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

        # 菜单**不能**把 QQuickView 当父对象：`QMenu` 的父必须是 QWidget，
        # 传 QWindow 会抛 "QMenu.__init__ called with wrong argument types"。
        # 无父的菜单要自己留引用，否则被 GC 回收后托盘右键就没有菜单了。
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
