"""一键启动与调试脚本：支持 Electron 桌面、浏览器热重载、隔离环境与环境自检。"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
ELECTRON_DIR = ROOT / "desktop-electron"
FRESH_ENV_DIR = ROOT / "fresh_env"
FRESH_ENV_VAR = "EVE_ASSISTANT_APP_ROOT"
DEFAULT_API_PORT = 8765
DEFAULT_WEB_PORT = 5173
IS_WINDOWS = os.name == "nt"
_RESTART_REQUESTED = 75


@dataclass
class EnvTools:
    """本机开发工具链探测结果。"""

    uv: str | None
    node: str | None
    npm: str | None
    python_exe: Path


def _locate_tools() -> EnvTools:
    """探测 uv、node、npm 及虚拟环境 Python 解释器路径。"""
    npm_name = "npm.cmd" if IS_WINDOWS else "npm"
    python_exe = ROOT / ".venv" / ("Scripts/python.exe" if IS_WINDOWS else "bin/python")
    if not python_exe.is_file():
        python_exe = Path(sys.executable)
    return EnvTools(
        uv=shutil.which("uv"),
        node=shutil.which("node"),
        npm=shutil.which(npm_name) or shutil.which("npm"),
        python_exe=python_exe,
    )


def _port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    """检查指定本机 TCP 端口当前是否处于监听状态。"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((host, port)) == 0


def _find_pids_on_port(port: int) -> list[int]:
    """查询本机监听指定端口的进程 PID 列表（失败时返回空列表）。"""
    if IS_WINDOWS:
        cmd = [
            "powershell",
            "-NoProfile",
            "-Command",
            f"(Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue).OwningProcess | Sort-Object -Unique",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        return [int(line.strip()) for line in res.stdout.splitlines() if line.strip().isdigit()]
    if shutil.which("lsof"):
        res = subprocess.run(["lsof", "-ti", f"tcp:{port}"], capture_output=True, text=True, check=False)
        return [int(line.strip()) for line in res.stdout.splitlines() if line.strip().isdigit()]
    return []


def _wait_pid_exit(pid: int, timeout_s: float = 2.0) -> bool:
    """在 POSIX 上轮询等待指定 PID 退出，退出返回 True，超时返回 False。"""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            return False
        time.sleep(0.1)
    return False


def _kill_tree(pid: int, *, owned_session: bool = False) -> None:
    """终止指定 PID；仅对脚本自身 ``start_new_session=True`` 启动的子进程使用 ``killpg``。"""
    if pid <= 0:
        return
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/pid", str(pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        return
    if owned_session:
        try:
            pgid = os.getpgid(pid)
            os.killpg(pgid, signal.SIGTERM)
            if not _wait_pid_exit(pid, timeout_s=2.0):
                os.killpg(pgid, signal.SIGKILL)
        except OSError:
            pass
        return
    try:
        os.kill(pid, signal.SIGTERM)
        if not _wait_pid_exit(pid, timeout_s=2.0):
            os.kill(pid, signal.SIGKILL)
    except OSError:
        return


def _spawn(cmd: list[str], *, cwd: Path, env: dict[str, str], use_shell: bool = False) -> subprocess.Popen[bytes]:
    """启动子进程并创建独立进程组，便于退出时整体清理。"""
    if sys.platform == "win32":
        return subprocess.Popen(cmd, cwd=str(cwd), env=env, shell=use_shell)
    return subprocess.Popen(cmd, cwd=str(cwd), env=env, shell=use_shell, start_new_session=True)


def _wait_http(url: str, timeout_s: float = 35.0) -> bool:
    """轮询 URL 直到返回 2xx/3xx 或超时。"""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.5) as resp:
                if 200 <= resp.status < 400:
                    return True
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(0.3)
    return False


def _latest_mtime(root: Path, suffixes: tuple[str, ...]) -> float:
    """计算目录下匹配后缀文件的最新修改时间戳（目录缺失返回 0）。"""
    if not root.is_dir():
        return 0.0
    latest = 0.0
    for path in root.rglob("*"):
        if path.is_file() and path.suffix in suffixes:
            try:
                latest = max(latest, path.stat().st_mtime)
            except OSError:
                continue
    return latest


def _desktop_dev_separates_api_url() -> bool:
    """检测 desktop-electron/src/main.ts 是否已分离 pageUrl 与 apiBaseUrl。"""
    main_ts = ELECTRON_DIR / "src" / "main.ts"
    if not main_ts.is_file():
        return False
    return "apiBaseUrl" in main_ts.read_text(encoding="utf-8", errors="ignore")


