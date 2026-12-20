"""QML 启动画面 —— 复用全局共享 ``QQmlEngine``，保留完整 QML 动画且零重复引擎开销。

与早期版本的区别：
- 不再新建独立的临时 ``QQmlEngine``，而是复用 ``ui_qml.window_host.get_shared_qml_engine()``
  并在独立子 ``QQmlContext`` 中加载 ``shell/Splash.qml``；
- 关闭启动画面时只销毁 ``Window``、``QQmlComponent`` 与子 ``QQmlContext``，**绝不**销毁
  共享引擎，使紧随其后的 ``ShellWindow`` 直接命中已预热的引擎与缓存。
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QObject,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtQml import QQmlComponent, QQmlContext, QQmlEngine
from PySide6.QtQuick import QQuickWindow
from PySide6.QtWidgets import QWidget

from core.logger import log
from ui_qml.bridge import CONTEXT_NAME, theme_singleton
from ui_qml.icon_provider import PROVIDER_ID, PhosphorIconProvider
from ui_qml.theme import registry as theme

__all__ = ["SplashBridge", "SplashScreen"]

_SPLASH_QML = "shell/Splash.qml"
_QML_ROOT = Path(__file__).resolve().parent / "qml"

#: 步骤状态：检查中 / 已就绪 / 未就绪（QML 侧按这三个值选图标与颜色）
_STATE_CHECKING = "checking"
_STATE_READY = "ready"
_STATE_MISSING = "missing"

#: 首帧钩子：排回 GUI 线程 + 只触发一次
_ONCE_ON_GUI_THREAD = Qt.ConnectionType(
    Qt.ConnectionType.QueuedConnection.value | Qt.ConnectionType.SingleShotConnection.value
)


class SplashBridge(QObject):
    """QML 启动画面的桥：步骤列表 + 阶段文案 + 提示行 + 进度。"""

    stepsChanged = Signal()
    stageChanged = Signal()
    messageChanged = Signal()
    progressChanged = Signal()

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._steps: list[dict] = []
        self._stage = "正在检查数据就绪状态..."
        self._message = ""
        self._progress = 0

    steps = Property(list, lambda self: self._steps, notify=stepsChanged)
    stage = Property(str, lambda self: self._stage, notify=stageChanged)
    message = Property(str, lambda self: self._message, notify=messageChanged)
    progress = Property(int, lambda self: self._progress, notify=progressChanged)

    def load_steps(self) -> None:
        """延迟加载 ``services.init_service.STEPS``（排到首帧之后，避免抢占首帧渲染）。"""
        if self._steps:
            return
        from services.init_service import STEPS

        self._steps = [{"key": s.key, "name": s.name, "state": _STATE_CHECKING} for s in STEPS]
        self.stepsChanged.emit()

    @Slot(str)
    def setStage(self, msg: str) -> None:
        self._stage = str(msg)
        self.stageChanged.emit()

    @Slot(str, str, bool)
    def setComponent(self, key: str, name: str, ready: bool) -> None:
        if not self._steps:
            self.load_steps()
        if not any(s["key"] == key for s in self._steps):
            return
        state = _STATE_READY if ready else _STATE_MISSING
        self._steps = [{**s, "state": state} if s["key"] == key else s for s in self._steps]
        self.stepsChanged.emit()
        self.set_message(f"{name}：{'就绪' if ready else '未就绪'}")

    def set_progress(self, value: int) -> None:
        value = max(0, min(100, int(value)))
        if value == self._progress:
            return
        self._progress = value
        self.progressChanged.emit()

    def set_message(self, text: str) -> None:
        text = str(text)
        if text == self._message:
            return
        self._message = text
        self.messageChanged.emit()


class _FallbackSplash(QWidget):
    """QML 加载失败时的最小兜底窗口（自绘圆角面板 + 百分比 + 阶段文案）。"""

    def __init__(self) -> None:
        super().__init__(None)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(360, 470)
        self._stage = "正在检查数据就绪状态..."
        self._message = ""
        self._progress = 0

    def set_stage(self, text: str) -> None:
        self._stage = str(text)
        self.update()

    def set_message(self, text: str) -> None:
        self._message = str(text)
        self.update()

    def set_progress(self, value: int) -> None:
        self._progress = max(0, min(100, int(value)))
        self.update()

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        painter.setBrush(QColor(theme.BG_SURFACE))
        painter.setPen(QPen(QColor(theme.BORDER), 1))
        painter.drawRoundedRect(rect, 14, 14)

        font = painter.font()
        font.setPointSize(30)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(theme.TEXT_BRIGHT))
        painter.drawText(
            self.rect().adjusted(0, 90, 0, 0),
            Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop,
            f"{self._progress}%",
        )

        font.setPointSize(11)
        font.setBold(False)
        painter.setFont(font)
        painter.setPen(QColor(theme.TEXT_SECONDARY))
        flags = Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap
        painter.drawText(self.rect().adjusted(24, 300, -24, 0), flags, self._stage)
        painter.drawText(self.rect().adjusted(24, 420, -24, 0), flags, self._message)


class SplashScreen(QObject):
    """启动画面：显示、状态更新、完成动画（复用共享 ``QQmlEngine`` 加载 ``shell/Splash.qml``）。"""

    def __init__(self, min_ms: int = 600, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._min_ms = min_ms
        self._shown_at: float = 0.0
        self._on_done: Callable[[], None] = lambda: None
        self._progress = 0
        self._fill_timer: QTimer | None = None
        self._fade: QPropertyAnimation | None = None

        self._engine: QQmlEngine | None = None
        self._ctx: QQmlContext | None = None
        self._component: QQmlComponent | None = None
        self._icon_provider: PhosphorIconProvider | None = None
        self._bridge: SplashBridge | None = None
        self._fallback: _FallbackSplash | None = None
        self._window: QWidget | QQuickWindow | None = None

        try:
            self._build_qml()
        except Exception as exc:
            print(f"[启动画面] QML 加载失败，退回最小兜底窗口：{exc}", file=sys.stderr, flush=True)
            log.exception("QML 启动画面加载失败，退回最小兜底窗口")
            self._teardown_qml()
            self._fallback = _FallbackSplash()
            self._window = self._fallback

    def _build_qml(self) -> None:
        from ui_qml.window_host import get_shared_qml_engine

        engine = get_shared_qml_engine()
        self._engine = engine
        self._bridge = SplashBridge(self)

        # 使用独立子上下文注入 splash，不污染全局共享引擎的 rootContext
        ctx = QQmlContext(engine.rootContext())
        self._ctx = ctx
        if engine.rootContext().contextProperty(CONTEXT_NAME) is None:
            ctx.setContextProperty(CONTEXT_NAME, theme_singleton())
        ctx.setContextProperty("splash", self._bridge)

        if engine.imageProvider(PROVIDER_ID) is None:
            self._icon_provider = PhosphorIconProvider()
            engine.addImageProvider(PROVIDER_ID, self._icon_provider)

        path = _QML_ROOT / _SPLASH_QML
        component = QQmlComponent(engine)
        self._component = component
        component.setData(path.read_bytes(), QUrl.fromLocalFile(str(path)))
        if component.isError():
            raise RuntimeError("; ".join(e.toString() for e in component.errors()))

        window = component.create(ctx)
        if not isinstance(window, QQuickWindow):
            errors = "; ".join(e.toString() for e in component.errors())
            raise RuntimeError(f"{_SPLASH_QML} 没给出窗口（根元素不是 Window）：{window!r} {errors}")
        self._window = window

    def _teardown_qml(self) -> None:
        """销毁启动画面自身创建的 Window / Component / 子 Context（保留共享引擎）。"""
        if self._fill_timer is not None:
            self._fill_timer.stop()
            self._fill_timer.deleteLater()
            self._fill_timer = None
        if self._fade is not None:
            self._fade.stop()
            self._fade = None
        window = self._window
        component = self._component
        ctx = self._ctx
        self._window = None
        self._component = None
        self._ctx = None
        self._engine = None
        self._icon_provider = None
        self._bridge = None
        if isinstance(window, QQuickWindow):
            window.close()
            window.deleteLater()
        if component is not None:
            component.deleteLater()
        if ctx is not None:
            ctx.deleteLater()

    # ── 生命周期（Main.py 调用）───────────────────────────────

    def show(self) -> None:
        window = self._window
        if window is not None:
            window.show()
        self._shown_at = time.monotonic()
        if self._bridge is None:
            return
        if isinstance(window, QQuickWindow):
            window.frameSwapped.connect(self._on_first_frame, _ONCE_ON_GUI_THREAD)
        else:
            self._bridge.load_steps()

    def _on_first_frame(self) -> None:
        if self._bridge is not None:
            self._bridge.load_steps()

    def close(self) -> None:
        if self._window is not None:
            self._window.hide()
        if self._engine is not None or self._window is not None:
            QTimer.singleShot(0, self._teardown_qml)

    # ── 状态更新（由 StartupCheckWorker 信号驱动）───────────────

    @Slot(str)
    def set_stage(self, msg: str) -> None:
        if self._bridge is not None:
            self._bridge.setStage(str(msg))
        elif self._fallback is not None:
            self._fallback.set_stage(str(msg))

    def set_status(self, msg: str) -> None:
        self._set_message(str(msg))

    def set_progress(self, value: int) -> None:
        self._progress = max(0, min(100, int(value)))
        self._set_progress(self._progress)

    @Slot(str, str, bool)
    def set_component(self, key: str, name: str, ready: bool) -> None:
        if self._bridge is not None:
            self._bridge.setComponent(key, name, bool(ready))
        elif self._fallback is not None:
            self._fallback.set_message(f"{name}：{'就绪' if ready else '未就绪'}")

    def complete(self, on_done: Callable[[], None]) -> None:
        self._on_done = on_done if callable(on_done) else (lambda: None)
        elapsed_ms = (time.monotonic() - self._shown_at) * 1000
        wait = max(0, int(self._min_ms - elapsed_ms))
        QTimer.singleShot(wait, self._start_fill)

    # ── 收尾动画 ─────────────────────────────────────────────

    def _start_fill(self) -> None:
        self._progress = 0
        self._set_progress(0)
        self._fill_timer = QTimer(self)
        self._fill_timer.timeout.connect(self._fill_step)
        self._fill_timer.start(10)

    def _fill_step(self) -> None:
        if self._progress < 100:
            self._progress += 1
            self._set_progress(self._progress)
            return
        if self._fill_timer is not None:
            self._fill_timer.stop()
            self._fill_timer = None
        self._set_message("就绪检查完成")
        QTimer.singleShot(200, self._fade_out)

    def _fade_out(self) -> None:
        window = self._window
        if window is None:
            self._finish()
            return
        prop = b"windowOpacity" if isinstance(window, QWidget) else b"opacity"
        anim = QPropertyAnimation(window, prop, self)
        anim.setDuration(300)
        anim.setStartValue(1.0)
        anim.setEndValue(0.0)
        anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        anim.finished.connect(self._finish)
        self._fade = anim
        anim.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def _finish(self) -> None:
        self._fade = None
        if self._window is not None:
            self._window.hide()
        on_done, self._on_done = self._on_done, lambda: None
        on_done()

    def _set_progress(self, value: int) -> None:
        if self._bridge is not None:
            self._bridge.set_progress(value)
        elif self._fallback is not None:
            self._fallback.set_progress(value)

    def _set_message(self, text: str) -> None:
        if self._bridge is not None:
            self._bridge.set_message(text)
        elif self._fallback is not None:
            self._fallback.set_message(text)
