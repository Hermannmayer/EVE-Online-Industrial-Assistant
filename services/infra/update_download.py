"""应用更新安装包的后台多线路下载状态管理、下载线程与本地打开逻辑。"""

from __future__ import annotations

import hashlib
import ipaddress
import os
import re
import socket
import subprocess
import sys
import threading
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.logger import log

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


def _is_github_asset_url(url: str) -> bool:
    parsed = urllib.parse.urlsplit(str(url or "").strip())
    return parsed.scheme.lower() == "https" and (parsed.hostname or "").strip().lower() in _TRUSTED_DOWNLOAD_HOSTS


def _parse_mirror_templates(mirror_spec: str) -> list[str]:
    us = _us()
    spec = str(mirror_spec or "").strip()
    if spec.lower() in ("none", "direct", "off"):
        return []
    raw_items: list[str] = []
    if spec:
        raw_items.extend(re.split(r"[,;\s]+", spec))
    raw_items.extend(us.DEFAULT_DOWNLOAD_MIRRORS)
    templates: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        tpl = item.strip()
        if not tpl:
            continue
        parsed = urllib.parse.urlsplit(tpl)
        if parsed.scheme.lower() != "https" or not parsed.hostname:
            continue
        if "{url}" not in tpl and "{version}" not in tpl and "{file}" not in tpl:
            tpl = tpl if tpl.endswith("/") else tpl + "/"
            tpl = f"{tpl}{{url}}"
        if tpl not in seen:
            seen.add(tpl)
            templates.append(tpl)
    return templates


def _apply_mirror_template(template: str, asset_url: str, *, version: str = "", filename: str = "") -> str:
    safe_file = urllib.parse.quote(filename or "", safe="")
    return template.replace("{url}", asset_url).replace("{version}", version or "").replace("{file}", safe_file)


def _resolve_candidate_urls(
    asset_url: str,
    *,
    version: str = "",
    filename: str = "",
    mirror_spec: str = "",
) -> list[str]:
    raw_url = str(asset_url or "").strip()
    if not raw_url:
        return []
    if not _is_github_asset_url(raw_url):
        return [raw_url]
    out: list[str] = []
    seen: set[str] = set()
    for tpl in _parse_mirror_templates(mirror_spec):
        cand = _apply_mirror_template(tpl, raw_url, version=version, filename=filename)
        if cand and cand not in seen:
            seen.add(cand)
            out.append(cand)
    if raw_url not in seen:
        out.append(raw_url)
    return out


def _mirror_label(url: str) -> str:
    raw = str(url or "").strip()
    if not raw:
        return "未知线路"
    if _is_github_asset_url(raw):
        return "GitHub 直连"
    parsed = urllib.parse.urlsplit(raw)
    return (parsed.hostname or "").strip().lower() or "镜像"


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
    for tpl in _parse_mirror_templates(mirror_prefix):
        if "{url}" not in tpl:
            continue
        tpl_prefix = tpl.split("{url}", 1)[0]
        if not tpl_prefix:
            continue
        norm_prefix = tpl_prefix if tpl_prefix.endswith("/") else tpl_prefix + "/"
        if raw.startswith(norm_prefix):
            inner_url = raw[len(norm_prefix) :]
            if _is_github_asset_url(inner_url):
                return True, ""
    return False, f"不支持的更新下载域名: {host}"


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
    "mirror_label": "",
    "attempt": 0,
    "total_attempts": 0,
    "tried_mirrors": [],
    "started_at": "",
    "finished_at": "",
}


def _us():
    """延迟读取 update_service 模块，确保测试 monkeypatch update_service.* 属性生效。"""
    from services.infra import update_service

    return update_service


def get_download_status() -> dict[str, Any]:
    """返回当前安装包下载任务状态快照。"""
    with _DL_LOCK:
        return dict(_DL_STATE)


def _update_dl_state(**kwargs: Any) -> None:
    """线程安全地更新模块级下载状态字段。"""
    with _DL_LOCK:
        _DL_STATE.update(kwargs)