def _ensure_npm_deps(project_dir: Path, tools: EnvTools) -> None:
    """若 node_modules 缺失则自动执行 npm ci（失败回退 npm install）。"""
    if (project_dir / "node_modules").is_dir():
        return
    if not tools.npm:
        raise RuntimeError(f"未找到 npm，请先安装 Node.js 22+（目录：{project_dir.name}）")
    print(f"[deps] 检测到 {project_dir.name}/node_modules 缺失，正在安装依赖...")
    cmd = (
        [tools.npm, "ci"]
        if (project_dir / "package-lock.json").is_file()
        else [tools.npm, "install", "--no-audit", "--no-fund"]
    )
    subprocess.run(cmd, cwd=str(project_dir), check=True)


def _ensure_web_build(tools: EnvTools, *, force: bool = False) -> None:
    """确保 web/dist 存在且不旧于 web/src；必要时自动构建。"""
    _ensure_npm_deps(WEB_DIR, tools)
    dist_index = WEB_DIR / "dist" / "index.html"
    src_mtime = max(
        _latest_mtime(WEB_DIR / "src", (".ts", ".tsx", ".css", ".json")),
        (WEB_DIR / "index.html").stat().st_mtime if (WEB_DIR / "index.html").is_file() else 0.0,
    )
    dist_mtime = dist_index.stat().st_mtime if dist_index.is_file() else 0.0
    if not force and dist_index.is_file() and dist_mtime >= src_mtime:
        return
    if not tools.npm:
        raise RuntimeError("未找到 npm，无法构建 web/dist")
    print("[build] 正在构建前端 web/dist ...")
    subprocess.run([tools.npm, "run", "build"], cwd=str(WEB_DIR), check=True)


def _ensure_electron_build(tools: EnvTools, *, force: bool = False) -> None:
    """确保 desktop-electron/dist/main.js 存在且不旧于 src/；必要时自动编译。"""
    _ensure_npm_deps(ELECTRON_DIR, tools)
    out_main = ELECTRON_DIR / "dist" / "main.js"
    src_mtime = _latest_mtime(ELECTRON_DIR / "src", (".ts",))
    out_mtime = out_main.stat().st_mtime if out_main.is_file() else 0.0
    if not force and out_main.is_file() and out_mtime >= src_mtime:
        return
    if not tools.npm:
        raise RuntimeError("未找到 npm，无法编译 Electron 壳")
    print("[build] 正在编译 Electron 壳 desktop-electron/dist ...")
    subprocess.run([tools.npm, "run", "build"], cwd=str(ELECTRON_DIR), check=True)


def _prepare_env(*, fresh: bool, keep: bool, token: str | None = None) -> tuple[dict[str, str], str]:
    """构造子进程环境变量；fresh 模式将 EVE_ASSISTANT_APP_ROOT 指向 fresh_env 隔离目录。"""
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    existing_py_path = env.get("PYTHONPATH", "")
    root_str = str(ROOT)
    parts = [p for p in existing_py_path.split(os.pathsep) if p and p != root_str]
    env["PYTHONPATH"] = os.pathsep.join([root_str, *parts])
    if fresh or keep:
        resolved = FRESH_ENV_DIR.resolve()
        if resolved.parent != ROOT.resolve() or resolved.name != "fresh_env":
            raise RuntimeError(f"拒绝清理非预期目录: {resolved}")
        if fresh and not keep and resolved.exists():
            print(f"[fresh] 清空隔离目录: {resolved}")
            shutil.rmtree(resolved)
        resolved.mkdir(parents=True, exist_ok=True)
        env[FRESH_ENV_VAR] = str(resolved)
        root_label = f"{resolved} (隔离模拟开箱)"
    else:
        root_label = str(ROOT) + " (当前仓库真实数据)"
    if token:
        env["EVE_APP_TOKEN"] = token
    return env, root_label


