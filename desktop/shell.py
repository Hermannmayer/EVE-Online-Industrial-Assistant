"""pywebview (WebView2) 主窗、OS 级独立置顶工具窗管理器、Win32 原生缩放/吸附与 pystray 系统托盘。"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Any

from core.logger import log
from services.user_settings import load_settings, save_settings

_REPO_ROOT = Path(__file__).resolve().parent.parent
_WEB_ICON_PATH = _REPO_ROOT / "web" / "public" / "assets" / "app.ico"
_ICON_PATH = _WEB_ICON_PATH if _WEB_ICON_PATH.exists() else (_REPO_ROOT / "ui_qml" / "assets" / "app.ico")
_VALID_ACCENTS = {"orange", "green", "blue", "crimson"}


def _read_theme_and_accent() -> tuple[str, str, bool]:
    """读取持久化主题与强调色，返回 (theme_id, accent, is_dark)，异常时回退暗色。"""
    try:
        settings = load_settings()
        raw_theme = str(settings.get("theme", "rhine-lab-dark"))
        is_dark = "light" not in raw_theme
        theme_id = "rhine-lab-dark" if is_dark else "rhine-lab-light"
        raw_rhine = settings.get("rhine")
        accent = "orange"
        if isinstance(raw_rhine, dict):
            raw_accent = str(raw_rhine.get("accent", "orange"))
            if raw_accent in _VALID_ACCENTS:
                accent = raw_accent
        return theme_id, accent, is_dark
    except Exception:
        return "rhine-lab-dark", "orange", True


def _append_theme_query(raw_url: str) -> tuple[str, bool]:
    """为窗口 URL 追加或更新 _theme / _accent 查询参数，保留原有参数，返回 (url, is_dark)。"""
    theme_id, accent, is_dark = _read_theme_and_accent()
    parts = urllib.parse.urlsplit(raw_url)
    items = [
        (k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if k not in ("_theme", "_accent")
    ]
    items.append(("_theme", theme_id))
    items.append(("_accent", accent))
    query = urllib.parse.urlencode(items)
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, query, parts.fragment)), is_dark


_DEFAULT_WIDTH = 1400
_DEFAULT_HEIGHT = 800
_MIN_WIDTH = 1024
_MIN_HEIGHT = 640
_APP_TITLE = "EVE 商人助手 // RHINE LAB TERMINAL"


def _get_primary_work_area() -> tuple[int, int, int, int] | None:
    """获取主屏可用工作区 (left, top, right, bottom)，非 Windows 或查询失败返回 None。"""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        import ctypes.wintypes

        user32 = ctypes.windll.user32
        rect = ctypes.wintypes.RECT()
        SPI_GETWORKAREA = 0x0030
        if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
            return int(rect.left), int(rect.top), int(rect.right), int(rect.bottom)
        w = int(user32.GetSystemMetrics(0))
        h = int(user32.GetSystemMetrics(1))
        if w > 0 and h > 0:
            return 0, 0, w, h
    except Exception:
        log.debug("获取主屏工作区尺寸失败", exc_info=True)
    return None


def _effective_min_size(base_w: int = _MIN_WIDTH, base_h: int = _MIN_HEIGHT) -> tuple[int, int]:
    """计算主窗最小尺寸：基准不低于 1024x640，若主屏工作区更小则与工作区取 min。"""
    area = _get_primary_work_area()
    if area is None:
        return base_w, base_h
    left, top, right, bottom = area
    work_w = max(320, right - left)
    work_h = max(240, bottom - top)
    return min(base_w, work_w), min(base_h, work_h)


def _is_point_on_any_monitor(x: int, y: int) -> bool:
    """通过 Win32 MonitorFromPoint 检查坐标是否落在有效显示器内（非 Windows 默认 True）。"""
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        import ctypes.wintypes

        MONITOR_DEFAULTTONULL = 0
        pt = ctypes.wintypes.POINT(int(x), int(y))
        mon = ctypes.windll.user32.MonitorFromPoint(pt, MONITOR_DEFAULTTONULL)
        return bool(mon)
    except Exception:
        log.debug("校验窗口中心点所在显示器失败", exc_info=True)
        return True


def _ensure_geometry_on_screen(geom: dict[str, int], min_w: int, min_h: int) -> dict[str, int]:
    """校验保存的窗口几何：越界（如拔副屏）则回主屏居中，并钳制宽高不超过主屏工作区。"""
    out = dict(geom)
    width = max(min_w, int(out.get("width", _DEFAULT_WIDTH)))
    height = max(min_h, int(out.get("height", _DEFAULT_HEIGHT)))
    area = _get_primary_work_area()
    if area is not None:
        left, top, right, bottom = area
        work_w = max(min_w, right - left)
        work_h = max(min_h, bottom - top)
        width = min(width, work_w)
        height = min(height, work_h)
    out["width"] = width
    out["height"] = height

    if "x" in out and "y" in out:
        cx = int(out["x"]) + width // 2
        cy = int(out["y"]) + height // 2
        if not _is_point_on_any_monitor(cx, cy):
            if area is not None:
                left, top, right, bottom = area
                out["x"] = left + max(0, (right - left - width) // 2)
                out["y"] = top + max(0, (bottom - top - height) // 2)
            else:
                out.pop("x", None)
                out.pop("y", None)
    elif area is not None:
        left, top, right, bottom = area
        out["x"] = left + max(0, (right - left - width) // 2)
        out["y"] = top + max(0, (bottom - top - height) // 2)
    return out


def _load_window_geometry(key: str, default_w: int, default_h: int) -> dict[str, int]:
    """读取 settings.json 中保存的窗口几何尺寸，支持多显示器负坐标。"""
    settings = load_settings()
    geom_map = settings.get("desktop_windows")
    if isinstance(geom_map, dict):
        item = geom_map.get(key)
        if isinstance(item, dict):
            width = max(320, int(item.get("width", default_w) or default_w))
            height = max(240, int(item.get("height", default_h) or default_h))
            result = {"width": width, "height": height}
            x_val = item.get("x")
            y_val = item.get("y")
            if isinstance(x_val, int) and isinstance(y_val, int):
                # 允许副屏在主屏左侧/上方的合法负坐标，仅过滤极端无效哨兵值
                if -10000 <= x_val <= 10000 and -10000 <= y_val <= 10000:
                    result["x"] = int(x_val)
                    result["y"] = int(y_val)
            return result
    return {"width": default_w, "height": default_h}


def _save_window_geometry(key: str, width: int, height: int, x: int | None = None, y: int | None = None) -> None:
    """持久化窗口几何位置到 settings.json 的 desktop_windows 键。"""
    if width < 200 or height < 150:
        return
    settings = load_settings()
    geom_map = dict(settings.get("desktop_windows") or {})
    entry: dict[str, int] = {"width": int(width), "height": int(height)}
    if x is not None and y is not None and -10000 <= x <= 10000 and -10000 <= y <= 10000:
        entry["x"] = int(x)
        entry["y"] = int(y)
    geom_map[key] = entry
    save_settings({"desktop_windows": geom_map})


def _get_win32_hwnd(window: Any) -> int | None:
    """从 pywebview 窗口实例提取 Win32 HWND（仅 Windows）。"""
    if sys.platform != "win32" or window is None:
        return None
    try:
        native = getattr(window, "native", None)
        if native is not None:
            handle = getattr(native, "Handle", None)
            if handle is not None:
                if hasattr(handle, "ToInt64"):
                    return int(handle.ToInt64())
                return int(str(handle))
    except Exception:
        log.debug("通过 native.Handle 获取 HWND 失败", exc_info=True)
    try:
        import ctypes

        title = getattr(window, "title", None)
        if title:
            hwnd = int(ctypes.windll.user32.FindWindowW(None, str(title)))
            if hwnd:
                return hwnd
    except Exception:
        log.debug("通过 FindWindowW 获取 HWND 失败", exc_info=True)
    return None


def _win32_set_topmost(hwnd: int, on_top: bool) -> bool:
    """使用 Win32 SetWindowPos 无死锁切换 HWND_TOPMOST/HWND_NOTOPMOST（参照 ui_qml/pin_utils.py）。"""
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        import ctypes
        import ctypes.wintypes

        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        SWP_NOACTIVATE = 0x0010
        HWND_TOPMOST = -1
        HWND_NOTOPMOST = -2
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        swp = user32.SetWindowPos
        swp.argtypes = [
            ctypes.wintypes.HWND,
            ctypes.wintypes.HWND,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_uint,
        ]
        swp.restype = ctypes.wintypes.BOOL
        ok = swp(
            int(hwnd),
            HWND_TOPMOST if on_top else HWND_NOTOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
        )
        return bool(ok)
    except Exception:
        log.exception("SetWindowPos 置顶切换失败: hwnd=%s on_top=%s", hwnd, on_top)
        return False


def _apply_dwm_window_style(hwnd: int, *, dark: bool = True, round_corners: bool = True) -> None:
    """为 Win32 窗口设置 DWM 暗色沉浸标题栏与圆角（失败安全忽略）。"""
    if sys.platform != "win32" or not hwnd:
        return
    try:
        import ctypes

        dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
        dark_val = ctypes.c_int(1 if dark else 0)
        dwmapi.DwmSetWindowAttribute(int(hwnd), 20, ctypes.byref(dark_val), ctypes.sizeof(dark_val))
        if round_corners:
            corner_val = ctypes.c_int(2)
            dwmapi.DwmSetWindowAttribute(int(hwnd), 33, ctypes.byref(corner_val), ctypes.sizeof(corner_val))
    except Exception:
        log.debug("设置 DWM 窗口属性失败，已忽略: hwnd=%s", hwnd, exc_info=True)


def _win32_border_width(user32: Any, hwnd: int) -> int:
    """按窗口所在监视器 DPI 计算 Win32 无边框缩放边框宽度。"""
    try:
        dpi = int(user32.GetDpiForWindow(hwnd)) or 96
        return int(user32.GetSystemMetricsForDpi(32, dpi) + user32.GetSystemMetricsForDpi(92, dpi))
    except Exception:
        return int(user32.GetSystemMetrics(32) + user32.GetSystemMetrics(92))


_WM_APP_NC_ACTION = 0x8000 + 101
_WIN32_ICON_CACHE: dict[str, tuple[int, int]] = {}


def _win32_set_window_icon(hwnd: int, ico_path: Path | None = None) -> bool:
    """为 Win32 窗口设置标题栏/任务栏小图标与大图标（WM_SETICON）。"""
    if sys.platform != "win32" or not hwnd:
        return False
    target = ico_path or _ICON_PATH
    if not target.exists():
        return False
    try:
        import ctypes
        import ctypes.wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        cache_key = str(target.resolve())
        pair = _WIN32_ICON_CACHE.get(cache_key)
        if not pair:
            IMAGE_ICON = 1
            LR_LOADFROMFILE = 0x0010
            user32.LoadImageW.argtypes = [
                ctypes.wintypes.HINSTANCE,
                ctypes.wintypes.LPCWSTR,
                ctypes.c_uint,
                ctypes.c_int,
                ctypes.c_int,
                ctypes.c_uint,
            ]
            user32.LoadImageW.restype = ctypes.wintypes.HANDLE
            h_small = int(user32.LoadImageW(None, cache_key, IMAGE_ICON, 16, 16, LR_LOADFROMFILE) or 0)
            h_big = int(user32.LoadImageW(None, cache_key, IMAGE_ICON, 32, 32, LR_LOADFROMFILE) or 0)
            if not h_small and not h_big:
                return False
            pair = (h_small, h_big)
            _WIN32_ICON_CACHE[cache_key] = pair
        h_small, h_big = pair
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1
        user32.SendMessageW.argtypes = [
            ctypes.wintypes.HWND,
            ctypes.c_uint,
            ctypes.wintypes.WPARAM,
            ctypes.wintypes.LPARAM,
        ]
        user32.SendMessageW.restype = ctypes.wintypes.LPARAM
        if h_small:
            user32.SendMessageW(int(hwnd), WM_SETICON, ICON_SMALL, h_small)
        if h_big:
            user32.SendMessageW(int(hwnd), WM_SETICON, ICON_BIG, h_big)
        return True
    except Exception:
        log.debug("设置 Win32 窗口图标失败: hwnd=%s", hwnd, exc_info=True)
        return False


_RESIZE_EDGE_TO_HT = {
    "left": 10,
    "right": 11,
    "top": 12,
    "top-left": 13,
    "top-right": 14,
    "bottom": 15,
    "bottom-left": 16,
    "bottom-right": 17,
}


class _Win32FramelessChrome:
    """为 Windows 无边框 pywebview 窗口挂接原生边缘缩放、Aero Snap 与任务栏工作区钳制。"""

    def __init__(self, hwnd: int, *, dark: bool = True) -> None:
        self.hwnd = int(hwnd)
        self.dark = bool(dark)
        self._orig_wndproc: int | None = None
        self._wndproc_ref: Any = None
        self._installed = False
        self._cached_border_width: int = 8

    def install(self) -> bool:
        if sys.platform != "win32" or not self.hwnd or self._installed:
            return False
        try:
            import ctypes
            import ctypes.wintypes

            user32 = ctypes.WinDLL("user32", use_last_error=True)
            self._cached_border_width = max(0, _win32_border_width(user32, self.hwnd))

            GWL_STYLE = -16
            GWLP_WNDPROC = -4
            WS_CAPTION = 0x00C00000
            WS_SYSMENU = 0x00080000
            WS_THICKFRAME = 0x00040000
            WS_MINIMIZEBOX = 0x00020000
            WS_MAXIMIZEBOX = 0x00010000
            SWP_NOMOVE = 0x0002
            SWP_NOSIZE = 0x0001
            SWP_NOZORDER = 0x0004
            SWP_FRAMECHANGED = 0x0020

            WM_GETMINMAXINFO = 0x0024
            WM_NCCALCSIZE = 0x0083
            WM_NCHITTEST = 0x0084
            WM_NCACTIVATE = 0x0086
            WM_DPICHANGED = 0x02E0

            HTCLIENT = 1
            HTLEFT, HTRIGHT, HTTOP = 10, 11, 12
            HTTOPLEFT, HTTOPRIGHT = 13, 14
            HTBOTTOM, HTBOTTOMLEFT, HTBOTTOMRIGHT = 15, 16, 17

            MONITOR_DEFAULTTONEAREST = 2

            is_64 = ctypes.sizeof(ctypes.c_void_p) == 8
            lresult_t = ctypes.c_longlong if is_64 else ctypes.c_long
            wparam_t = ctypes.c_ulonglong if is_64 else ctypes.c_uint
            lparam_t = ctypes.c_longlong if is_64 else ctypes.c_long
            hwnd_t = ctypes.wintypes.HWND

            get_wl = user32.GetWindowLongPtrW if is_64 else user32.GetWindowLongW
            set_wl = user32.SetWindowLongPtrW if is_64 else user32.SetWindowLongW
            get_wl.argtypes = [hwnd_t, ctypes.c_int]
            get_wl.restype = lparam_t
            set_wl.argtypes = [hwnd_t, ctypes.c_int, lparam_t]
            set_wl.restype = lparam_t
            user32.CallWindowProcW.argtypes = [lparam_t, hwnd_t, ctypes.c_uint, wparam_t, lparam_t]
            user32.CallWindowProcW.restype = lresult_t

            # 1. 恢复原生可缩放/可吸附窗口样式
            style = int(get_wl(self.hwnd, GWL_STYLE))
            style |= WS_SYSMENU | WS_THICKFRAME | WS_CAPTION | WS_MINIMIZEBOX | WS_MAXIMIZEBOX
            set_wl(self.hwnd, GWL_STYLE, style)

            # 2. DWM 暗色沉浸与圆角
            _apply_dwm_window_style(self.hwnd, dark=self.dark, round_corners=True)

            class MONITORINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", ctypes.wintypes.DWORD),
                    ("rcMonitor", ctypes.wintypes.RECT),
                    ("rcWork", ctypes.wintypes.RECT),
                    ("dwFlags", ctypes.wintypes.DWORD),
                ]

            class MINMAXINFO(ctypes.Structure):
                _fields_ = [
                    ("ptReserved", ctypes.wintypes.POINT),
                    ("ptMaxSize", ctypes.wintypes.POINT),
                    ("ptMaxPosition", ctypes.wintypes.POINT),
                    ("ptMinTrackSize", ctypes.wintypes.POINT),
                    ("ptMaxTrackSize", ctypes.wintypes.POINT),
                ]

            class NCCALCSIZE_PARAMS(ctypes.Structure):
                _fields_ = [("rgrc", ctypes.wintypes.RECT * 3), ("lppos", ctypes.c_void_p)]

            WNDPROC = ctypes.WINFUNCTYPE(lresult_t, hwnd_t, ctypes.c_uint, wparam_t, lparam_t)

            def _wndproc(h: int, msg: int, wparam: int, lparam: int) -> int:
                try:
                    if msg == _WM_APP_NC_ACTION:
                        ht_code = int(wparam)
                        if ht_code:
                            WM_NCLBUTTONDOWN = 0x00A1
                            pt = ctypes.wintypes.POINT()
                            user32.ReleaseCapture()
                            if user32.GetCursorPos(ctypes.byref(pt)):
                                lparam_pt = ((int(pt.y) & 0xFFFF) << 16) | (int(pt.x) & 0xFFFF)
                            else:
                                lparam_pt = 0
                            user32.PostMessageW(h, WM_NCLBUTTONDOWN, ht_code, lparam_pt)
                        return 0
                    if msg == WM_DPICHANGED:
                        self._cached_border_width = max(0, _win32_border_width(user32, h))
                    if msg == WM_NCCALCSIZE:
                        if wparam and user32.IsZoomed(h):
                            # 最大化时收缩隐藏边框像素，防止边缘内容被裁切
                            params = NCCALCSIZE_PARAMS.from_address(int(lparam))
                            border = self._cached_border_width
                            params.rgrc[0].left += border
                            params.rgrc[0].top += border
                            params.rgrc[0].right -= border
                            params.rgrc[0].bottom -= border
                        return 0
                    if msg == WM_NCACTIVATE:
                        return 1
                    if msg == WM_GETMINMAXINFO:
                        mon = user32.MonitorFromWindow(h, MONITOR_DEFAULTTONEAREST)
                        mi = MONITORINFO()
                        mi.cbSize = ctypes.sizeof(MONITORINFO)
                        if mon and user32.GetMonitorInfoW(mon, ctypes.byref(mi)):
                            info = MINMAXINFO.from_address(int(lparam))
                            work = mi.rcWork
                            info.ptMaxSize.x = work.right - work.left
                            info.ptMaxSize.y = work.bottom - work.top
                            info.ptMaxPosition.x = work.left
                            info.ptMaxPosition.y = work.top
                            try:
                                dpi = int(user32.GetDpiForWindow(h)) or 96
                            except Exception:
                                dpi = 96
                            scale = dpi / 96.0
                            min_w, min_h = _effective_min_size(_MIN_WIDTH, _MIN_HEIGHT)
                            info.ptMinTrackSize.x = max(320, int(round(min_w * scale)))
                            info.ptMinTrackSize.y = max(240, int(round(min_h * scale)))
                            return 0
                    if msg == WM_NCHITTEST:
                        if not user32.IsZoomed(h):
                            rect = ctypes.wintypes.RECT()
                            if user32.GetWindowRect(h, ctypes.byref(rect)):
                                x = ctypes.c_short(int(lparam) & 0xFFFF).value
                                y = ctypes.c_short((int(lparam) >> 16) & 0xFFFF).value
                                margin = max(6, self._cached_border_width)
                                left = x <= rect.left + margin
                                right = x >= rect.right - margin
                                top = y <= rect.top + margin
                                bottom = y >= rect.bottom - margin
                                if top and left:
                                    return HTTOPLEFT
                                if top and right:
                                    return HTTOPRIGHT
                                if bottom and left:
                                    return HTBOTTOMLEFT
                                if bottom and right:
                                    return HTBOTTOMRIGHT
                                if top:
                                    return HTTOP
                                if bottom:
                                    return HTBOTTOM
                                if left:
                                    return HTLEFT
                                if right:
                                    return HTRIGHT
                        return HTCLIENT
                except Exception:
                    log.debug("Win32 WndProc 处理异常", exc_info=True)
                orig = self._orig_wndproc or 0
                return int(user32.CallWindowProcW(orig, h, msg, wparam, lparam))

            self._wndproc_ref = WNDPROC(_wndproc)
            fn_ptr = ctypes.cast(self._wndproc_ref, ctypes.c_void_p).value
            self._orig_wndproc = int(set_wl(self.hwnd, GWLP_WNDPROC, int(fn_ptr or 0)))
            user32.SetWindowPos(self.hwnd, 0, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_FRAMECHANGED)
            self._installed = True
            return True
        except Exception:
            log.debug("挂接 Win32 无边框原生缩放/吸附钩子失败，保持默认模式", exc_info=True)
            return False


class DesktopBridge:
    """暴露给前端 window.pywebview.api 的桌面原生能力桥接。"""

    def __init__(self, base_url: str, *, on_quit: Callable[[], None] | None = None) -> None:
        self._base_url = base_url.rstrip("/")
        self._on_quit = on_quit
        self._main_window: Any = None
        self._main_chrome: _Win32FramelessChrome | None = None
        self._tool_windows: dict[str, Any] = {}
        self._tool_on_top: dict[str, bool] = {}
        self._tool_urls: dict[str, str] = {}
        self._tool_geom_keys: dict[str, str] = {}
        self._maximized = False
        self._is_on_top = False
        self._lock = threading.RLock()

    def attach_main_window(self, window: Any, *, dark: bool = True) -> None:
        """绑定主 pywebview 窗口实例并在窗口显示后安装 Win32 原生无边框钩子与窗口图标。"""
        with self._lock:
            self._main_window = window
            self._main_dark = bool(dark)

        def _on_shown() -> None:
            self._ensure_main_chrome()

        try:
            window.events.shown += _on_shown
        except Exception:
            log.debug("绑定主窗口 shown 事件失败", exc_info=True)

    def _ensure_main_chrome(self) -> int | None:
        """惰性自愈安装主窗口 _Win32FramelessChrome 与图标，返回 HWND。"""
        hwnd = _get_win32_hwnd(self._main_window)
        if not hwnd or sys.platform != "win32":
            return hwnd
        _win32_set_window_icon(hwnd)
        with self._lock:
            if self._main_chrome is not None and self._main_chrome.hwnd == hwnd and self._main_chrome._installed:
                return hwnd
        dark = bool(getattr(self, "_main_dark", self._is_dark_theme()))
        chrome = _Win32FramelessChrome(hwnd, dark=dark)
        if chrome.install():
            with self._lock:
                self._main_chrome = chrome
        return hwnd

    def _is_main_maximized(self) -> bool:
        """查询主窗口真实最大化状态（Windows 走 IsZoomed，其余回落本地标志）。"""
        hwnd = _get_win32_hwnd(self._main_window)
        if hwnd and sys.platform == "win32":
            try:
                import ctypes

                return bool(ctypes.windll.user32.IsZoomed(hwnd))
            except Exception:
                log.debug("查询窗口最大化状态失败", exc_info=True)
        return self._maximized

    def is_desktop(self) -> bool:
        """告知前端当前运行在 pywebview 桌面壳内。"""
        return True

    def window_minimize(self) -> dict[str, Any]:
        """最小化主窗口。"""
        if self._main_window is not None:
            self._main_window.minimize()
        return {"ok": True}

    def window_toggle_maximize(self) -> dict[str, Any]:
        """切换主窗口最大化/还原状态（同步查询 OS 真实最大化状态）。"""
        if self._main_window is None:
            return {"ok": False, "maximized": False}
        is_max = self._is_main_maximized()
        if is_max:
            self._main_window.restore()
            self._maximized = False
        else:
            self._main_window.maximize()
            self._maximized = True
        return {"ok": True, "maximized": self._maximized}

    def window_begin_move(self) -> dict[str, Any]:
        """将标题栏拖动派发到 UI 线程执行 ReleaseCapture + WM_NCLBUTTONDOWN(HTCAPTION)。"""
        hwnd = self._ensure_main_chrome()
        if hwnd and sys.platform == "win32":
            try:
                import ctypes

                HTCAPTION = 2
                user32 = ctypes.windll.user32
                with self._lock:
                    has_chrome = self._main_chrome is not None and self._main_chrome._installed
                if has_chrome:
                    user32.PostMessageW(hwnd, _WM_APP_NC_ACTION, HTCAPTION, 0)
                else:
                    WM_SYSCOMMAND = 0x0112
                    SC_MOVE = 0xF010
                    user32.PostMessageW(hwnd, WM_SYSCOMMAND, SC_MOVE | 2, 0)
                return {"ok": True, "native": True}
            except Exception:
                log.debug("原生拖动交棒失败", exc_info=True)
        return {"ok": False, "native": False}

    def window_begin_resize(self, edge: str) -> dict[str, Any]:
        """将 8 方向边缘缩放派发到 UI 线程原生消息循环，穿透 WebView2 子窗口。"""
        ht_code = _RESIZE_EDGE_TO_HT.get(str(edge or "").strip().lower())
        if not ht_code:
            return {"ok": False}
        if self._is_main_maximized():
            return {"ok": False}
        hwnd = self._ensure_main_chrome()
        if hwnd and sys.platform == "win32":
            try:
                import ctypes

                user32 = ctypes.windll.user32
                with self._lock:
                    has_chrome = self._main_chrome is not None and self._main_chrome._installed
                if has_chrome:
                    user32.PostMessageW(hwnd, _WM_APP_NC_ACTION, ht_code, 0)
                else:
                    WM_SYSCOMMAND = 0x0112
                    SC_SIZE = 0xF000
                    sc_dir = ht_code - 9
                    user32.PostMessageW(hwnd, WM_SYSCOMMAND, SC_SIZE | sc_dir, 0)
                return {"ok": True}
            except Exception:
                log.debug("原生边缘缩放交棒失败: edge=%s", edge, exc_info=True)
        return {"ok": False}

    def window_get_state(self) -> dict[str, Any]:
        """返回主窗口当前最大化与置顶状态，供前端 resize 节流同步图标。"""
        return {"ok": True, "maximized": self._is_main_maximized(), "on_top": self._is_on_top}

    def window_set_on_top(self, on_top: bool) -> dict[str, Any]:
        """切换主窗口 OS 级始终置顶状态（Windows 下直调 SetWindowPos 避免 GIL 死锁）。"""
        self._is_on_top = bool(on_top)
        if self._main_window is not None:
            if sys.platform == "win32":
                hwnd = _get_win32_hwnd(self._main_window)
                if hwnd and _win32_set_topmost(hwnd, self._is_on_top):
                    return {"ok": True, "on_top": self._is_on_top}
                return {"ok": False, "on_top": self._is_on_top}
            self._main_window.on_top = self._is_on_top
        return {"ok": True, "on_top": self._is_on_top}

    def window_hide_to_tray(self) -> dict[str, Any]:
        """将主窗口隐藏到系统托盘。"""
        if self._main_window is not None:
            self._main_window.hide()
        return {"ok": True}

    def window_show_main(self) -> dict[str, Any]:
        """从系统托盘恢复并激活主窗口。"""
        if self._main_window is not None:
            self._main_window.show()
            try:
                self._main_window.restore()
            except Exception:
                log.debug("恢复主窗口时忽略异常", exc_info=True)
        return {"ok": True}

    def _persist_window_rect(self, key: str, win: Any, default_w: int, default_h: int) -> None:
        try:
            w = int(getattr(win, "width", 0) or default_w)
            h = int(getattr(win, "height", 0) or default_h)
            x = getattr(win, "x", None)
            y = getattr(win, "y", None)
            _save_window_geometry(key, w, h, int(x) if x is not None else None, int(y) if y is not None else None)
        except Exception:
            log.debug("保存窗口几何失败: key=%s", key, exc_info=True)

    def window_close(self) -> dict[str, Any]:
        """关闭桌面应用并清理全部独立工具窗口（持久化全部窗口几何）。"""
        with self._lock:
            tools = list(self._tool_windows.items())
            geom_keys = dict(self._tool_geom_keys)
            self._tool_windows.clear()
            self._tool_urls.clear()
            self._tool_geom_keys.clear()
        for key, win in tools:
            gkey = geom_keys.get(key, key.split(":", 1)[0])
            self._persist_window_rect(f"tool:{gkey}", win, 760, 620)
            try:
                win.destroy()
            except Exception:
                log.debug("销毁工具窗时忽略异常", exc_info=True)
        if self._main_window is not None:
            if not self._is_main_maximized():
                self._persist_window_rect("main", self._main_window, _DEFAULT_WIDTH, _DEFAULT_HEIGHT)
            try:
                self._main_window.destroy()
            except Exception:
                log.debug("销毁主窗口时忽略异常", exc_info=True)
        if self._on_quit is not None:
            self._on_quit()
        return {"ok": True}

    def open_tool_window(
        self,
        key: str,
        path: str,
        title: str,
        width: int = 760,
        height: int = 620,
        on_top: bool = False,
    ) -> dict[str, Any]:
        """单实例复用打开 OS 级独立工具窗口，支持随时切换始终置顶与关闭时几何记忆。"""
        import webview

        safe_path = path if path.startswith("/") else f"/{path}"
        target_url, is_dark = _append_theme_query(f"{self._base_url}{safe_path}")
        geom_key = key.split(":", 1)[0] or key
        want_top = bool(on_top)
        with self._lock:
            existing = self._tool_windows.get(key)
            if existing is not None:
                try:
                    prev_url = self._tool_urls.get(key)
                    if prev_url != target_url:
                        existing.load_url(target_url)
                        self._tool_urls[key] = target_url
                    try:
                        existing.set_title(title)
                    except Exception:
                        log.debug("更新工具窗标题失败: key=%s", key, exc_info=True)
                    existing.show()
                    self._tool_on_top[key] = want_top
                    if sys.platform == "win32":
                        hwnd = _get_win32_hwnd(existing)
                        if hwnd:
                            _apply_dwm_window_style(hwnd, dark=is_dark, round_corners=True)
                            _win32_set_topmost(hwnd, want_top)
                    else:
                        existing.on_top = want_top
                    return {"ok": True, "reused": True, "key": key, "on_top": want_top}
                except Exception:
                    log.debug("复用工具窗失败，将重新创建: key=%s", key, exc_info=True)
                    self._tool_windows.pop(key, None)
                    self._tool_urls.pop(key, None)
                    self._tool_geom_keys.pop(key, None)
            same_prefix_count = sum(1 for gk in self._tool_geom_keys.values() if gk == geom_key)

        geom = _load_window_geometry(f"tool:{geom_key}", int(width), int(height))
        geom = _ensure_geometry_on_screen(geom, 340, 260)
        if same_prefix_count > 0 and "x" in geom and "y" in geom:
            offset = 28 * min(same_prefix_count, 8)
            geom["x"] = int(geom["x"]) + offset
            geom["y"] = int(geom["y"]) + offset
            geom = _ensure_geometry_on_screen(geom, 340, 260)
        is_dark = self._is_dark_theme()
        win = webview.create_window(
            title=title,
            url=target_url,
            width=geom["width"],
            height=geom["height"],
            x=geom.get("x"),
            y=geom.get("y"),
            min_size=(340, 260),
            resizable=True,
            on_top=False if sys.platform == "win32" else want_top,
            background_color="#0d1015" if is_dark else "#f3f0e8",
            js_api=self,
        )

        def _on_tool_shown() -> None:
            hwnd = _get_win32_hwnd(win)
            if hwnd:
                _win32_set_window_icon(hwnd)
                _apply_dwm_window_style(hwnd, dark=self._is_dark_theme(), round_corners=True)
                if self._tool_on_top.get(key, want_top):
                    _win32_set_topmost(hwnd, True)

        def _on_closing() -> None:
            self._persist_window_rect(f"tool:{geom_key}", win, int(width), int(height))

        def _on_closed() -> None:
            with self._lock:
                self._tool_windows.pop(key, None)
                self._tool_urls.pop(key, None)
                self._tool_geom_keys.pop(key, None)

        assert win is not None
        try:
            win.events.shown += _on_tool_shown
        except Exception:
            log.debug("绑定子窗口 shown 事件失败", exc_info=True)
        try:
            win.events.closing += _on_closing
        except Exception:
            log.debug("绑定子窗口 closing 事件失败", exc_info=True)
        win.events.closed += _on_closed
        with self._lock:
            self._tool_windows[key] = win
            self._tool_on_top[key] = want_top
            self._tool_urls[key] = target_url
            self._tool_geom_keys[key] = geom_key
        return {"ok": True, "reused": False, "key": key, "on_top": want_top}

    def _is_dark_theme(self) -> bool:
        try:
            settings = load_settings()
            return "light" not in str(settings.get("theme", "rhine-lab-dark"))
        except Exception:
            return True

    def get_tool_on_top(self, key: str) -> dict[str, Any]:
        """查询指定独立工具窗口当前的 OS 级置顶状态。"""
        with self._lock:
            return {"ok": True, "key": key, "on_top": bool(self._tool_on_top.get(key, False))}

    def set_tool_on_top(self, key: str, on_top: bool) -> dict[str, Any]:
        """动态切换指定独立工具窗口的 OS 级始终置顶状态（Windows 直调 SetWindowPos）。"""
        want_top = bool(on_top)
        with self._lock:
            win = self._tool_windows.get(key)
            self._tool_on_top[key] = want_top
        if win is None:
            return {"ok": False, "error": f"工具窗未打开: {key}"}
        if sys.platform == "win32":
            hwnd = _get_win32_hwnd(win)
            if hwnd and _win32_set_topmost(hwnd, want_top):
                return {"ok": True, "key": key, "on_top": want_top}
            return {"ok": False, "key": key, "on_top": want_top}
        win.on_top = want_top
        return {"ok": True, "key": key, "on_top": want_top}

    def close_tool_window(self, key: str) -> dict[str, Any]:
        """关闭指定独立工具窗口并持久化几何。"""
        with self._lock:
            win = self._tool_windows.pop(key, None)
            self._tool_urls.pop(key, None)
            gkey = self._tool_geom_keys.pop(key, key.split(":", 1)[0])
        if win is not None:
            self._persist_window_rect(f"tool:{gkey}", win, 760, 620)
            try:
                win.destroy()
            except Exception:
                log.debug("关闭工具窗失败: key=%s", key, exc_info=True)
        return {"ok": True, "key": key}

    def list_tool_windows(self) -> list[dict[str, Any]]:
        """列出当前存活的独立工具窗口及其置顶状态。"""
        with self._lock:
            return [{"key": k, "on_top": bool(self._tool_on_top.get(k, False))} for k in self._tool_windows]

    def read_clipboard(self) -> dict[str, Any]:
        """原生读取系统剪贴板文本（避免 WebView2 下 navigator.clipboard.readText 权限拦截）。"""
        if sys.platform == "win32":
            try:
                import ctypes

                CF_UNICODETEXT = 13
                user32 = ctypes.WinDLL("user32", use_last_error=True)
                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
                kernel32.GlobalLock.restype = ctypes.c_void_p
                kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
                user32.GetClipboardData.restype = ctypes.c_void_p
                if not user32.OpenClipboard(0):
                    return {"ok": False, "text": ""}
                try:
                    handle = user32.GetClipboardData(CF_UNICODETEXT)
                    if not handle:
                        return {"ok": True, "text": ""}
                    ptr = kernel32.GlobalLock(handle)
                    if not ptr:
                        return {"ok": True, "text": ""}
                    try:
                        text = ctypes.wstring_at(ptr)
                        return {"ok": True, "text": text}
                    finally:
                        kernel32.GlobalUnlock(handle)
                finally:
                    user32.CloseClipboard()
            except Exception as exc:
                logging.getLogger(__name__).debug("Win32 clipboard fallback: %s", exc)
        try:
            import tkinter as tk

            r = tk.Tk()
            r.withdraw()
            try:
                text = r.clipboard_get()
                return {"ok": True, "text": str(text)}
            finally:
                r.destroy()
        except Exception:
            return {"ok": False, "text": ""}

    def write_clipboard(self, text: str) -> dict[str, Any]:
        """原生写入系统剪贴板文本（确保 WebView2 无焦点限制可靠写入）。"""
        payload = str(text or "")
        if sys.platform == "win32":
            try:
                import ctypes

                CF_UNICODETEXT = 13
                GMEM_MOVEABLE = 0x0002
                user32 = ctypes.WinDLL("user32", use_last_error=True)
                kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
                kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
                kernel32.GlobalAlloc.restype = ctypes.c_void_p
                kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
                kernel32.GlobalLock.restype = ctypes.c_void_p
                kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
                user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
                user32.SetClipboardData.restype = ctypes.c_void_p
                data = payload.encode("utf-16-le") + b"\x00\x00"
                if not user32.OpenClipboard(0):
                    return {"ok": False}
                try:
                    user32.EmptyClipboard()
                    h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
                    if not h_mem:
                        return {"ok": False}
                    ptr = kernel32.GlobalLock(h_mem)
                    if not ptr:
                        return {"ok": False}
                    try:
                        ctypes.memmove(ptr, data, len(data))
                    finally:
                        kernel32.GlobalUnlock(h_mem)
                    user32.SetClipboardData(CF_UNICODETEXT, h_mem)
                    return {"ok": True}
                finally:
                    user32.CloseClipboard()
            except Exception as exc:
                logging.getLogger(__name__).debug("Win32 clipboard fallback: %s", exc)
        try:
            import tkinter as tk

            r = tk.Tk()
            r.withdraw()
            try:
                r.clipboard_clear()
                r.clipboard_append(payload)
                r.update()
                return {"ok": True}
            finally:
                r.destroy()
        except Exception:
            return {"ok": False}

    def open_external_url(self, url: str) -> dict[str, Any]:
        """在系统默认浏览器中打开外部链接。"""
        webbrowser.open(url)
        return {"ok": True}

    def open_path_in_explorer(self, path: str) -> dict[str, Any]:
        """在操作系统文件管理器中打开指定目录或文件。"""
        target = Path(path)
        if not target.exists():
            return {"ok": False, "error": f"路径不存在: {path}"}
        if os.name == "nt":
            os.startfile(str(target))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", str(target)])
        else:
            subprocess.Popen(["xdg-open", str(target)])
        return {"ok": True}


def _wait_health(url: str, timeout_s: float = 12.0) -> bool:
    """轮询 /api/health 直到服务就绪。"""
    import time

    health = f"{url.rstrip('/')}/api/health"
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health, timeout=1.0) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(0.15)
    return False


def _start_tray_icon(bridge: DesktopBridge, *, on_quit: Callable[[], None]) -> Any:
    """在独立后台线程启动 pystray 系统托盘图标（复用 app.ico）。"""
    try:
        import pystray
        from PIL import Image
    except ImportError:
        log.warning("未安装 pystray 或 pillow，跳过系统托盘初始化")
        return None

    image: Any
    try:
        if _ICON_PATH.exists():
            image = Image.open(str(_ICON_PATH))
        else:
            image = Image.new("RGBA", (64, 64), (255, 107, 43, 255))
    except Exception:
        log.debug("读取托盘图标失败，使用纯色兜底图标", exc_info=True)
        image = Image.new("RGBA", (64, 64), (255, 107, 43, 255))

    def _show_main(_icon: Any, _item: Any) -> None:
        bridge.window_show_main()

    def _open_launcher(_icon: Any, _item: Any) -> None:
        bridge.open_tool_window("launcher", "/window/launcher", "产线启动小助手", 760, 620, True)

    def _open_procurement(_icon: Any, _item: Any) -> None:
        bridge.open_tool_window("procurement", "/window/procurement", "采购小助手", 860, 640, True)

    def _open_cart(_icon: Any, _item: Any) -> None:
        bridge.open_tool_window("trade-cart", "/window/trade-cart", "贸易购物车", 760, 560, True)

    def _open_manufacturable(_icon: Any, _item: Any) -> None:
        bridge.open_tool_window("manufacturable", "/window/manufacturable", "可制造物品浏览", 960, 680, True)

    def _open_all_items(_icon: Any, _item: Any) -> None:
        bridge.open_tool_window("all-items", "/window/all-items", "全物品浏览器", 1180, 720, True)

    def _open_init_wizard(_icon: Any, _item: Any) -> None:
        bridge.open_tool_window("init-wizard", "/window/init-wizard", "数据初始化", 720, 580, True)

    def _quit(_icon: Any, _item: Any) -> None:
        try:
            _icon.stop()
        except Exception:
            log.debug("停止托盘图标时忽略异常", exc_info=True)
        bridge.window_close()
        on_quit()

    menu = pystray.Menu(
        pystray.MenuItem("打开主窗口", _show_main, default=True),
        pystray.MenuItem("数据初始化检查", _open_init_wizard),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("启动小助手 (置顶)", _open_launcher),
        pystray.MenuItem("采购小助手 (置顶)", _open_procurement),
        pystray.MenuItem("贸易购物车 (置顶)", _open_cart),
        pystray.MenuItem("可制造物品浏览 (置顶)", _open_manufacturable),
        pystray.MenuItem("全物品浏览器 (置顶)", _open_all_items),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("退出应用", _quit),
    )
    icon = pystray.Icon("eve_industrial_assistant", image, "EVE 商人助手", menu)

    def _run() -> None:
        try:
            icon.run()
        except Exception:
            log.debug("系统托盘线程异常退出", exc_info=True)

    threading.Thread(target=_run, daemon=True, name="pystray-icon").start()
    return icon


def run_desktop_shell(
    url: str,
    *,
    on_quit: Callable[[], None] | None = None,
    frameless: bool = True,
    debug: bool = False,
) -> bool:
    """使用 pywebview (Edge WebView2) + pystray 启动桌面主窗口。

    返回 True 表示正常完成桌面会话；若 pywebview 不可用则返回 False 供调用方回退浏览器模式。
    """
    try:
        import webview
    except ImportError:
        log.warning("pywebview 未安装，无法启动原生桌面壳")
        return False

    _wait_health(url)
    quit_cb = on_quit or (lambda: None)
    tray_ref: dict[str, Any] = {"icon": None}

    def _final_quit() -> None:
        icon = tray_ref.get("icon")
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                log.debug("退出时停止托盘异常", exc_info=True)
        quit_cb()

    bridge = DesktopBridge(url, on_quit=_final_quit)
    min_w, min_h = _effective_min_size(_MIN_WIDTH, _MIN_HEIGHT)
    geom = _load_window_geometry("main", _DEFAULT_WIDTH, _DEFAULT_HEIGHT)
    geom = _ensure_geometry_on_screen(geom, min_w, min_h)
    themed_url, is_dark = _append_theme_query(url)
    bg_color = "#0d1015" if is_dark else "#f3f0e8"

    window = webview.create_window(
        title=_APP_TITLE,
        url=themed_url,
        width=geom["width"],
        height=geom["height"],
        x=geom.get("x"),
        y=geom.get("y"),
        min_size=(min_w, min_h),
        resizable=True,
        frameless=frameless,
        easy_drag=False,
        background_color=bg_color,
        js_api=bridge,
    )
    bridge.attach_main_window(window, dark=is_dark)
    tray_ref["icon"] = _start_tray_icon(bridge, on_quit=_final_quit)

    try:
        webview.start(debug=debug, gui="edgechromium" if os.name == "nt" else None, private_mode=False)
    finally:
        _final_quit()
    return True