def _download_worker(
    candidate_urls: list[str],
    target_path: Path,
    expected_sha256: str,
    expected_size: int,
    mirror_spec: str,
) -> None:
    """后台线程按优先级多线路自动切换流式下载安装包，并校验大小与 SHA-256。"""
    us = _us()
    part_path = target_path.with_suffix(target_path.suffix + ".part")
    errors: list[str] = []
    tried_mirrors: list[str] = []
    total_attempts = len(candidate_urls)

    target_path.parent.mkdir(parents=True, exist_ok=True)
    for idx, cand_url in enumerate(candidate_urls, start=1):
        label = us._mirror_label(cand_url)
        tried_mirrors.append(label)
        _update_dl_state(
            url=cand_url,
            mirror_label=label,
            attempt=idx,
            total_attempts=total_attempts,
            tried_mirrors=list(tried_mirrors),
            downloaded_bytes=0,
            total_bytes=expected_size,
            progress_pct=0.0,
            error="",
        )
        url_ok, url_reason = us._validate_download_url(cand_url, mirror_prefix=mirror_spec)
        if not url_ok:
            log.warning("跳过无效更新线路 [%s]: %s", label, url_reason)
            errors.append(f"{label}: {url_reason}")
            continue

        hasher = hashlib.sha256()
        downloaded = 0
        total = expected_size
        try:
            part_path.unlink(missing_ok=True)
        except OSError:
            log.debug("清理旧临时安装包失败: %s", part_path, exc_info=True)

        try:
            req = urllib.request.Request(cand_url, headers={"User-Agent": us._USER_AGENT})
            with us._umf.safe_urlopen(req, timeout=us._DOWNLOAD_TIMEOUT_SECONDS) as resp:
                content_type = str(resp.headers.get("Content-Type") or "").lower()
                if "text/html" in content_type:
                    raise ValueError("代理返回了 HTML 错误页")
                content_len = resp.headers.get("Content-Length")
                if content_len and content_len.isdigit():
                    total = int(content_len)
                _update_dl_state(total_bytes=total)

                with part_path.open("wb") as fh:
                    while True:
                        chunk = resp.read(us._DOWNLOAD_CHUNK_SIZE)
                        if not chunk:
                            break
                        fh.write(chunk)
                        hasher.update(chunk)
                        downloaded += len(chunk)
                        pct = round(downloaded * 100.0 / total, 1) if total > 0 else 0.0
                        _update_dl_state(downloaded_bytes=downloaded, progress_pct=pct)

            if expected_size > 0 and downloaded != expected_size:
                raise ValueError(f"文件大小不匹配（期望 {expected_size}，实际 {downloaded}）")

            actual_sha = hasher.hexdigest().lower()
            if expected_sha256 and actual_sha != expected_sha256:
                raise ValueError(f"SHA256 不匹配（期望 {expected_sha256[:12]}…，实际 {actual_sha[:12]}…）")

            os.replace(part_path, target_path)
            verified: bool | None = True if expected_sha256 else None
            _update_dl_state(
                status="completed",
                file_path=str(target_path),
                downloaded_bytes=downloaded,
                total_bytes=total or downloaded,
                progress_pct=100.0,
                sha256_actual=actual_sha,
                sha256_verified=verified,
                mirror_label=label,
                error="",
                finished_at=datetime.now(UTC).isoformat(),
            )
            log.info("更新安装包下载完成: 线路=%s 路径=%s", label, target_path)
            return
        except Exception as exc:
            try:
                part_path.unlink(missing_ok=True)
            except OSError:
                log.debug("清理未完成临时安装包失败: %s", part_path, exc_info=True)
            log.warning("更新线路 [%s] 下载失败 (%s/%s): %s", label, idx, total_attempts, exc)
            errors.append(f"{label}: {exc}")

    _update_dl_state(
        status="failed",
        error="所有下载线路均失败：" + "; ".join(errors[-3:]) if errors else "所有下载线路均失败",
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
    """启动后台线程多线路自动切换下载更新安装包到项目 ``downloads/`` 目录。

    仅允许从服务端最近一次 ``check_for_update()`` 缓存的受信任资产列表中下载，
    并强制校验 ``https://``、域名白名单及非私有/回环 IP。
    """
    global _DL_THREAD
    _ = (sha256, version)
    us = _us()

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

    settings = us.user_settings.load_settings()
    effective_mirror = str(mirror if mirror is not None else settings.get("update_mirror_prefix") or "").strip()
    info = us.check_for_update(force=False, mirror=effective_mirror or None)
    cached_assets_raw = info.get("assets")
    cached_assets: list[dict[str, Any]] = (
        [a for a in cached_assets_raw if isinstance(a, dict) and (a.get("raw_url") or a.get("url"))]
        if isinstance(cached_assets_raw, list)
        else []
    )
    preferred_asset = info.get("asset") if isinstance(info.get("asset"), dict) else None

    requested_url = str(url or "").strip()
    selected_asset: dict[str, Any] | None = None
    if requested_url:
        for item in cached_assets:
            item_url = str(item.get("url") or "").strip()
            item_raw = str(item.get("raw_url") or "").strip()
            if requested_url in (item_url, item_raw):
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

    if not selected_asset or not (selected_asset.get("raw_url") or selected_asset.get("url")):
        return {
            "ok": False,
            "status": "failed",
            "error": "未找到可下载的更新安装包",
        }

    raw_asset_url = str(selected_asset.get("raw_url") or selected_asset.get("url")).strip()
    url_ok, url_reason = us._validate_download_url(raw_asset_url, mirror_prefix=effective_mirror)
    if not url_ok:
        return {
            "ok": False,
            "status": "failed",
            "error": url_reason,
        }

    expected_sha = us._extract_sha256(selected_asset.get("sha256"))
    expected_size = max(0, int(selected_asset.get("size") or 0))
    target_name = str(selected_asset.get("name") or "").strip()
    parsed = urllib.parse.urlparse(raw_asset_url)
    safe_name = Path(target_name or Path(parsed.path).name or "EVE-Industrial-Assistant-Setup.exe").name
    if (
        not safe_name
        or safe_name in (".", "..")
        or Path(safe_name).suffix.lower() not in us._ALLOWED_INSTALLER_EXTENSIONS
    ):
        safe_name = "EVE-Industrial-Assistant-Setup.exe"
    target_path = us.downloads_dir() / safe_name

    latest_ver = str(info.get("latest_version") or version or "").strip()
    candidate_urls = us._resolve_candidate_urls(
        raw_asset_url,
        version=latest_ver,
        filename=safe_name,
        mirror_spec=effective_mirror,
    )
    if not candidate_urls:
        candidate_urls = [raw_asset_url]

    _update_dl_state(
        status="downloading",
        filename=safe_name,
        url=candidate_urls[0],
        file_path=str(target_path),
        downloaded_bytes=0,
        total_bytes=expected_size,
        progress_pct=0.0,
        sha256_expected=expected_sha,
        sha256_actual="",
        sha256_verified=None,
        mirror_label=us._mirror_label(candidate_urls[0]),
        attempt=1,
        total_attempts=len(candidate_urls),
        tried_mirrors=[],
        error="",
        started_at=datetime.now(UTC).isoformat(),
        finished_at="",
    )

    worker = threading.Thread(
        target=_download_worker,
        args=(candidate_urls, target_path, expected_sha, expected_size, effective_mirror),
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
    """使用操作系统默认程序打开文件或目录。"""
    if os.name == "nt":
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


def open_installer_or_dir(*, dir_only: bool = False) -> dict[str, Any]:
    """打开已通过 SHA256 校验的安装包或仅打开 ``downloads/`` 目录。

    参数:
        dir_only: 为 True 时仅打开下载目录，绝不执行任何文件。
    """
    us = _us()
    state = get_download_status()
    file_path = Path(state["file_path"]) if state.get("file_path") else None
    dl_dir = us.downloads_dir()
    dl_dir.mkdir(parents=True, exist_ok=True)

    if dir_only:
        _open_path(dl_dir)
        return {"ok": True, "mode": "directory", "path": str(dl_dir), "dir": str(dl_dir)}

    unverified = False
    message = ""
    if state.get("status") == "completed" and file_path is not None and file_path.is_file():
        ext_ok = file_path.suffix.lower() in us._ALLOWED_INSTALLER_EXTENSIONS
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