def _guard_port(port: int, *, label: str, kill_port: bool) -> bool:
    """检查端口占用；若占用则按参数或用户确认清理旧进程，返回是否可继续启动。"""
    if not _port_in_use(port):
        return True
    pids = _find_pids_on_port(port)
    pid_text = ", ".join(str(p) for p in pids) if pids else "未知 PID"
    print(f"[port] 端口 {port} ({label}) 已被占用（PID: {pid_text}）。")
    if not pids:
        return False
    should_kill = kill_port
    if not should_kill and sys.stdin.isatty():
        answer = input(f"  是否结束上述占用端口 {port} 的进程？[y/N]: ").strip().lower()
        should_kill = answer in {"y", "yes"}
    if not should_kill:
        print("[port] 已取消启动。可用 --kill-port 自动清理，或用 --port 更换端口。")
        return False
    for pid in pids:
        _kill_tree(pid, owned_session=False)
    time.sleep(0.8)
    return not _port_in_use(port)


def _wait_ports_released(ports: list[int], timeout_s: float = 2.0) -> bool:
    """热重启杀进程后短暂轮询等待端口释放，全部释放返回 True，超时返回 False。"""
    unique_ports = [p for p in dict.fromkeys(ports) if p > 0]
    if not unique_ports:
        return True
    deadline = time.monotonic() + max(0.0, timeout_s)
    while True:
        if not any(_port_in_use(port) for port in unique_ports):
            return True
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.1)


def _print_banner(mode: str, root_label: str, lines: list[str], *, allow_restart: bool = False) -> None:
    """输出统一的启动信息横幅。"""
    print("=" * 64)
    print(f"  EVE Online 商人助手 · 一键调试启动器  [{mode}]")
    print(f"  数据根: {root_label}")
    for line in lines:
        print(f"  {line}")
    if allow_restart and IS_WINDOWS and sys.stdin.isatty():
        print("  运行中按 [r] 一键热重启，按 [q] 或 Ctrl+C 停止")
    else:
        print("  按 Ctrl+C 优雅停止全部子进程")
    print("=" * 64)


def _poll_console_hotkey() -> str | None:
    """非阻塞轮询 Windows 控制台热键（r=重启, q=停止），非 Windows/非 TTY 返回 None。"""
    if not IS_WINDOWS or not sys.stdin.isatty():
        return None
    import msvcrt

    if not msvcrt.kbhit():
        return None
    ch = msvcrt.getwch()
    if ch in ("\x00", "\xe0"):
        if msvcrt.kbhit():
            msvcrt.getwch()
        return None
    low = ch.lower()
    if low == "r":
        return "restart"
    if low == "q":
        return "quit"
    return None


def _monitor_processes(
    procs: list[tuple[str, subprocess.Popen[bytes]]],
    *,
    allow_restart: bool = False,
) -> int:
    """阻塞守护子进程列表；任意主进程退出、热键触发或收到中断时清理整棵进程树。"""
    try:
        while True:
            if allow_restart:
                action = _poll_console_hotkey()
                if action == "restart":
                    print("\n[restart] 收到按键 r，正在停止旧进程并重新启动...")
                    return _RESTART_REQUESTED
                if action == "quit":
                    print("\n[stop] 收到按键 q，正在停止全部调试进程...")
                    return 0
            for name, proc in procs:
                code = proc.poll()
                if code is not None:
                    print(f"[exit] 进程 {name} 已退出 (code={code})，正在清理其余进程...")
                    return int(code)
            time.sleep(0.3)
    except KeyboardInterrupt:
        print("\n[stop] 收到 Ctrl+C，正在停止全部调试进程...")
        return 0
    finally:
        for _, proc in reversed(procs):
            if proc.poll() is None:
                _kill_tree(proc.pid, owned_session=True)


