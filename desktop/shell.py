"""pywebview (WebView2) 主窗、OS 级独立置顶工具窗管理器与 pystray 系统托盘。"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import Any

from core.logger import log
from services.user_settings import load_settings, save_settings

_REPO_ROOT = Path(__file__).resolve().parent.parent
_ICON_PATH = _REPO_ROOT / "ui_qml" / "assets" / "app.ico"
_DEFAULT_WIDTH = 1400
_DEFAULT_HEIGHT = 860
_MIN_WIDTH = 1200
_MIN_HEIGHT = 700
_APP_TITLE = "EVE 商人助手 // RHINE LAB TERMINAL"


def _load_window_geometry(key: str, default_w: int, default_h: int) -> dict[str, int]:
    """读取 settings.json 中保存的窗口几何尺寸，缺失或异常时回退默认值。"""
    settings = load_settings()
    geom_map = settings.get("desktop_windows")
    if isinstance(geom_map, dict):
        item = geom_map.get(key)
        if isinstance(item, dict):
            width = max(320, int(item.get("width", default_w) or default_w))
            height = max(240, int(item.get("height", default_h) or default_h))
            result = {"width": width, "height": height}
            if isinstance(item.get("x"), int) and isinstance(item.get("y"), int):
                if item["x"] >= -100 and item["y"] >= -100:
                    result["x"] = int(item["x"])
                    result["y"] = int(item["y"])
            return result
    return {"width": default_w, "height": default_h}


def _save_window_geometry(key: str, width: int, height: int, x: int | None = None, y: int | None = None) -> None:
    """持久化窗口几何位置到 settings.json 的 desktop_windows 键。"""
    settings = load_settings()
    geom_map = dict(settings.get("desktop_windows") or {})
    entry: dict[str, int] = {"width": int(width), "height": int(height)}
    if x is not None and y is not None:
        entry["x"] = int(x)
        entry["y"] = int(y)
    geom_map[key] = entry
    save_settings({"desktop_windows": geom_map})


class DesktopBridge:
    """暴露给前端 window.pywebview.api 的桌面原生能力桥接。"""

    def __init__(self, base_url: str, *, on_quit: Callable[[], None] | None = None) -> None:
        self._base_url = base_url.rstrip("/")
        self._on_quit = on_quit
        self._main_window: Any = None
        self._tool_windows: dict[str, Any] = {}
        self._tool_on_top: dict[str, bool] = {}
        self._maximized = False
        self._is_on_top = False
        self._lock = threading.RLock()

    def attach_main_window(self, window: Any) -> None:
        """绑定主 pywebview 窗口实例。"""
        with self._lock:
            self._main_window = window

    def is_desktop(self) -> bool:
        """告知前端当前运行在 pywebview 桌面壳内。"""
        return True

    def window_minimize(self) -> dict[str, Any]:
        """最小化主窗口。"""
        if self._main_window is not None:
            self._main_window.minimize()
        return {"ok": True}

    def window_toggle_maximize(self) -> dict[str, Any]:
        """切换主窗口最大化/还原状态。"""
        if self._main_window is None:
            return {"ok": False, "maximized": False}
        if self._maximized:
            self._main_window.restore()
            self._maximized = False
        else:
            self._main_window.maximize()
            self._maximized = True
        return {"ok": True, "maximized": self._maximized}

    def window_set_on_top(self, on_top: bool) -> dict[str, Any]:
        """切换主窗口 OS 级始终置顶状态。"""
        self._is_on_top = bool(on_top)
        if self._main_window is not None:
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

    def window_close(self) -> dict[str, Any]:
        """关闭桌面应用并清理全部独立工具窗口。"""
        with self._lock:
            tools = list(self._tool_windows.values())
            self._tool_windows.clear()
        for win in tools:
            try:
                win.destroy()
            except Exception:
                log.debug("销毁工具窗时忽略异常", exc_info=True)
        if self._main_window is not None:
            try:
                _save_window_geometry(
                    "main",
                    int(self._main_window.width or _DEFAULT_WIDTH),
                    int(self._main_window.height or _DEFAULT_HEIGHT),
                    int(self._main_window.x or 0),
                    int(self._main_window.y or 0),
                )
            except Exception:
                log.debug("保存主窗口几何失败", exc_info=True)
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
        """单实例复用打开 OS 级独立工具窗口，支持随时切换始终置顶。"""
        import webview

        safe_path = path if path.startswith("/") else f"/{path}"
        target_url = f"{self._base_url}{safe_path}"
        with self._lock:
            existing = self._tool_windows.get(key)
            if existing is not None:
                try:
                    existing.show()
                    existing.on_top = bool(on_top)
                    self._tool_on_top[key] = bool(on_top)
                    return {"ok": True, "reused": True, "key": key, "on_top": bool(on_top)}
                except Exception:
                    log.debug("复用工具窗失败，将重新创建: key=%s", key, exc_info=True)
                    self._tool_windows.pop(key, None)

        geom = _load_window_geometry(f"tool:{key}", int(width), int(height))
        win = webview.create_window(
            title=title,
            url=target_url,
            width=geom["width"],
            height=geom["height"],
            x=geom.get("x"),
            y=geom.get("y"),
            min_size=(420, 320),
            on_top=bool(on_top),
            js_api=self,
        )

        def _on_closed() -> None:
            with self._lock:
                self._tool_windows.pop(key, None)

        win.events.closed += _on_closed
        with self._lock:
            self._tool_windows[key] = win
            self._tool_on_top[key] = bool(on_top)
        return {"ok": True, "reused": False, "key": key, "on_top": bool(on_top)}

    def set_tool_on_top(self, key: str, on_top: bool) -> dict[str, Any]:
        """动态切换指定独立工具窗口的 OS 级始终置顶状态。"""
        with self._lock:
            win = self._tool_windows.get(key)
            self._tool_on_top[key] = bool(on_top)
        if win is None:
            return {"ok": False, "error": f"工具窗未打开: {key}"}
        win.on_top = bool(on_top)
        return {"ok": True, "key": key, "on_top": bool(on_top)}

    def close_tool_window(self, key: str) -> dict[str, Any]:
        """关闭指定独立工具窗口。"""
        with self._lock:
            win = self._tool_windows.pop(key, None)
        if win is not None:
            try:
                win.destroy()
            except Exception:
                log.debug("关闭工具窗失败: key=%s", key, exc_info=True)
        return {"ok": True, "key": key}

    def list_tool_windows(self) -> list[dict[str, Any]]:
        """列出当前存活的独立工具窗口及其置顶状态。"""
        with self._lock:
            return [{"key": k, "on_top": bool(self._tool_on_top.get(k, False))} for k in self._tool_windows]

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

    def _quit(_icon: Any, _item: Any) -> None:
        try:
            _icon.stop()
        except Exception:
            log.debug("停止托盘图标时忽略异常", exc_info=True)
        bridge.window_close()
        on_quit()

    menu = pystray.Menu(
        pystray.MenuItem("打开主窗口", _show_main, default=True),
        pystray.MenuItem("启动小助手 (置顶)", _open_launcher),
        pystray.MenuItem("采购小助手 (置顶)", _open_procurement),
        pystray.MenuItem("贸易购物车 (置顶)", _open_cart),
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
    geom = _load_window_geometry("main", _DEFAULT_WIDTH, _DEFAULT_HEIGHT)
    settings = load_settings()
    theme_id = str(settings.get("theme", "rhine-lab-dark"))
    bg_color = "#f3f0e8" if "light" in theme_id else "#0d1015"

    window = webview.create_window(
        title=_APP_TITLE,
        url=url,
        width=geom["width"],
        height=geom["height"],
        x=geom.get("x"),
        y=geom.get("y"),
        min_size=(_MIN_WIDTH, _MIN_HEIGHT),
        frameless=frameless,
        easy_drag=False,
        background_color=bg_color,
        js_api=bridge,
    )
    bridge.attach_main_window(window)
    tray_ref["icon"] = _start_tray_icon(bridge, on_quit=_final_quit)

    try:
        gui_backend = "edgechromium" if os.name == "nt" else None
        webview.start(debug=debug, gui=gui_backend, private_mode=False)
    finally:
        _final_quit()
    return True
