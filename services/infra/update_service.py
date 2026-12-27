"""精简版 SurveyKing 应用更新检测与安装包下载服务。

职责：
1. 从 ``pyproject.toml`` 解析当前版本（回退 ``core.version.__version__``）。
2. 双源检测更新：优先请求 ``update_manifest_url`` 指向的 ``update.json``，
   失败时自动回退 GitHub Releases API；内置 12 小时内存节流缓存（``force=True`` 绕过）。
3. 支持 ``update_mirror_prefix`` 国内加速镜像前缀拼接（避免重复拼接）。
4. 后台线程流式下载安装包到项目 ``downloads/`` 目录，仅允许受信任 HTTPS 源下载，
   支持 SHA256 强制校验安装保护，并提供下载进度查询与打开安装包/目录能力。
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import socket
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
from core.version import __version__ as DEFAULT_VERSION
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

GITHUB_RELEASES_API_URL = "https://api.github.com/repos/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest"
UPDATE_CACHE_TTL_SECONDS = 12 * 3600
_REQUEST_TIMEOUT_SECONDS = 15.0
_DOWNLOAD_TIMEOUT_SECONDS = 60.0
_DOWNLOAD_CHUNK_SIZE = 256 * 1024
_USER_AGENT = "EVE-Online-Industrial-Assistant-Updater/1.0"
_TRUSTED_DOWNLOAD_HOSTS = frozenset(
    {
        "github.com",
        "objects.githubusercontent.com",
        "raw.githubusercontent.com",
        "release-assets.githubusercontent.com",
    }
)
_ALLOWED_INSTALLER_EXTENSIONS = frozenset({".exe", ".msi", ".dmg", ".appimage", ".zip"})
_LINK_LOCAL_NET = ipaddress.ip_network("169.254.0.0/16")
_BENCHMARK_FAKEIP_NET = ipaddress.ip_network("198.18.0.0/15")

_CACHE_LOCK = threading.Lock()
_LAST_CHECK_TS: float = 0.0
_LAST_CHECK_MIRROR: str = ""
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


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    effective_ip = getattr(ip, "ipv4_mapped", None) or ip
    if effective_ip in _BENCHMARK_FAKEIP_NET:
        return False
    return bool(
        effective_ip in _LINK_LOCAL_NET
        or effective_ip.is_link_local
        or effective_ip.is_private
        or effective_ip.is_loopback
        or effective_ip.is_unspecified
        or effective_ip.is_multicast
    )


def _validate_https_host_and_dns(parsed: urllib.parse.SplitResult) -> tuple[bool, str]:
    if parsed.scheme.lower() != "https":
        return False, "仅支持 https:// 地址"
    if parsed.username or parsed.password:
        return False, "URL 不允许包含认证凭据"
    host = (parsed.hostname or "").strip().lower()
    if not host:
        return False, "URL 缺少主机名"
    if host == "localhost":
        return False, "禁止访问本机回环地址"
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip is not None:
        if _is_blocked_ip(ip):
            return False, "禁止访问私有/回环/链路本地 IP 地址"
        return True, ""
    try:
        port = parsed.port or 443
    except ValueError:
        return False, "URL 端口无效"
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return False, f"域名无法解析: {host}"
    if not infos:
        return False, f"域名无法解析: {host}"
    for info in infos:
        addr = info[4][0]
        try:
            resolved_ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        if _is_blocked_ip(resolved_ip):
            return False, f"域名解析到受限地址: {host}"
    return True, ""


def _validate_download_url(url: str, *, mirror_prefix: str = "") -> tuple[bool, str]:
    raw = str(url or "").strip()
    if not raw:
        return False, "下载地址为空"
    parsed = urllib.parse.urlsplit(raw)
    ok, reason = _validate_https_host_and_dns(parsed)
    if not ok:
        return False, reason

    host = (parsed.hostname or "").strip().lower()
    if host in _TRUSTED_DOWNLOAD_HOSTS:
        return True, ""

    prefix = str(mirror_prefix or "").strip()
    if prefix:
        norm_prefix = prefix if prefix.endswith("/") else prefix + "/"
        if raw.startswith(norm_prefix):
            inner_url = raw[len(norm_prefix) :]
            inner_parsed = urllib.parse.urlsplit(inner_url)
            inner_host = (inner_parsed.hostname or "").strip().lower()
            if inner_parsed.scheme.lower() == "https" and inner_host in _TRUSTED_DOWNLOAD_HOSTS:
                return True, ""
    return False, f"不支持的更新下载域名: {host}"


def _apply_mirror_prefix(url: str, mirror_prefix: str) -> str:
    """若配置了国内加速镜像前缀且 URL 为 GitHub 资源，则拼接前缀。"""
    raw_url = str(url or "").strip()
    prefix = str(mirror_prefix or "").strip()
    if not raw_url or not prefix:
        return raw_url
    prefix_parsed = urllib.parse.urlsplit(prefix)
    if prefix_parsed.scheme.lower() != "https" or not prefix_parsed.hostname:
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
    """发起受限 HTTPS GET 并解析 JSON 对象。"""
    ok, reason = _validate_https_host_and_dns(urllib.parse.urlsplit(str(url or "").strip()))
    if not ok:
        raise ValueError(reason)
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
    notes = str(data.get("notes") or "")
    raw_release_url = str(data.get("releaseUrl") or data.get("html_url") or "").strip()
    release_url = raw_release_url if raw_release_url.lower().startswith("https://") else ""
    return {
        "ok": True,
        "source": "manifest",
        "current_version": current_version,
        "latest_version": latest_version,
        "has_update": _is_newer_version(latest_version, current_version),
        "channel": str(data.get("channel") or "stable"),
        "published_at": str(data.get("publishedAt") or data.get("published_at") or ""),
        "notes": notes,
        "release_notes": notes,
        "html_url": release_url,
        "release_url": release_url,
        "download_url": str(preferred["url"]) if preferred else "",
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
    notes = str(data.get("body") or "")
    raw_html_url = str(data.get("html_url") or "").strip()
    html_url = raw_html_url if raw_html_url.lower().startswith("https://") else ""
    return {
        "ok": True,
        "source": "github",
        "current_version": current_version,
        "latest_version": latest_version,
        "has_update": _is_newer_version(latest_version, current_version),
        "channel": "prerelease" if bool(data.get("prerelease")) else "stable",
        "published_at": str(data.get("published_at") or ""),
        "notes": notes,
        "release_notes": notes,
        "html_url": html_url,
        "release_url": html_url,
        "download_url": str(preferred["url"]) if preferred else "",
        "asset": preferred,
        "assets": normalized_assets,
        "error": "",
    }


def check_for_update(*, force: bool = False, mirror: str | None = None) -> dict[str, Any]:
    """双源检测更新，内置 12 小时内存节流缓存。

    参数:
        force: 为 True 时绕过 12 小时缓存强制重新请求远端。
        mirror: 可选加速镜像前缀覆盖项。
    返回:
        含 ``ok``、``current_version``、``latest_version``、``has_update``、``source``、
        ``channel``、``published_at``、``notes``、``release_notes``、``release_url``、
        ``download_url``、``asset``、``cached``、``checked_at`` 的字典。
    """
    global _LAST_CHECK_TS, _LAST_CHECK_MIRROR, _LAST_CHECK_RESULT

    settings = user_settings.load_settings()
    manifest_url = str(settings.get("update_manifest_url") or "").strip()
    mirror_prefix = str(mirror if mirror is not None else settings.get("update_mirror_prefix") or "").strip()

    now = time.time()
    with _CACHE_LOCK:
        if (
            not force
            and _LAST_CHECK_RESULT is not None
            and _LAST_CHECK_MIRROR == mirror_prefix
            and (now - _LAST_CHECK_TS) < UPDATE_CACHE_TTL_SECONDS
        ):
            cached_result = dict(_LAST_CHECK_RESULT)
            cached_result["cached"] = True
            return cached_result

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
            "release_notes": "",
            "html_url": "",
            "release_url": "",
            "download_url": "",
            "asset": None,
            "assets": [],
            "error": "; ".join(errors) or "无法连接更新源",
        }

    result["checked_at"] = checked_at
    result["cached"] = False

    if result.get("ok"):
        with _CACHE_LOCK:
            _LAST_CHECK_TS = now
            _LAST_CHECK_MIRROR = mirror_prefix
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
    mirror: str | None = None,
    version: str | None = None,
) -> dict[str, Any]:
    """启动后台线程下载更新安装包到项目 ``downloads/`` 目录。

    仅允许从服务端最近一次 ``check_for_update()`` 缓存的受信任资产列表中下载，
    并强制校验 ``https://``、域名白名单及非私有/回环 IP。
    """
    global _DL_THREAD
    _ = (sha256, version)

    with _DL_LOCK:
        if _DL_STATE["status"] == "downloading" and _DL_THREAD is not None and _DL_THREAD.is_alive():
            state = dict(_DL_STATE)
            return {
                **state,
                "ok": True,
                "progress": state.get("progress_pct", 0.0),
                "path": state.get("file_path", ""),
                "already_running": True,
            }

    settings = user_settings.load_settings()
    effective_mirror = str(mirror if mirror is not None else settings.get("update_mirror_prefix") or "").strip()
    info = check_for_update(force=False, mirror=effective_mirror or None)
    cached_assets_raw = info.get("assets")
    cached_assets: list[dict[str, Any]] = (
        [a for a in cached_assets_raw if isinstance(a, dict) and a.get("url")]
        if isinstance(cached_assets_raw, list)
        else []
    )
    preferred_asset = info.get("asset") if isinstance(info.get("asset"), dict) else None

    requested_url = str(url or "").strip()
    selected_asset: dict[str, Any] | None = None
    if requested_url:
        for item in cached_assets:
            if str(item.get("url") or "").strip() == requested_url:
                selected_asset = item
                break
        if selected_asset is None:
            return {
                "ok": False,
                "status": "failed",
                "error": "仅允许从当前已检测到的受信任更新资产中下载",
            }
    else:
        selected_asset = preferred_asset

    if not selected_asset or not selected_asset.get("url"):
        return {
            "ok": False,
            "status": "failed",
            "error": "未找到可下载的更新安装包",
        }

    download_url = str(selected_asset["url"]).strip()
    url_ok, url_reason = _validate_download_url(download_url, mirror_prefix=effective_mirror)
    if not url_ok:
        return {
            "ok": False,
            "status": "failed",
            "error": url_reason,
        }

    expected_sha = str(selected_asset.get("sha256") or "").strip().lower()
    target_name = str(filename or selected_asset.get("name") or "").strip()
    parsed = urllib.parse.urlparse(download_url)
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
    snapshot = get_download_status()
    return {
        "ok": True,
        **snapshot,
        "progress": snapshot.get("progress_pct", 0.0),
        "path": snapshot.get("file_path", ""),
    }


def _open_path(target: Path) -> None:
    if os.name == "nt":
        os.startfile(str(target))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])


def open_installer_or_dir(*, dir_only: bool = False) -> dict[str, Any]:
    """打开已通过 SHA256 校验的安装包或仅打开 ``downloads/`` 目录。

    参数:
        dir_only: 为 True 时仅打开下载目录，绝不执行任何文件。
    """
    state = get_download_status()
    file_path = Path(state["file_path"]) if state.get("file_path") else None
    dl_dir = downloads_dir()
    dl_dir.mkdir(parents=True, exist_ok=True)

    if dir_only:
        _open_path(dl_dir)
        return {"ok": True, "mode": "directory", "path": str(dl_dir), "dir": str(dl_dir)}

    unverified = False
    message = ""
    if state.get("status") == "completed" and file_path is not None and file_path.is_file():
        ext_ok = file_path.suffix.lower() in _ALLOWED_INSTALLER_EXTENSIONS
        verified_ok = state.get("sha256_verified") is True
        if ext_ok and verified_ok:
            _open_path(file_path)
            return {"ok": True, "mode": "installer", "path": str(file_path), "dir": str(dl_dir)}
        unverified = True
        message = (
            "安装包未通过 SHA-256 校验，出于安全原因仅打开所在目录"
            if not verified_ok
            else "安装包扩展名不在允许列表中，出于安全原因仅打开所在目录"
        )

    _open_path(dl_dir)
    result: dict[str, Any] = {"ok": True, "mode": "directory", "path": str(dl_dir), "dir": str(dl_dir)}
    if unverified:
        result["unverified"] = True
        result["message"] = message
    return result