def _run_electron(args: argparse.Namespace, tools: EnvTools) -> int:
    """启动 Electron 桌面调试模式（自动判定走真 Sidecar 还是 Vite 热重载）。"""
    env, root_label = _prepare_env(fresh=args.fresh, keep=args.keep)
    _ensure_electron_build(tools, force=args.rebuild)
    electron_cmd = ELECTRON_DIR / "node_modules" / ".bin" / ("electron.cmd" if IS_WINDOWS else "electron")
    if not electron_cmd.is_file():
        raise RuntimeError(f"未找到 Electron 可执行文件: {electron_cmd}")
    env.setdefault("EVE_PYTHON", str(tools.python_exe))

    hot_supported = _desktop_dev_separates_api_url()
    use_hot = bool(args.hot)
    if use_hot and not hot_supported:
        print("[warn] 当前 main 分支的 desktop-electron/src/main.ts 尚未分离 apiBaseUrl，")
        print("       直接跑 --dev 会导致前端请求打向 Vite(5173) 而不是 Sidecar 动态端口。")
        print("       已保留你指定的 --hot；如需正常联调建议使用默认 electron 模式或 web 模式。")

    allow_restart = bool(getattr(args, "_allow_restart", False))
    if use_hot:
        _ensure_npm_deps(WEB_DIR, tools)
        if not _guard_port(args.web_port, label="Vite", kill_port=args.kill_port):
            return 1
        _print_banner(
            "Electron + Vite 热重载",
            root_label,
            [f"前端 Vite: http://127.0.0.1:{args.web_port}", "后端 Sidecar: 由 Electron 动态端口拉起"],
            allow_restart=allow_restart,
        )
        proc = _spawn([str(tools.npm), "run", "dev"], cwd=ELECTRON_DIR, env=env)
        return _monitor_processes([("electron-dev", proc)], allow_restart=allow_restart)

    _ensure_web_build(tools, force=args.rebuild)
    hint = (
        "（检测到已支持热重载分离，可加 --hot 开启 HMR）"
        if hot_supported
        else "（直连 Sidecar 动态端口，等同发版行为；改前端请用 web 模式或加 --rebuild）"
    )
    _print_banner("Electron 桌面调试", root_label, [f"模式说明: {hint}"], allow_restart=allow_restart)
    proc = _spawn([str(electron_cmd), "."], cwd=ELECTRON_DIR, env=env)
    return _monitor_processes([("electron", proc)], allow_restart=allow_restart)


def _run_web(args: argparse.Namespace, tools: EnvTools) -> int:
    """启动浏览器热重载调试模式（FastAPI 固定端口 + Vite HMR 代理）。"""
    env, root_label = _prepare_env(fresh=args.fresh, keep=args.keep)
    _ensure_npm_deps(WEB_DIR, tools)
    if not _guard_port(args.port, label="FastAPI 后端", kill_port=args.kill_port):
        return 1
    if not _guard_port(args.web_port, label="Vite 前端", kill_port=args.kill_port):
        return 1

    procs: list[tuple[str, subprocess.Popen[bytes]]] = []
    api_cmd = [str(tools.python_exe), "api/server.py", "--host", "127.0.0.1", "--port", str(args.port)]
    web_cmd = [str(tools.npm), "run", "dev", "--", "--host", "127.0.0.1", "--port", str(args.web_port), "--strictPort"]
    try:
        print(f"[start] 启动 FastAPI 后端 (127.0.0.1:{args.port}) ...")
        api_proc = _spawn(api_cmd, cwd=ROOT, env=env)
        procs.append(("fastapi", api_proc))
        if not _wait_http(f"http://127.0.0.1:{args.port}/api/health", timeout_s=40.0):
            print("[error] 后端健康检查超时，请检查上方错误输出。")
            return 1
        print(f"[start] 启动 Vite 开发服务器 (127.0.0.1:{args.web_port}) ...")
        web_proc = _spawn(web_cmd, cwd=WEB_DIR, env=env)
        procs.append(("vite", web_proc))
        if not _wait_http(f"http://127.0.0.1:{args.web_port}/", timeout_s=30.0):
            print("[error] Vite 启动超时。")
            return 1
        web_url = f"http://127.0.0.1:{args.web_port}"
        if args.port != DEFAULT_API_PORT:
            print(f"[warn] 当前后端端口为 {args.port}，而 web/vite.config.ts 默认代理到 {DEFAULT_API_PORT}。")
        allow_restart = bool(getattr(args, "_allow_restart", False))
        _print_banner(
            "Web 浏览器热重载",
            root_label,
            [
                f"前端界面: {web_url}",
                f"API 文档: http://127.0.0.1:{args.port}/docs",
                f"健康检查: http://127.0.0.1:{args.port}/api/health",
            ],
            allow_restart=allow_restart,
        )
        if not args.no_browser:
            webbrowser.open(web_url)
        return _monitor_processes(procs, allow_restart=allow_restart)
    finally:
        for _, proc in reversed(procs):
            if proc.poll() is None:
                _kill_tree(proc.pid, owned_session=True)


