"""极简本地桌面启动器：检查前端构建、自动探测空闲端口并启动 FastAPI 与独立应用窗口。"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

import uvicorn

from core.logger import log

_REPO_ROOT = Path(__file__).resolve().parent.parent
_WEB_DIR = _REPO_ROOT / "web"
_WEB_DIST_INDEX = _WEB_DIR / "dist" / "index.html"


def _find_available_port(host: str, preferred: int) -> int:
    """优先绑定 preferred 端口；被占用时顺延探测最多 20 个端口，最终回退系统分配端口。"""
    for port in range(preferred, preferred + 21):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, port))
                return int(sock.getsockname()[1])
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def _ensure_web_dist(*, rebuild: bool = False) -> None:
    """确保 `web/dist/index.html` 存在；缺失或指定 rebuild 时自动运行 npm 构建。"""
    if _WEB_DIST_INDEX.exists() and not rebuild:
        return
    npm_cmd = shutil.which("npm.cmd") if os.name == "nt" else None
    if not npm_cmd:
        npm_cmd = shutil.which("npm")
    if not npm_cmd:
        raise RuntimeError("未找到 npm，请先安装 Node.js 或手动构建 web/dist")
    if not (_WEB_DIR / "node_modules").exists():
        log.info("未检测到 web/node_modules，正在执行 npm install...")
        subprocess.run([npm_cmd, "install", "--no-audit", "--no-fund"], cwd=str(_WEB_DIR), check=True)
    log.info("正在构建 Web 前端 (web/dist)...")
    subprocess.run([npm_cmd, "run", "build"], cwd=str(_WEB_DIR), check=True)


def _find_app_browser() -> str | None:
    """探测支持 `--app=` 无地址栏窗口模式的 Chromium 浏览器可执行文件。"""
    candidates: list[str] = []
    if os.name == "nt":
        for name in ("msedge.exe", "chrome.exe"):
            found = shutil.which(name)
            if found:
                candidates.append(found)
        for env_key in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            base = os.environ.get(env_key)
            if not base:
                continue
            candidates.append(str(Path(base) / "Microsoft" / "Edge" / "Application" / "msedge.exe"))
            candidates.append(str(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"))
    else:
        for name in ("microsoft-edge", "google-chrome", "chromium", "chromium-browser"):
            found = shutil.which(name)
            if found:
                candidates.append(found)

    for exe in candidates:
        if exe and Path(exe).is_file():
            return exe
    return None


def _wait_until_ready(url: str, timeout_s: float = 10.0) -> bool:
    """轮询 `/api/health` 直到返回 200 或超时。"""
    health_url = f"{url.rstrip('/')}/api/health"
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=1.0) as resp:
                if resp.status == 200:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(0.2)
    return False


def _pid_is_alive(pid: int) -> bool:
    """检查父进程 PID 是否仍存活；Windows 使用 OpenProcess/STILL_ACTIVE。"""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return ctypes.get_last_error() == 5
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return int(code.value) == 259
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _start_parent_watchdog(
    parent_pid: int | None,
    server: Any,
    *,
    interval_s: float = 3.0,
) -> threading.Thread | None:
    """父进程消失后设置 uvicorn should_exit，触发应用正常收尾。"""
    if not parent_pid:
        return None

    def _watch() -> None:
        while not getattr(server, "should_exit", False):
            if not _pid_is_alive(int(parent_pid)):
                log.warning("Sidecar 父进程已退出，正在优雅关闭: parent_pid=%s", parent_pid)
                server.should_exit = True
                return
            time.sleep(max(0.05, float(interval_s)))

    thread = threading.Thread(target=_watch, daemon=True, name="eve-parent-watchdog")
    thread.start()
    return thread


def _cleanup_runtime() -> None:
    """关闭共享数据库连接与 DuckDB 只读连接，释放退出期文件锁。"""
    from services.infra.database_manager import get_db
    from services.storage.history_parquet_store import release_idle_duckdb

    get_db().close_all()
    release_idle_duckdb(force=True)


def _launch_app_window(url: str, *, use_browser_tab: bool = False) -> None:
    """在后台等待服务就绪后打开独立应用窗口或默认浏览器标签页。"""

    def _runner() -> None:
        _wait_until_ready(url)
        if not use_browser_tab:
            browser_exe = _find_app_browser()
            if browser_exe:
                try:
                    subprocess.Popen([browser_exe, f"--app={url}"])
                    return
                except OSError:
                    log.debug("独立窗口模式启动失败，回退默认浏览器", exc_info=True)
        webbrowser.open(url)

    threading.Thread(target=_runner, daemon=True).start()


def _build_parser() -> argparse.ArgumentParser:
    """构造桌面壳与 Sidecar 共用的命令行参数解析器。"""
    parser = argparse.ArgumentParser(description="EVE Online 工业助手 Web/Desktop 一键启动器")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=0, help="监听端口（默认 0，由系统分配空闲端口）")
    parser.add_argument("--token", default=None, help="可选一次性本地 API 鉴权令牌")
    parser.add_argument("--parent-pid", type=int, default=None, help="可选父进程 PID；消失后优雅退出")
    parser.add_argument("--rebuild", action="store_true", help="强制重新构建 web/dist 前端产物")
    parser.add_argument("--browser", action="store_true", help="使用默认浏览器标签页打开")
    parser.add_argument("--app-browser", action="store_true", help="使用 Edge/Chrome --app= 独立窗口而非 pywebview")
    parser.add_argument("--no-browser", action="store_true", help="仅启动后端服务，不自动打开任何窗口")
    parser.add_argument("--debug", action="store_true", help="开启 pywebview DevTools 调试模式")
    return parser


def main(argv: list[str] | None = None) -> None:
    """启动本地 FastAPI 服务、自动迁移数据库并打开桌面壳（或降级浏览器窗口）。"""
    args = _build_parser().parse_args(argv)

    from api.app import create_app
    from services.infra.schema_migrations import ensure_all_schemas

    _ensure_web_dist(rebuild=bool(args.rebuild))
    ensure_all_schemas()

    port = _find_available_port(str(args.host), int(args.port))
    url = f"http://{args.host}:{port}"
    print(json.dumps({"ready": True, "port": port}), flush=True)

    app = create_app(app_token=args.token)
    if args.no_browser:
        config = uvicorn.Config(app, host=str(args.host), port=port, log_level="info")
        server = uvicorn.Server(config)
        _start_parent_watchdog(args.parent_pid, server)
        try:
            server.run()
        finally:
            _cleanup_runtime()
        return

    if args.browser or args.app_browser:
        _launch_app_window(url, use_browser_tab=bool(args.browser))
        config = uvicorn.Config(app, host=str(args.host), port=port, log_level="info")
        server = uvicorn.Server(config)
        _start_parent_watchdog(args.parent_pid, server)
        try:
            server.run()
        finally:
            _cleanup_runtime()
        return

    config = uvicorn.Config(app, host=str(args.host), port=port, log_level="warning")
    server = uvicorn.Server(config)
    _start_parent_watchdog(args.parent_pid, server)
    api_thread = threading.Thread(target=server.run, daemon=True, name="eve-fastapi-server")
    api_thread.start()

    try:
        from desktop.shell import run_desktop_shell

        launched = run_desktop_shell(url, on_quit=lambda: setattr(server, "should_exit", True), debug=bool(args.debug))
        if not launched:
            _launch_app_window(url, use_browser_tab=False)
            while api_thread.is_alive():
                api_thread.join(timeout=0.5)
    finally:
        server.should_exit = True
        api_thread.join(timeout=3.0)
        _cleanup_runtime()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
