"""精简版 SurveyKing 应用更新检测与安装包下载服务。

职责：
1. 从 ``pyproject.toml`` 解析当前版本（回退 ``0.28.4``）。
2. 双源检测更新：优先请求 ``update_manifest_url`` 指向的 ``update.json``，
   失败时自动回退 GitHub Releases API；内置 12 小时内存节流缓存（``force=True`` 绕过）。
3. 支持 ``update_mirror_prefix`` 国内加速镜像前缀拼接（避免重复拼接）。
4. 后台线程流式下载安装包到项目 ``downloads/`` 目录，支持可选 SHA256 校验，
   并提供下载进度查询与打开安装包/目录能力。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.logger import log
from core.paths import app_root
from services.infra import user_settings

__all__ = [
    "DEFAULT_VERSION",
    "GITHUB_RELEASES_API_URL",
    "UPDATE_CACHE_TTL_SECONDS",
    "check_for_update",
    "downloads_dir",
    "get_current_version",
    "get_download_status",
    "open_installer_or_dir",
    "start_download",
]

DEFAULT_VERSION = "0.28.4"
GITHUB_RELEASES_API_URL = "https://api.github.com/repos/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest"
UPDATE_CACHE_TTL_SECONDS = 12 * 3600
_REQUEST_TIMEOUT_SECONDS = 15.0
_DOWNLOAD_TIMEOUT_SECONDS = 60.0
_DOWNLOAD_CHUNK_SIZE = 256 * 1024
_USER_AGENT = "EVE-Online-Industrial-Assistant-Updater/1.0"

_CACHE_LOCK = threading.Lock()
_LAST_CHECK_TS: float = 0.0
_LAST_CHECK_RESULT: dict[str, Any] | None = None

_DL_LOCK = threading.Lock()
_DL_THREAD: threading.Thread | None = None
_DL_STATE: dict[str, Any] = {
    "status": "idle",
    "filename": "",
    "url": "",
    "file_path": "",
    "downloaded_bytes": 0,
    "total_bytes": 0,
    "progress_pct": 0.0,
    "sha256_expected": "",
    "sha256_actual": "",
    "sha256_verified": None,
    "error": "",
    "started_at": "",
    "finished_at": "",
}


def downloads_dir() -> Path:
    """返回项目根目录下的 ``downloads/`` 安装包下载目录。"""
    return Path(app_root()) / "downloads"


def get_current_version() -> str:
    """从 ``pyproject.toml`` 解析当前版本号；失败时回退 ``DEFAULT_VERSION``。"""
    pyproject = Path(app_root()) / "pyproject.toml"
    if not pyproject.is_file():
        return DEFAULT_VERSION
    try:
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        version = str((data.get("project") or {}).get("version") or "").strip()
        return version or DEFAULT_VERSION
    except (OSError, tomllib.TOMLDecodeError):
        log.debug("读取 pyproject.toml 版本失败，使用默认值 %s", DEFAULT_VERSION, exc_info=True)
        return DEFAULT_VERSION


def _normalize_version_tuple(version_str: str) -> tuple[int, ...]:
    """把语义化版本字符串转为可比较整数元组（去除前导 v 及预发布后缀）。"""
    cleaned = str(version_str or "").strip().lstrip("vV")
    core = re.split(r"[-+]", cleaned, maxsplit=1)[0]
    parts: list[int] = []
    for seg in core.split("."):
        match = re.match(r"(\d+)", seg)
        if not match:
            break
        parts.append(int(match.group(1)))
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def _is_newer_version(latest: str, current: str) -> bool:
    """判断 ``latest`` 是否严格高于 ``current``。"""
    if not latest:
        return False
    return _normalize_version_tuple(latest) > _normalize_version_tuple(current)


def _apply_mirror_prefix(url: str, mirror_prefix: str) -> str:
    """若配置了国内加速镜像前缀且 URL 为 GitHub 资源，则拼接前缀。"""
    raw_url = str(url or "").strip()
    prefix = str(mirror_prefix or "").strip()
    if not raw_url or not prefix:
        return raw_url
    if raw_url.startswith(prefix):
        return raw_url
    parsed = urllib.parse.urlparse(raw_url)
    host = (parsed.hostname or "").lower()
    if host not in ("github.com", "objects.githubusercontent.com", "raw.githubusercontent.com"):
        return raw_url
    if not prefix.endswith("/"):
        prefix = prefix + "/"
    return f"{prefix}{raw_url}"


def _fetch_json(url: str, *, timeout: float = _REQUEST_TIMEOUT_SECONDS) -> dict[str, Any]:
    """发起 HTTP GET 并解析 JSON 对象。"""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _USER_AGENT,
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("更新源响应不是 JSON 对象")
    return payload


def _pick_preferred_asset(assets: list[dict[str, Any]]) -> dict[str, Any] | None:
    """优先挑选 Windows 安装包（``.exe`` / ``.msi``），否则退回首个含 URL 的资产。"""
    if not assets:
        return None
    for ext in (".exe", ".msi", ".zip"):
        for item in assets:
            name = str(item.get("name") or "").lower()
            if name.endswith(ext) and item.get("url"):
                return item
    for item in assets:
        if item.get("url"):
            return item
    return None


def _parse_manifest_payload(
    data: dict[str, Any],
    *,
    current_version: str,
    mirror_prefix: str,
) -> dict[str, Any]:
    """解析 SurveyKing 风格 ``update.json`` 清单。"""
    latest_version = str(data.get("version") or "").strip().lstrip("vV")
    raw_assets_val = data.get("assets")
    raw_assets: list[Any] = raw_assets_val if isinstance(raw_assets_val, list) else []
    normalized_assets: list[dict[str, Any]] = []
    for entry in raw_assets:
        if not isinstance(entry, dict):
            continue
        asset_url = str(entry.get("url") or "").strip()
        if not asset_url:
            continue
        name = str(entry.get("name") or Path(urllib.parse.urlparse(asset_url).path).name or "installer.exe")
        normalized_assets.append(
            {
                "name": name,
                "url": _apply_mirror_prefix(asset_url, mirror_prefix),
                "size": int(entry.get("size") or 0),
                "sha256": str(entry.get("sha256") or "").strip().lower(),
            }
        )
    preferred = _pick_preferred_asset(normalized_assets)
    return {
        "ok": True,
        "source": "manifest",
        "current_version": current_version,
        "latest_version": latest_version,
        "has_update": _is_newer_version(latest_version, current_version),
        "channel": str(data.get("channel") or "stable"),
        "published_at": str(data.get("publishedAt") or data.get("published_at") or ""),
        "notes": str(data.get("notes") or ""),
        "asset": preferred,
        "assets": normalized_assets,
        "error": "",
    }


def _parse_github_release_payload(
    data: dict[str, Any],
    *,
    current_version: str,
    mirror_prefix: str,
) -> dict[str, Any]:
    """解析 GitHub Releases API ``releases/latest`` 响应。"""
    latest_version = str(data.get("tag_name") or data.get("name") or "").strip().lstrip("vV")
    raw_assets_val = data.get("assets")
    raw_assets: list[Any] = raw_assets_val if isinstance(raw_assets_val, list) else []
    normalized_assets: list[dict[str, Any]] = []
    for entry in raw_assets:
        if not isinstance(entry, dict):
            continue
        asset_url = str(entry.get("browser_download_url") or "").strip()
        if not asset_url:
            continue
        normalized_assets.append(
            {
                "name": str(entry.get("name") or "installer.exe"),
                "url": _apply_mirror_prefix(asset_url, mirror_prefix),
                "size": int(entry.get("size") or 0),
                "sha256": "",
            }
        )
    preferred = _pick_preferred_asset(normalized_assets)
    return {
        "ok": True,
        "source": "github",
        "current_version": current_version,
        "latest_version": latest_version,
        "has_update": _is_newer_version(latest_version, current_version),
        "channel": "prerelease" if bool(data.get("prerelease")) else "stable",
        "published_at": str(data.get("published_at") or ""),
        "notes": str(data.get("body") or ""),
        "html_url": str(data.get("html_url") or ""),
        "asset": preferred,
        "assets": normalized_assets,
        "error": "",
    }


def check_for_update(*, force: bool = False) -> dict[str, Any]:
    """双源检测更新，内置 12 小时内存节流缓存。

    参数:
        force: 为 True 时绕过 12 小时缓存强制重新请求远端。
    返回:
        含 ``ok``、``current_version``、``latest_version``、``has_update``、``source``、
        ``channel``、``published_at``、``notes``、``asset``、``cached``、``checked_at`` 的字典。
    """
    global _LAST_CHECK_TS, _LAST_CHECK_RESULT

    now = time.time()
    with _CACHE_LOCK:
        if not force and _LAST_CHECK_RESULT is not None and (now - _LAST_CHECK_TS) < UPDATE_CACHE_TTL_SECONDS:
            cached_result = dict(_LAST_CHECK_RESULT)
            cached_result["cached"] = True
            return cached_result

    settings = user_settings.load_settings()
    manifest_url = str(settings.get("update_manifest_url") or "").strip()
    mirror_prefix = str(settings.get("update_mirror_prefix") or "").strip()
    current_version = get_current_version()
    checked_at = datetime.now(UTC).isoformat()

    errors: list[str] = []
    result: dict[str, Any] | None = None

    if manifest_url:
        try:
            manifest_data = _fetch_json(manifest_url)
            result = _parse_manifest_payload(
                manifest_data,
                current_version=current_version,
                mirror_prefix=mirror_prefix,
            )
        except Exception as exc:
            log.warning("读取 update_manifest_url 失败，回退 GitHub Releases API: %s", exc)
            errors.append(f"manifest: {exc}")

    if result is None:
        try:
            gh_data = _fetch_json(GITHUB_RELEASES_API_URL)
            result = _parse_github_release_payload(
                gh_data,
                current_version=current_version,
                mirror_prefix=mirror_prefix,
            )
        except Exception as exc:
            log.warning("检查 GitHub Releases API 失败: %s", exc)
            errors.append(f"github: {exc}")

    if result is None:
        result = {
            "ok": False,
            "source": "none",
            "current_version": current_version,
            "latest_version": "",
            "has_update": False,
            "channel": "stable",
            "published_at": "",
            "notes": "",
            "asset": None,
            "assets": [],
            "error": "; ".join(errors) or "无法连接更新源",
        }

    result["checked_at"] = checked_at
    result["cached"] = False

    if result.get("ok"):
        with _CACHE_LOCK:
            _LAST_CHECK_TS = now
            _LAST_CHECK_RESULT = dict(result)
    return result


def get_download_status() -> dict[str, Any]:
    """返回当前安装包下载任务状态快照。"""
    with _DL_LOCK:
        return dict(_DL_STATE)


def _update_dl_state(**kwargs: Any) -> None:
    with _DL_LOCK:
        _DL_STATE.update(kwargs)


def _download_worker(url: str, target_path: Path, expected_sha256: str) -> None:
    """后台线程流式下载安装包并执行可选 SHA256 校验。"""
    part_path = target_path.with_suffix(target_path.suffix + ".part")
    hasher = hashlib.sha256()
    downloaded = 0
    total = 0

    try:
        target_path.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
        with urllib.request.urlopen(req, timeout=_DOWNLOAD_TIMEOUT_SECONDS) as resp:
            content_len = resp.headers.get("Content-Length")
            if content_len and content_len.isdigit():
                total = int(content_len)
            _update_dl_state(total_bytes=total)

            with part_path.open("wb") as fh:
                while True:
                    chunk = resp.read(_DOWNLOAD_CHUNK_SIZE)
                    if not chunk:
                        break
                    fh.write(chunk)
                    hasher.update(chunk)
                    downloaded += len(chunk)
                    pct = round(downloaded * 100.0 / total, 1) if total > 0 else 0.0
                    _update_dl_state(downloaded_bytes=downloaded, progress_pct=pct)

        actual_sha = hasher.hexdigest().lower()
        if expected_sha256:
            if actual_sha != expected_sha256:
                try:
                    part_path.unlink(missing_ok=True)
                except OSError:
                    log.debug("删除校验失败的临时安装包失败: %s", part_path, exc_info=True)
                _update_dl_state(
                    status="failed",
                    sha256_actual=actual_sha,
                    sha256_verified=False,
                    error=f"SHA256 校验不匹配（期望 {expected_sha256[:12]}…，实际 {actual_sha[:12]}…）",
                    finished_at=datetime.now(UTC).isoformat(),
                )
                return
            verified: bool | None = True
        else:
            verified = None

        os.replace(part_path, target_path)
        _update_dl_state(
            status="completed",
            file_path=str(target_path),
            downloaded_bytes=downloaded,
            total_bytes=total or downloaded,
            progress_pct=100.0,
            sha256_actual=actual_sha,
            sha256_verified=verified,
            error="",
            finished_at=datetime.now(UTC).isoformat(),
        )
    except Exception as exc:
        try:
            part_path.unlink(missing_ok=True)
        except OSError:
            log.debug("清理未完成临时安装包失败: %s", part_path, exc_info=True)
        log.warning("后台下载安装包失败: %s", exc)
        _update_dl_state(
            status="failed",
            error=str(exc),
            finished_at=datetime.now(UTC).isoformat(),
        )


def start_download(
    url: str | None = None,
    *,
    sha256: str | None = None,
    filename: str | None = None,
) -> dict[str, Any]:
    """启动后台线程下载更新安装包到项目 ``downloads/`` 目录。"""
    global _DL_THREAD

    with _DL_LOCK:
        if _DL_STATE["status"] == "downloading" and _DL_THREAD is not None and _DL_THREAD.is_alive():
            return {**dict(_DL_STATE), "already_running": True}

    download_url = str(url or "").strip()
    expected_sha = str(sha256 or "").strip().lower()
    target_name = str(filename or "").strip()

    if not download_url:
        info = check_for_update(force=False)
        asset = info.get("asset") if isinstance(info.get("asset"), dict) else None
        if not asset or not asset.get("url"):
            return {
                "ok": False,
                "status": "failed",
                "error": "未找到可下载的更新安装包",
            }
        download_url = str(asset["url"])
        expected_sha = expected_sha or str(asset.get("sha256") or "").strip().lower()
        target_name = target_name or str(asset.get("name") or "")

    parsed = urllib.parse.urlparse(download_url)
    if parsed.scheme not in ("http", "https"):
        return {
            "ok": False,
            "status": "failed",
            "error": "仅支持 http/https 下载地址",
        }

    safe_name = Path(target_name or Path(parsed.path).name or "EVE-Industrial-Assistant-Setup.exe").name
    if not safe_name or safe_name in (".", ".."):
        safe_name = "EVE-Industrial-Assistant-Setup.exe"
    target_path = downloads_dir() / safe_name

    _update_dl_state(
        status="downloading",
        filename=safe_name,
        url=download_url,
        file_path=str(target_path),
        downloaded_bytes=0,
        total_bytes=0,
        progress_pct=0.0,
        sha256_expected=expected_sha,
        sha256_actual="",
        sha256_verified=None,
        error="",
        started_at=datetime.now(UTC).isoformat(),
        finished_at="",
    )

    worker = threading.Thread(
        target=_download_worker,
        args=(download_url, target_path, expected_sha),
        name="update-downloader",
        daemon=True,
    )
    _DL_THREAD = worker
    worker.start()
    return {"ok": True, **get_download_status()}


def open_installer_or_dir() -> dict[str, Any]:
    """若安装包已下载完成则打开安装包，否则打开 ``downloads/`` 目录。"""
    state = get_download_status()
    file_path = Path(state["file_path"]) if state.get("file_path") else None
    dl_dir = downloads_dir()
    dl_dir.mkdir(parents=True, exist_ok=True)

    if state.get("status") == "completed" and file_path is not None and file_path.is_file():
        target = file_path
        mode = "installer"
    else:
        target = dl_dir
        mode = "directory"

    if os.name == "nt":
        os.startfile(str(target))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])
    return {"ok": True, "mode": mode, "path": str(target)}