def _run_api(args: argparse.Namespace, tools: EnvTools) -> int:
    """仅启动 FastAPI 后端，便于 Swagger 或外部脚本调试。"""
    env, root_label = _prepare_env(fresh=args.fresh, keep=args.keep)
    if not _guard_port(args.port, label="FastAPI 后端", kill_port=args.kill_port):
        return 1
    api_cmd = [str(tools.python_exe), "api/server.py", "--host", "127.0.0.1", "--port", str(args.port)]
    if args.token:
        api_cmd.extend(["--token", str(args.token)])
    allow_restart = bool(getattr(args, "_allow_restart", False))
    _print_banner(
        "仅后端 API",
        root_label,
        [
            f"API 基址: http://127.0.0.1:{args.port}",
            f"Swagger:  http://127.0.0.1:{args.port}/docs",
            f"健康检查: http://127.0.0.1:{args.port}/api/health",
            f"鉴权令牌: {'已启用' if args.token else '未启用（便于浏览器调试）'}",
        ],
        allow_restart=allow_restart,
    )
    proc = _spawn(api_cmd, cwd=ROOT, env=env)
    return _monitor_processes([("fastapi", proc)], allow_restart=allow_restart)


def _run_check(tools: EnvTools) -> int:
    """执行环境自检与关键静态检查（不修改仓库文件）。"""
    print("=" * 64)
    print("  EVE Online 商人助手 · 环境与静态检查")
    print("=" * 64)
    print(f"Python:   {tools.python_exe}")
    print(f"uv:       {tools.uv or '缺失'}")
    print(f"node:     {tools.node or '缺失'}")
    print(f"npm:      {tools.npm or '缺失'}")
    print(f"web deps: {'已安装' if (WEB_DIR / 'node_modules').is_dir() else '缺失'}")
    print(f"web dist: {'已构建' if (WEB_DIR / 'dist' / 'index.html').is_file() else '缺失'}")
    print(f"el deps:  {'已安装' if (ELECTRON_DIR / 'node_modules').is_dir() else '缺失'}")
    print(f"el dist:  {'已构建' if (ELECTRON_DIR / 'dist' / 'main.js').is_file() else '缺失'}")
    print(
        f"Electron dev API 分离修复: {'已具备' if _desktop_dev_separates_api_url() else '未合入（electron 模式自动改走真 Sidecar）'}"
    )
    print()

    checks: list[tuple[str, list[str], Path]] = [
        ("版本一致性", [str(tools.python_exe), "scripts/check_version.py"], ROOT),
        ("Ruff 代码检查", [str(tools.uv or "uv"), "run", "ruff", "check", "."], ROOT),
    ]
    if tools.npm and (WEB_DIR / "node_modules").is_dir():
        npx = shutil.which("npx.cmd" if IS_WINDOWS else "npx") or shutil.which("npx")
        if npx:
            checks.append(("Web TypeScript", [npx, "tsc", "--noEmit"], WEB_DIR))
    if tools.npm and (ELECTRON_DIR / "node_modules").is_dir():
        checks.append(("Electron TypeScript", [tools.npm, "run", "typecheck"], ELECTRON_DIR))

    failed: list[str] = []
    for label, cmd, cwd in checks:
        print(f"--- [{label}] ---", flush=True)
        res = subprocess.run(cmd, cwd=str(cwd), check=False)
        if res.returncode != 0:
            failed.append(label)
    print()
    if failed:
        print(f"[check] 失败项: {', '.join(failed)}")
        return 1
    print("[check] 全部通过。")
    return 0


def _run_build(tools: EnvTools) -> int:
    """强制重新构建 web/dist 与 desktop-electron/dist。"""
    _ensure_web_build(tools, force=True)
    _ensure_electron_build(tools, force=True)
    print("[build] 前端与 Electron 壳均已构建完成。")
    return 0


def _interactive_choice() -> str | None:
    """无参数运行时展示交互菜单，返回选中的模式名；退出返回 None。"""
    print("=" * 64)
    print("  EVE Online 商人助手 · 一键启动与调试")
    print("=" * 64)
    print("  [1] Electron 桌面调试（推荐：自动增量构建，等同发版链路）")
    print("  [2] Web 浏览器热重载（Vite HMR + FastAPI，改前端即时刷新）")
    print("  [3] 全新开箱模拟（Electron + 清空 fresh_env 隔离数据）")
    print("  [4] 仅启动后端 API（http://127.0.0.1:8765/docs）")
    print("  [5] 环境与静态检查（version / ruff / tsc）")
    print("  [6] 重新构建前端与 Electron 壳（web/dist + desktop-electron/dist）")
    print("  [0] 退出")
    print("=" * 64)
    choice = input("请输入选项 [默认 1]: ").strip() or "1"
    mapping = {
        "1": "electron",
        "2": "web",
        "3": "fresh",
        "4": "api",
        "5": "check",
        "6": "build",
        "0": None,
    }
    if choice not in mapping:
        print(f"无效选项: {choice}")
        return None
    return mapping[choice]


