"""轻量级原生 QWidget 启动画面（零 QQmlEngine 开销）。

对外 API 与原 QML 版保持逐字一致：``SplashScreen`` / ``SplashBridge`` /
``_FallbackSplash`` 均保留，``Main.py`` 的 ``StartupCheckWorker`` 信号直接连接到
``set_stage`` / ``set_component``（通过 ``QObject`` 自动排队到 GUI 线程）。
"""

from __future__ import annotations

import time
from collections.abc import Callable

from PySide6.QtCore import (
    Property,
    QEasingCurve,
    QObject,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QLabel,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from core.version import __version__
from ui_qml.theme import registry as theme

__all__ = ["SplashBridge", "SplashScreen"]

_STATE_CHECKING = "checking"
_STATE_READY = "ready"
_STATE_MISSING = "missing"


class SplashBridge(QObject):
    """启动画面状态模型（保留供旧代码/测试引用）。"""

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


class _NativeSplashWidget(QWidget):
    """无边框暗色主题原生 QWidget 启动窗。"""

    def __init__(self) -> None:
        super().__init__(None)
        self.setObjectName("splash_window")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.SplashScreen
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(400, 310)

        self._step_labels: dict[str, QLabel] = {}
        self._bg_color = QColor(theme.BG_SURFACE)
        self._border_color = QColor(theme.BORDER)

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 26, 28, 24)
        root.setSpacing(10)

        # 标题 + 版本
        title_row = QVBoxLayout()
        title_row.setSpacing(4)

        self._title_label = QLabel("EVE 工业助手", self)
        self._title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_font = QFont(self.font())
        title_font.setPointSize(19)
        title_font.setBold(True)
        self._title_label.setFont(title_font)
        self._title_label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        title_row.addWidget(self._title_label)

        self._subtitle_label = QLabel(f"Industrial Assistant · v{__version__}", self)
        self._subtitle_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._subtitle_label.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font-size: 11px; background: transparent;"
        )
        title_row.addWidget(self._subtitle_label)
        root.addLayout(title_row)

        divider = QFrame(self)
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background: {theme.BORDER}; border: none;")
        root.addWidget(divider)

        # 进度百分比
        self._percent_label = QLabel("0%", self)
        self._percent_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pct_font = QFont(self.font())
        pct_font.setPointSize(24)
        pct_font.setBold(True)
        self._percent_label.setFont(pct_font)
        self._percent_label.setStyleSheet(f"color: {theme.TEXT_BRIGHT}; background: transparent;")
        root.addWidget(self._percent_label)

        # 进度条
        self._progress_bar = QProgressBar(self)
        self._progress_bar.setRange(0, 100)
        self._progress_bar.setValue(0)
        self._progress_bar.setTextVisible(False)
        self._progress_bar.setFixedHeight(6)
        accent = getattr(theme, "ACCENT_BLUE", "#3b82f6")
        self._progress_bar.setStyleSheet(
            f"QProgressBar {{ background: {theme.BG_DARK}; border: none; border-radius: 3px; }}"
            f"QProgressBar::chunk {{ background: {accent}; border-radius: 3px; }}"
        )
        root.addWidget(self._progress_bar)

        # 阶段文案
        self._stage_label = QLabel("正在检查数据就绪状态...", self)
        self._stage_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._stage_label.setWordWrap(True)
        self._stage_label.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font-size: 12px; background: transparent;"
        )
        root.addWidget(self._stage_label)

        # 步骤状态网格（由 set_component 按需填充）
        self._steps_grid = QGridLayout()
        self._steps_grid.setContentsMargins(0, 2, 0, 2)
        self._steps_grid.setHorizontalSpacing(12)
        self._steps_grid.setVerticalSpacing(4)
        root.addLayout(self._steps_grid)

        root.addStretch(1)

        # 底部状态行
        self._message_label = QLabel("", self)
        self._message_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._message_label.setWordWrap(True)
        self._message_label.setStyleSheet(
            f"color: {theme.TEXT_SECONDARY}; font-size: 11px; background: transparent;"
        )
        root.addWidget(self._message_label)

        self._center_on_screen()

    def _center_on_screen(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        x = geo.x() + (geo.width() - self.width()) // 2
        y = geo.y() + (geo.height() - self.height()) // 2
        self.move(x, y)

    def paintEvent(self, event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        painter.setBrush(self._bg_color)
        painter.setPen(QPen(self._border_color, 1))
        painter.drawRoundedRect(rect, 12, 12)

    def set_stage(self, text: str) -> None:
        self._stage_label.setText(str(text))

    def set_message(self, text: str) -> None:
        self._message_label.setText(str(text))

    def set_progress(self, value: int) -> None:
        clamped = max(0, min(100, int(value)))
        self._progress_bar.setValue(clamped)
        self._percent_label.setText(f"{clamped}%")

    def set_component(self, key: str, name: str, ready: bool) -> None:
        label = self._step_labels.get(key)
        if label is None:
            idx = len(self._step_labels)
            label = QLabel(self)
            label.setStyleSheet("font-size: 11px; background: transparent;")
            self._step_labels[key] = label
            self._steps_grid.addWidget(label, idx // 2, idx % 2)
        dot = "●"
        color = getattr(theme, "ACCENT_GREEN", "#22c55e") if ready else getattr(theme, "ACCENT_YELLOW", "#f59e0b")
        status_text = "就绪" if ready else "未就绪"
        label.setText(f'<span style="color:{color};">{dot}</span> {name}')
        self.set_message(f"{name}：{status_text}")


class _FallbackSplash(QWidget):
    """最小兜底窗口（自绘圆角面板 + 百分比 + 阶段文案，保留供测试兼容）。"""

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
    """启动画面：轻量级原生 QWidget 实现，无独立 QQmlEngine。

    **必须是 QObject**：`Main.py` 把 `StartupCheckWorker`（QThread）的信号直接连到
    `set_stage` / `set_component` 上；绑定到 QObject 的方法才会按接收者线程排队投递到 GUI 线程。
    """

    def __init__(self, min_ms: int = 600, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._min_ms = min_ms
        self._shown_at: float = 0.0
        self._on_done: Callable[[], None] = lambda: None
        self._progress = 0
        self._fill_timer: QTimer | None = None
        self._fade: QPropertyAnimation | None = None
        self._bridge: SplashBridge | None = None
        self._fallback: _FallbackSplash | None = None
        self._window: _NativeSplashWidget | _FallbackSplash | None = _NativeSplashWidget()

    # ── 生命周期（Main.py 调用）───────────────────────────────

    def show(self) -> None:
        """立即显示原生启动画面。"""
        window = self._window
        if window is not None:
            window.show()
        self._shown_at = time.monotonic()

    def close(self) -> None:
        """隐藏并延迟销毁启动窗，避免在动画信号处理器中就地删除目标对象。"""
        if self._fill_timer is not None:
            self._fill_timer.stop()
            self._fill_timer.deleteLater()
            self._fill_timer = None
        if self._fade is not None:
            self._fade.stop()
            self._fade = None
        window = self._window
        self._window = None
        self._fallback = None
        if window is not None:
            window.hide()
            window.deleteLater()

    # ── 状态更新（由 StartupCheckWorker 信号驱动）───────────────

    def set_stage(self, msg: str) -> None:
        if self._window is not None:
            self._window.set_stage(str(msg))
        elif self._fallback is not None:
            self._fallback.set_stage(str(msg))

    def set_status(self, msg: str) -> None:
        """`set_stage` 的语义别名。"""
        self.set_stage(msg)

    def set_progress(self, value: int) -> None:
        """直接更新进度百分比（0–100）。"""
        self._progress = max(0, min(100, int(value)))
        self._set_progress(self._progress)

    def set_component(self, key: str, name: str, ready: bool) -> None:
        window = self._window
        if isinstance(window, _NativeSplashWidget):
            window.set_component(key, name, bool(ready))
        elif window is not None:
            window.set_message(f"{name}：{'就绪' if ready else '未就绪'}")
        elif self._fallback is not None:
            self._fallback.set_message(f"{name}：{'就绪' if ready else '未就绪'}")

    def complete(self, on_done: Callable[[], None]) -> None:
        """检查完成：保证最小显示时间 → 进度 0→100 快速动画 → 短暂停留 → 淡出。"""
        self._on_done = on_done if callable(on_done) else (lambda: None)
        elapsed_ms = (time.monotonic() - self._shown_at) * 1000
        wait = max(0, int(self._min_ms - elapsed_ms))
        QTimer.singleShot(wait, self._start_fill)

    def finish(self) -> None:
        """立即结束并隐藏启动窗，触发回调（若已注册）。"""
        self._finish()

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

    # ── 内部：把进度/提示送进当前窗口 ──────────────────────────

    def _set_progress(self, value: int) -> None:
        if self._window is not None:
            self._window.set_progress(value)
        elif self._fallback is not None:
            self._fallback.set_progress(value)

    def _set_message(self, text: str) -> None:
        if self._window is not None:
            self._window.set_message(text)
        elif self._fallback is not None:
            self._fallback.set_message(text)
