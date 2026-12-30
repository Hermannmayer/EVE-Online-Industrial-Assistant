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


def is_windows() -> bool:
    """判断当前是否运行在 Windows 平台（便于单测精准替身而不污染全局 os.name）。"""
    return os.name == "nt"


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


def launch_silent_installer(target: Path) -> None:
    """在 Windows 下以 Inno Setup 静默升级 + 自动重启参数启动安装包。"""
    if is_windows() and target.suffix.lower() == ".exe":
        creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        subprocess.Popen(
            [
                str(target),
                "/VERYSILENT",
                "/SUPPRESSMSGBOXES",
                "/NORESTART",
                "/SP-",
                "/CLOSEAPPLICATIONS",
                "/AUTOSTART",
            ],
            creationflags=creationflags,
            close_fds=True,
        )
        return
    open_path(target)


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
    message = ""
    if state.get("status") == "completed" and file_path is not None and file_path.is_file():
        ext_ok = file_path.suffix.lower() in _ALLOWED_INSTALLER_EXTENSIONS
        verified_ok = state.get("sha256_verified") is True
        if ext_ok and verified_ok:
            if silent:
                _launch(file_path)
            else:
                _open(file_path)
            return {
                "ok": True,
                "mode": "installer",
                "path": str(file_path),
                "dir": str(dl_dir),
                "silent": bool(silent),
            }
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
    return result


__all__ = [
    "find_verified_local_installer",
    "is_windows",
    "launch_silent_installer",
    "open_installer_or_dir_from_state",
    "open_path",
]