def _build_parser() -> argparse.ArgumentParser:
    """构建命令行参数解析器。"""
    parser = argparse.ArgumentParser(description="EVE Online 商人助手一键启动与调试脚本")
    parser.add_argument(
        "mode",
        nargs="?",
        choices=("electron", "web", "fresh", "api", "check", "build"),
        help="启动模式；省略时进入交互菜单",
    )
    parser.add_argument("--fresh", action="store_true", help="使用 fresh_env 隔离目录并清空重建（模拟首次开箱）")
    parser.add_argument("--keep", action="store_true", help="使用 fresh_env 隔离目录但保留数据（模拟二次启动）")
    parser.add_argument("--rebuild", action="store_true", help="启动前强制重新构建前端与 Electron 壳")
    parser.add_argument("--hot", action="store_true", help="Electron 模式下强制走 Vite 热重载（--dev）")
    parser.add_argument("--no-browser", action="store_true", help="Web 模式下不自动打开浏览器")
    parser.add_argument("--port", type=int, default=DEFAULT_API_PORT, help=f"后端 API 端口（默认 {DEFAULT_API_PORT}）")
    parser.add_argument("--web-port", type=int, default=DEFAULT_WEB_PORT, help=f"Vite 端口（默认 {DEFAULT_WEB_PORT}）")
    parser.add_argument("--token", default=None, help="仅后端 API 模式可选 X-App-Token")
    parser.add_argument("--kill-port", action="store_true", help="端口被占用时自动结束旧进程")
    return parser


def _post_run_prompt(last_mode: str, exit_code: int) -> str:
    """交互模式下运行结束后询问下一步动作：restart / menu / quit。"""
    try:
        raw = input(
            f"\n[done] 已退出 (code={exit_code})。按 [回车] 立刻重启 [{last_mode}]，输入 [m] 返回菜单，输入 [q] 退出: "
        )
    except (EOFError, KeyboardInterrupt):
        return "quit"
    ans = raw.strip().lower()
    if ans == "":
        return "restart"
    if ans in {"m", "menu"}:
        return "menu"
    if ans in {"q", "quit", "exit"}:
        return "quit"
    return "menu"


def _mode_ports(mode: str, args: argparse.Namespace) -> list[int]:
    """返回指定运行模式占用的本机端口列表，供热重启后等待端口释放。"""
    if mode == "web":
        return [int(args.port), int(args.web_port)]
    if mode == "api":
        return [int(args.port)]
    if mode in ("electron", "fresh") and getattr(args, "hot", False):
        return [int(args.web_port)]
    return []


def _dispatch_mode(mode: str, args: argparse.Namespace, tools: EnvTools) -> int:
    """按模式名分发到对应运行或检查函数（使用局部 effective_fresh，不篡改 args.fresh）。"""
    effective_fresh = True if mode == "fresh" else bool(args.fresh)
    run_args = argparse.Namespace(**vars(args))
    run_args.fresh = effective_fresh
    if mode in ("fresh", "electron"):
        return _run_electron(run_args, tools)
    if mode == "web":
        return _run_web(run_args, tools)
    if mode == "api":
        return _run_api(run_args, tools)
    if mode == "check":
        return _run_check(tools)
    if mode == "build":
        return _run_build(tools)
    return 1


def main(argv: list[str] | None = None) -> int:
    """解析参数并分发到对应启动或检查流程。"""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(errors="replace")
    args = _build_parser().parse_args(argv)
    tools = _locate_tools()
    if args.mode is None and sys.stdin.isatty():
        args._allow_restart = True
        mode = _interactive_choice()
        if mode is None:
            return 0
        while True:
            code = _dispatch_mode(mode, args, tools)
            if code == _RESTART_REQUESTED:
                _wait_ports_released(_mode_ports(mode, args), timeout_s=2.0)
                print()
                continue
            nxt = _post_run_prompt(mode, code)
            if nxt == "restart":
                print()
                continue
            if nxt == "menu":
                print()
                mode = _interactive_choice()
                if mode is None:
                    return 0
                continue
            return 0

    mode = args.mode if args.mode is not None else "check"
    return _dispatch_mode(mode, args, tools)


if __name__ == "__main__":
    raise SystemExit(main())
