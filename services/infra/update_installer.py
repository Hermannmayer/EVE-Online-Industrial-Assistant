"""更新安装包本地校验与静默/交互式启动工具（零循环依赖）。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from core.logger import log
from services.infra import update_common as _uc

_ALLOWED_INSTALLER_EXTENSIONS = {".exe", ".msi", ".dmg", ".pkg", ".AppImage", ".deb", ".rpm", ".zip"}
_INNO_APP_UNINSTALL_KEY = (
    r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{7E8C3A41-9F6B-4D2E-B1F0-8A2C5D9E4F12}_is1"
)


def is_windows() -> bool:
    """判断当前是否运行在 Windows 平台（便于单测精准替身而不污染全局 os.name）。"""
    return os.name == "nt"


def detect_install_location() -> Path | None:
    """读取当前已安装目录（优先注册表 InstallLocation，其次运行态可执行文件目录）。"""
    if not is_windows():
        return None
    try:
        import winreg

        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for view in (0, getattr(winreg, "KEY_WOW64_64KEY", 0), getattr(winreg, "KEY_WOW64_32KEY", 0)):
                try:
                    with winreg.OpenKey(hive, _INNO_APP_UNINSTALL_KEY, 0, winreg.KEY_READ | view) as key:
                        raw, _ = winreg.QueryValueEx(key, "InstallLocation")
                        loc = str(raw or "").strip().strip('"')
                        if loc:
                            return Path(loc)
                except OSError:
                    continue
    except ImportError:
        return None
    return None


def _normalize_win_path_for_prefix(raw: str) -> str:
    """将 Windows/POSIX 路径统一归一化为小写正斜杠前缀形式（兼容 Linux CI 单元测试）。"""
    normalized = str(raw or "").strip().replace("\\", "/")
    while "//" in normalized:
        normalized = normalized.replace("//", "/")
    return normalized.rstrip("/").lower()


def is_protected_system_dir(path: Path) -> bool:
    """判断安装目录是否位于受保护系统目录（如 Program Files）。"""
    norm = _normalize_win_path_for_prefix(str(path))
    protected_envs = (
        os.environ.get("ProgramFiles", r"C:\Program Files"),
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        os.environ.get("ProgramW6432", ""),
        os.environ.get("SystemRoot", r"C:\Windows"),
    )
    for raw_root in protected_envs:
        if not raw_root:
            continue
        root = _normalize_win_path_for_prefix(raw_root)
        if norm == root or norm.startswith(root + "/"):
            return True
    return False


def open_path(target: Path) -> None:
    """使用操作系统默认程序打开文件或目录。"""
    if is_windows():
        creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen(
            ["explorer.exe", str(target)],
            creationflags=creationflags,
            close_fds=True,
        )
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])


def launch_silent_installer(target: Path, *, install_dir: Path | None = None) -> dict[str, Any]:
    """在 Windows 下启动 Inno Setup 安装包；受保护目录改用交互安装并传 /DIR= 防分裂双装。"""
    if is_windows() and target.suffix.lower() == ".exe":
        creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        resolved_dir = install_dir if install_dir is not None else detect_install_location()
        if resolved_dir is not None and is_protected_system_dir(resolved_dir):
            args = [str(target), f"/DIR={resolved_dir}", "/CLOSEAPPLICATIONS", "/AUTOSTART"]
            subprocess.Popen(args, creationflags=creationflags, close_fds=True)
            return {"silent": False, "interactive_fallback": True, "install_dir": str(resolved_dir)}
        args = [
            str(target),
            "/VERYSILENT",
            "/SUPPRESSMSGBOXES",
            "/NORESTART",
            "/SP-",
            "/CLOSEAPPLICATIONS",
            "/AUTOSTART",
        ]
        if resolved_dir is not None:
            args.append(f"/DIR={resolved_dir}")
        subprocess.Popen(args, creationflags=creationflags, close_fds=True)
        return {"silent": True, "interactive_fallback": False, "install_dir": str(resolved_dir or "")}
    open_path(target)
    return {"silent": False, "interactive_fallback": False, "install_dir": ""}


def find_verified_local_installer(
    target_path: Path,
    expected_sha256: str,
    expected_size: int,
) -> tuple[bool, str]:
    """核验本地是否已存在大小与 SHA-256 完全匹配的目标安装包。"""
    if not expected_sha256 or not target_path.is_file():
        return False, ""
    try:
        actual_size = target_path.stat().st_size
        if expected_size > 0 and actual_size != expected_size:
            return False, ""
        actual_sha = _uc.compute_file_sha256(target_path)
    except OSError:
        log.debug("核验本地已下载安装包失败: %s", target_path, exc_info=True)
        return False, ""
    if actual_sha == expected_sha256.lower():
        return True, actual_sha
    return False, ""


def open_installer_or_dir_from_state(
    state: dict[str, Any],
    *,
    dir_only: bool = False,
    silent: bool = False,
    allow_silent: bool = True,
    downloads_dir_fn: Any | None = None,
    open_path_fn: Any | None = None,
    silent_launch_fn: Any | None = None,
) -> dict[str, Any]:
    """根据当前下载状态安全打开已校验安装包或仅打开 ``downloads/`` 目录。"""
    _open = open_path_fn or open_path
    _launch = silent_launch_fn or launch_silent_installer
    file_path = Path(state["file_path"]) if state.get("file_path") else None
    dl_dir = downloads_dir_fn() if downloads_dir_fn is not None else _uc.downloads_dir()
    dl_dir.mkdir(parents=True, exist_ok=True)

    if dir_only:
        _open(dl_dir)
        return {"ok": True, "mode": "directory", "path": str(dl_dir), "dir": str(dl_dir), "silent": False}

    unverified = False
    downgraded = False
    message = ""
    if state.get("status") == "completed" and file_path is not None and file_path.is_file():
        ext_ok = file_path.suffix.lower() in _ALLOWED_INSTALLER_EXTENSIONS
        verified_ok = state.get("sha256_verified") is True
        if ext_ok and verified_ok:
            if silent and not allow_silent:
                downgraded = True
                message = "更新清单仅来自单一第三方镜像，已禁止自动静默安装并仅打开下载目录"
            elif silent:
                launch_meta = _launch(file_path)
                actual_silent = bool(launch_meta.get("silent", True)) if isinstance(launch_meta, dict) else True
                res: dict[str, Any] = {
                    "ok": True,
                    "mode": "installer",
                    "path": str(file_path),
                    "dir": str(dl_dir),
                    "silent": actual_silent,
                }
                if isinstance(launch_meta, dict) and launch_meta.get("interactive_fallback"):
                    res["message"] = "检测到安装目录位于受保护系统目录，已切换为交互式原地升级"
                return res
            else:
                _open(file_path)
                return {
                    "ok": True,
                    "mode": "installer",
                    "path": str(file_path),
                    "dir": str(dl_dir),
                    "silent": False,
                }
        else:
            unverified = True
            message = (
                "安装包未通过 SHA-256 校验，出于安全原因仅打开所在目录"
                if not verified_ok
                else "安装包扩展名不在允许列表中，出于安全原因仅打开所在目录"
            )

    _open(dl_dir)
    result: dict[str, Any] = {
        "ok": True,
        "mode": "directory",
        "path": str(dl_dir),
        "dir": str(dl_dir),
        "silent": False,
    }
    if unverified:
        result["unverified"] = True
        result["message"] = message
    elif downgraded:
        result["silent_blocked"] = True
        result["message"] = message
    return result


__all__ = [
    "detect_install_location",
    "find_verified_local_installer",
    "is_protected_system_dir",
    "is_windows",
    "launch_silent_installer",
    "open_installer_or_dir_from_state",
    "open_path",
]
