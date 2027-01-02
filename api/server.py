"""Electron Sidecar 后端启动器：动态端口握手、本地令牌鉴权、父进程看门狗与优雅收尾。"""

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
from pathlib import Path
from typing import Any

import uvicorn

from core.logger import log

_REPO_ROOT = Path(__file__).resolve().parent.parent
_WEB_DIR = _REPO_ROOT / "web"
_WEB_DIST_INDEX = _WEB_DIR / "dist" / "index.html"


def _bind_listen_socket(host: str, preferred: int) -> socket.socket:
    """绑定并监听 TCP 端口；preferred 被占用时顺延探测最多 20 个端口，最终回退系统分配端口。"""
    candidates = [*range(preferred, preferred + 21), 0] if preferred else [0]
    last_error: OSError | None = None
    for port in candidates:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind((host, port))
            sock.listen(2048)
            return sock
        except OSError as exc:
            last_error = exc
            sock.close()
    raise OSError(f"无法为 {host} 绑定可用端口") from last_error


def _ensure_web_dist(*, rebuild: bool = False) -> None:
    """确保 `web/dist/index.html` 存在；打包态或缺失 `package.json` 时直接报错，绝不调用 npm。"""
    from core.paths import is_frozen

    if _WEB_DIST_INDEX.exists() and not rebuild:
        return
    if is_frozen() or not (_WEB_DIR / "package.json").exists():
        raise RuntimeError(
            "未检测到 web/dist 前端构建产物；当前为打包态或缺少 web/package.json，无法自动执行 npm 构建。"
        )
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
    """退出收尾：先取消活跃 AI 流与后台任务、停止调度器，再关闭共享数据库与 DuckDB 只读连接。"""
    from api.jobs import get_job_manager
    from api.routes.ai._common import _ACTIVE_CANCELS, _CANCEL_LOCK
    from api.scheduler import get_scheduler
    from services.infra.database_manager import get_db
    from services.storage.history_parquet_store import release_idle_duckdb

    with _CANCEL_LOCK:
        active_cancels = list(_ACTIVE_CANCELS.values())
    for cancel_event in active_cancels:
        cancel_event.set()

    get_scheduler().stop(timeout=3.0)
    drained = get_job_manager().shutdown(wait=True, cancel_futures=True)

    if drained is not False:
        try:
            get_db().checkpoint_all("TRUNCATE")
        except Exception:
            log.debug("退出前 WAL checkpoint 失败", exc_info=True)
    get_db().close_all()
    release_idle_duckdb(force=True)


def _announce_ready(port: int) -> None:
    """向 stdout 输出单行 ready JSON 并立即 flush，供 Electron 主进程解析握手。"""
    print(json.dumps({"ready": True, "port": port}), flush=True)


class _ReadyServer(uvicorn.Server):
    """在监听 socket 被 uvicorn 接管且 startup 完成后才输出 ready JSON 的 Server。"""

    def __init__(self, config: uvicorn.Config, *, port: int) -> None:
        super().__init__(config)
        self._announce_port = port

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        """先完成 lifespan 启动与监听 socket 接管，再输出 ready JSON。"""
        await super().startup(sockets=sockets)
        _announce_ready(self._announce_port)


def _build_parser() -> argparse.ArgumentParser:
    """构造 Sidecar 命令行参数解析器。"""
    parser = argparse.ArgumentParser(description="EVE Online 商人助手 FastAPI Sidecar")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=0, help="监听端口（默认 0，由系统分配空闲端口）")
    parser.add_argument("--token", default=None, help="可选一次性本地 API 鉴权令牌")
    parser.add_argument("--parent-pid", type=int, default=None, help="可选父进程 PID；消失后优雅退出")
    parser.add_argument("--rebuild", action="store_true", help="强制重新构建 web/dist 前端产物")
    return parser


class _EarlyShutdownProxy:
    """在 uvicorn.Server 创建前接收看门狗退出信号，绑定后立即透传至 server.should_exit。"""

    def __init__(self) -> None:
        self._exit = False
        self._server: Any = None

    def attach(self, server: Any) -> None:
        self._server = server
        if self._exit:
            server.should_exit = True

    @property
    def should_exit(self) -> bool:
        return bool(self._server.should_exit) if self._server is not None else self._exit

    @should_exit.setter
    def should_exit(self, value: bool) -> None:
        flag = bool(value)
        self._exit = flag
        if self._server is not None:
            self._server.should_exit = flag


def main(argv: list[str] | None = None) -> None:
    """启动本地 FastAPI Sidecar、先启父进程看门狗再迁移数据库、输出就绪 JSON 并阻塞服务。"""
    args = _build_parser().parse_args(argv)
    env_token = os.environ.pop("EVE_API_TOKEN", None)
    effective_token = args.token if args.token else (env_token or None)
    from api.app import create_app
    from services.infra.schema_migrations import ensure_all_schemas

    watchdog_proxy = _EarlyShutdownProxy()
    _start_parent_watchdog(args.parent_pid, watchdog_proxy)
    _ensure_web_dist(rebuild=bool(args.rebuild))
    if watchdog_proxy.should_exit:
        return
    ensure_all_schemas()
    if watchdog_proxy.should_exit:
        return
    sock = _bind_listen_socket(str(args.host), int(args.port))
    try:
        app = create_app(app_token=effective_token)
        port = int(sock.getsockname()[1])
        config = uvicorn.Config(
            app,
            host=str(args.host),
            port=port,
            log_level="warning",
            access_log=False,
            timeout_graceful_shutdown=1,
        )
        server = _ReadyServer(config, port=port)
        watchdog_proxy.attach(server)

        def _request_shutdown() -> None:
            from api.events import get_broadcaster

            get_broadcaster().shutdown()
            server.should_exit = True

        app.state.request_shutdown = _request_shutdown
        try:
            server.run(sockets=[sock])
        finally:
            _cleanup_runtime()
    finally:
        sock.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
