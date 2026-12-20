"""Win32 无边框窗口装饰、缩放命中、拖动与 DWM 毛玻璃辅助函数。"""

from __future__ import annotations

import sys
from typing import Any

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtQuick import QQuickView

from core.logger import log
from ui_qml.theme import registry as theme

#: 「按下 vs 拖动」的判定阈值（px）。优先用系统 SM_CXDRAG/SM_CYDRAG，取不到才用这个兜底。
_DRAG_THRESHOLD = 4


def drag_threshold() -> int:
    """系统拖动阈值（SM_CXDRAG/SM_CYDRAG 取较大者）。非 Win32 或取不到 → 兜底 4px。"""
    if sys.platform == "win32":
        try:
            import ctypes

            user32 = ctypes.windll.user32
            SM_CXDRAG, SM_CYDRAG = 68, 69
            return max(int(user32.GetSystemMetrics(SM_CXDRAG)), int(user32.GetSystemMetrics(SM_CYDRAG)))
        except Exception:
            log.debug("读系统拖动阈值失败，回落 %dpx", _DRAG_THRESHOLD)
    return _DRAG_THRESHOLD


def resize_border_width() -> int:
    """边缘缩放的命中带宽 —— 取系统 SM_CXSIZEFRAME + SM_CXPADDEDBORDER，非 Win32 兜底 6px。"""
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
        log.debug("ui_qml/shell_native_chrome.py:45 suppressed exception", exc_info=True)
        return 6


def apply_window_backdrop(window: QQuickView) -> None:
    """恢复原生缩放/吸附样式 + 应用 DWM 毛玻璃/暗色（失败自动降级）。"""
    try:
        hwnd = int(window.winId())
        from ui_qml.dwm import apply_dwm_backdrop, enable_native_resize

        enable_native_resize(hwnd)
        spec = theme.current_theme_spec()
        dark = bool(spec and spec["mode"] == "dark")
        apply_dwm_backdrop(hwnd, theme.theme_material(), dark)
    except Exception:
        log.exception("应用 DWM 毛玻璃失败（降级 solid）")


def apply_window_pin(window: QQuickView, checked: bool) -> None:
    """应用窗口置顶状态并刷新 DWM 样式。"""
    from ui_qml.pin_utils import apply_window_pin as _apply_pin

    try:
        _apply_pin(window, checked)
    except Exception:
        log.exception("应用窗口置顶失败")
    apply_window_backdrop(window)


def handle_native_event(window: QQuickView, message: Any) -> tuple[bool, int] | None:
    """处理 Win32 无边框窗口消息；未拦截时返回 None（交回基类）。"""
    if sys.platform != "win32":
        return None
    try:
        import ctypes.wintypes

        msg = ctypes.wintypes.MSG.from_address(int(message))
        WM_NCCALCSIZE, WM_NCHITTEST, WM_NCACTIVATE, WM_GETMINMAXINFO = 0x0083, 0x0084, 0x0086, 0x0024
        if msg.message == WM_NCCALCSIZE:
            return True, 0  # 隐藏原生非客户区（保持无边框外观）
        if msg.message == WM_NCACTIVATE:
            return True, 1  # 阻止激活/失活时绘制原生边框
        if msg.message == WM_NCHITTEST:
            return True, nchittest(window, msg.lParam)
        if msg.message == WM_GETMINMAXINFO:
            return True, minmax_info(window, msg.lParam)
    except Exception:
        log.exception("nativeEvent 处理失败")
    return None


def minmax_info(window: QQuickView, l_param: int) -> int:
    """`WM_GETMINMAXINFO`：把最大化尺寸/位置钳制到本窗口所在显示器的工作区。"""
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
    monitor = user32.MonitorFromWindow(int(window.winId()), MONITOR_DEFAULTTONEAREST)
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

    info = MINMAXINFO.from_address(int(l_param))
    info.ptMaxSize.x = work.right - work.left
    info.ptMaxSize.y = work.bottom - work.top
    info.ptMaxPosition.x = work.left
    info.ptMaxPosition.y = work.top
    return 0


def nchittest(window: QQuickView, _l_param: int) -> int:
    """WM_NCHITTEST 命中码：边缘缩放；标题栏一律 HTCLIENT 交给 QML 拖动。"""
    HTCLIENT = 1
    HTLEFT, HTRIGHT, HTTOP = 10, 11, 12
    HTTOPLEFT, HTTOPRIGHT = 13, 14
    HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = 15, 16, 17

    if window.windowState() in (Qt.WindowState.WindowMaximized, Qt.WindowState.WindowFullScreen):
        return HTCLIENT
    pt = window.mapFromGlobal(QCursor.pos())
    margin = resize_border_width()
    w, h = window.width(), window.height()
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


def should_start_move(press_x: float, press_y: float, x: float, y: float) -> bool:
    """移动距离是否已达到系统拖动阈值。"""
    threshold = drag_threshold()
    return abs(x - press_x) >= threshold or abs(y - press_y) >= threshold


def remember_normal_rect(window: QQuickView, current: QRect) -> QRect:
    """常规态下把当前几何存成「最大化前的尺寸」。"""
    if window.windowState() != Qt.WindowState.WindowNoState:
        return current
    if window.geometry().isValid():
        return QRect(window.geometry())
    return current


def start_native_drag(window: QQuickView) -> None:
    """把拖动交棒给 Windows 原生标题栏拖动循环（保留 Aero Snap）。"""
    if sys.platform != "win32":
        window.startSystemMove()
        return
    import ctypes

    HTCAPTION, WM_NCLBUTTONDOWN = 2, 0x00A1
    user32 = ctypes.windll.user32
    user32.ReleaseCapture()
    user32.PostMessageW(int(window.winId()), WM_NCLBUTTONDOWN, HTCAPTION, 0)


def restore_before_move(window: QQuickView, normal_rect: QRect, ratio: float) -> None:
    """还原为最大化前的尺寸，并把窗口摆到光标下。"""
    width = max(int(normal_rect.width()), window.minimumWidth())
    height = max(int(normal_rect.height()), window.minimumHeight())
    window.showNormal()
    window.resize(width, height)
    cur = QCursor.pos()
    left = cur.x() - int(width * min(max(ratio, 0.0), 1.0))
    top = cur.y() - 16
    screen = QGuiApplication.screenAt(cur) or QGuiApplication.primaryScreen()
    if screen is not None:
        avail = screen.availableGeometry()
        left = max(avail.left(), min(left, avail.right() - width + 1))
        top = max(avail.top(), min(top, avail.bottom() - height + 1))
    window.setPosition(left, top)


__all__ = [
    "apply_window_backdrop",
    "apply_window_pin",
    "drag_threshold",
    "handle_native_event",
    "minmax_info",
    "nchittest",
    "remember_normal_rect",
    "resize_border_width",
    "restore_before_move",
    "should_start_move",
    "start_native_drag",
]
