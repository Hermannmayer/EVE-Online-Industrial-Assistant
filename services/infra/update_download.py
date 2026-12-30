"""应用更新安装包的后台多线路下载状态管理、下载线程与本地打开逻辑。"""

from __future__ import annotations

import hashlib
import ipaddress
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core import outbound_http
from core.logger import log
from services.infra import update_common as _uc
from services.infra import update_mirror_fallback as _umf
from services.infra import user_settings

_TRUSTED_DOWNLOAD_HOSTS = outbound_http.TRUSTED_DOWNLOAD_HOSTS
_ALLOWED_INSTALLER_EXTENSIONS = _uc.ALLOWED_INSTALLER_EXTENSIONS
_LINK_LOCAL_NET = outbound_http.LINK_LOCAL_NET
_BENCHMARK_FAKEIP_NET = outbound_http.FAKE_IP_V4_NET

_STALL_MIN_SPEED_BYTES_PER_SEC: float = 30 * 1024.0
_STALL_GRACE_SECONDS: float = 10.0
_STALL_WINDOW_SECONDS: float = 8.0
_DISK_SAFETY_MARGIN_BYTES: int = 64 * 1024 * 1024
_STALE_INSTALLER_PREFIXES: tuple[str, ...] = ("eve-industrial-assistant-",)


def _is_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """判断官方下载场景下 IP 是否应被拦截（默认放行 IPv4/IPv6 Fake-IP）。"""
    return outbound_http.is_blocked_ip(ip, allow_lan=False, allow_loopback=False, allow_fake_ip=True)


def _validate_https_host_and_dns(parsed: urllib.parse.SplitResult) -> tuple[bool, str]:
    """校验 HTTPS 语法；有系统代理时跳过本机 DNS 预检，否则核验解析结果非污染地址。"""
    ok, reason = outbound_http.validate_https_url_syntax(parsed)
    if not ok:
        return False, reason
    host = (parsed.hostname or "").strip().lower()
    if outbound_http.has_system_proxy():
        return True, ""
    try:
        ipaddress.ip_address(host)
        return True, ""
    except ValueError:
        pass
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
    return outbound_http.is_github_asset_url(url)


def _parse_mirror_templates(mirror_spec: str) -> list[str]:
    return _uc.parse_mirror_templates(mirror_spec)


def _apply_mirror_template(template: str, asset_url: str, *, version: str = "", filename: str = "") -> str:
    return _uc.apply_mirror_template(template, asset_url, version=version, filename=filename)


def _resolve_candidate_urls(
    asset_url: str,
    *,
    version: str = "",
    filename: str = "",
    mirror_spec: str = "",
) -> list[str]:
    return _uc.resolve_candidate_urls(asset_url, version=version, filename=filename, mirror_spec=mirror_spec)


def _mirror_label(url: str) -> str:
    return _uc.mirror_label(url)


def _validate_download_url(url: str, *, mirror_prefix: str = "", check_dns: bool = True) -> tuple[bool, str]:
    """校验更新下载地址白名单与 HTTPS 语法；按需执行本机 DNS 核验。"""
    raw = str(url or "").strip()
    if not raw:
        return False, "下载地址为空"
    templates = _parse_mirror_templates(mirror_prefix)
    ok, reason = outbound_http.validate_official_asset_url(
        raw,
        mirror_templates=templates,
        check_dns=False,
    )
    if not ok:
        return False, reason
    if check_dns:
        return _validate_https_host_and_dns(urllib.parse.urlsplit(raw))
    return True, ""


_DL_LOCK = threading.Lock()
_DL_CANCEL_EVENT = threading.Event()
_DL_THREAD: threading.Thread | None = None
_DL_STATE: dict[str, Any] = {
    "status": "idle",
    "filename": "",
    "url": "",
    "file_path": "",
    "downloaded_bytes": 0,
    "total_bytes": 0,
    "progress_pct": 0.0,
    "speed_bps": 0.0,
    "eta_seconds": None,
    "resumed": False,
    "already_downloaded": False,
    "cancelled": False,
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


def get_download_status() -> dict[str, Any]:
    """返回当前安装包下载任务状态快照。"""
    with _DL_LOCK:
        return dict(_DL_STATE)


def _update_dl_state(**kwargs: Any) -> None:
    """线程安全地更新模块级下载状态字段。"""
    with _DL_LOCK:
        _DL_STATE.update(kwargs)


_compute_file_sha256 = _uc.compute_file_sha256
_safe_installer_name = _uc.safe_installer_name
_parse_content_range_total = _uc.parse_content_range_total
_cleanup_stale_installers = _uc.cleanup_stale_installers


def _check_disk_space(dl_dir: Path, required_bytes: int) -> tuple[bool, str]:
    """预检目标下载目录所在磁盘是否有足够空间（含安全冗余）。"""
    return _uc.check_disk_space(dl_dir, required_bytes, safety_margin_bytes=_DISK_SAFETY_MARGIN_BYTES)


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
        actual_sha = _compute_file_sha256(target_path)
    except OSError:
        log.debug("核验本地已下载安装包失败: %s", target_path, exc_info=True)
        return False, ""
    if actual_sha == expected_sha256.lower():
        return True, actual_sha
    return False, ""


def check_local_verified_installer_for_asset(
    asset: dict[str, Any],
    *,
    downloads_dir_fn: Any | None = None,
) -> tuple[bool, Path | None, str]:
    """检测 downloads/ 下是否已有与目标资产 SHA-256 完全匹配的安装包；命中时同步置为已完成状态。"""
    raw_asset_url = str(asset.get("raw_url") or asset.get("url") or "").strip()
    if not raw_asset_url:
        return False, None, ""
    expected_sha = _uc.extract_sha256(asset.get("sha256"))
    expected_size = max(0, int(asset.get("size") or 0))
    safe_name = _safe_installer_name(str(asset.get("name") or "").strip(), raw_asset_url)
    dl_dir = downloads_dir_fn() if downloads_dir_fn is not None else _uc.downloads_dir()
    target_path = dl_dir / safe_name
    matched, actual_sha = find_verified_local_installer(target_path, expected_sha, expected_size)
    if not matched:
        return False, None, ""
    with _DL_LOCK:
        if _DL_STATE["status"] != "downloading":
            file_size = expected_size
            try:
                file_size = target_path.stat().st_size
            except OSError:
                log.debug("读取本地安装包大小失败: %s", target_path, exc_info=True)
            _DL_STATE.update(
                status="completed",
                filename=safe_name,
                url=raw_asset_url,
                file_path=str(target_path),
                downloaded_bytes=file_size,
                total_bytes=file_size,
                progress_pct=100.0,
                speed_bps=0.0,
                eta_seconds=0,
                resumed=False,
                already_downloaded=True,
                cancelled=False,
                sha256_expected=expected_sha,
                sha256_actual=actual_sha,
                sha256_verified=True,
                mirror_label="本地缓存",
                error="",
                finished_at=datetime.now(UTC).isoformat(),
            )
    return True, target_path, actual_sha


def cancel_download() -> dict[str, Any]:
    """触发取消事件，立即中止当前安装包后台下载并保留 .part 供下次断点续传。"""
    with _DL_LOCK:
        was_running = _DL_STATE["status"] == "downloading"
        if was_running:
            _DL_CANCEL_EVENT.set()
            _DL_STATE.update(
                status="cancelled",
                cancelled=True,
                speed_bps=0.0,
                eta_seconds=None,
                error="",
                finished_at=datetime.now(UTC).isoformat(),
            )
        return {"ok": True, **dict(_DL_STATE), "was_running": was_running}


def _download_worker(
    candidate_urls: list[str],
    target_path: Path,
    expected_sha256: str,
    expected_size: int,
    mirror_spec: str,
) -> None:
    """后台线程按优先级多线路流式下载（支持 Range 断点续传、低速熔断与取消），并校验大小与 SHA-256。"""
    part_path = target_path.with_suffix(target_path.suffix + ".part")
    errors: list[str] = []
    tried_mirrors: list[str] = []
    total_attempts = len(candidate_urls)

    target_path.parent.mkdir(parents=True, exist_ok=True)
    for idx, cand_url in enumerate(candidate_urls, start=1):
        if _DL_CANCEL_EVENT.is_set():
            return
        label = _mirror_label(cand_url)
        tried_mirrors.append(label)
        url_ok, url_reason = _validate_download_url(cand_url, mirror_prefix=mirror_spec)
        if not url_ok:
            log.warning("跳过无效更新线路 [%s]: %s", label, url_reason)
            errors.append(f"{label}: {url_reason}")
            continue

        part_size = 0
        if part_path.is_file():
            try:
                part_size = part_path.stat().st_size
            except OSError:
                part_size = 0
            if expected_size > 0 and part_size > expected_size:
                try:
                    part_path.unlink(missing_ok=True)
                except OSError:
                    log.debug("清理超长临时安装包失败: %s", part_path, exc_info=True)
                part_size = 0

        _update_dl_state(
            url=cand_url,
            mirror_label=label,
            attempt=idx,
            total_attempts=total_attempts,
            tried_mirrors=list(tried_mirrors),
            downloaded_bytes=part_size,
            total_bytes=expected_size,
            progress_pct=round(part_size * 100.0 / expected_size, 1) if expected_size > 0 else 0.0,
            speed_bps=0.0,
            eta_seconds=None,
            resumed=part_size > 0,
            error="",
        )

        corrupt_part = False
        try:
            headers = {"User-Agent": _uc.USER_AGENT}
            if part_size > 0:
                headers["Range"] = f"bytes={part_size}-"
            req = urllib.request.Request(cand_url, headers=headers)
            with _umf.safe_urlopen(req, timeout=_uc.DOWNLOAD_TIMEOUT_SECONDS) as resp:
                content_type = str(resp.headers.get("Content-Type") or "").lower()
                if "text/html" in content_type:
                    raise ValueError("代理返回了 HTML 错误页")

                resp_status = getattr(resp, "status", None)
                if resp_status is None and hasattr(resp, "getcode"):
                    resp_status = resp.getcode()
                content_range = str(resp.headers.get("Content-Range") or "").strip()
                content_len = resp.headers.get("Content-Length")

                can_resume = (
                    part_size > 0
                    and resp_status == 206
                    and (not content_range or content_range.lower().startswith(f"bytes {part_size}-"))
                )
                if can_resume:
                    range_total = _parse_content_range_total(content_range)
                    if range_total > 0:
                        total = range_total
                    elif content_len and str(content_len).isdigit():
                        total = part_size + int(content_len)
                    else:
                        total = expected_size
                    downloaded = part_size
                    resumed = True
                    open_mode = "ab"
                else:
                    total = int(content_len) if (content_len and str(content_len).isdigit()) else expected_size
                    downloaded = 0
                    resumed = False
                    open_mode = "wb"

                hasher = hashlib.sha256()
                _update_dl_state(total_bytes=total, downloaded_bytes=downloaded, resumed=resumed)

                attempt_start = time.monotonic()
                window_start = attempt_start
                window_bytes = 0
                speed_bps = 0.0

                with part_path.open(open_mode) as fh:
                    while True:
                        if _DL_CANCEL_EVENT.is_set():
                            return
                        chunk = resp.read(_uc.DOWNLOAD_CHUNK_SIZE)
                        if not chunk:
                            break
                        if _DL_CANCEL_EVENT.is_set():
                            return
                        fh.write(chunk)
                        if not resumed:
                            hasher.update(chunk)
                        chunk_len = len(chunk)
                        downloaded += chunk_len
                        window_bytes += chunk_len
                        now = time.monotonic()
                        elapsed = now - window_start
                        if elapsed >= 0.25:
                            speed_bps = window_bytes / elapsed
                        eta_seconds: int | None = None
                        if total > 0 and speed_bps > 0:
                            remaining = max(0, total - downloaded)
                            eta_seconds = int(round(remaining / speed_bps))
                        pct = round(downloaded * 100.0 / total, 1) if total > 0 else 0.0
                        _update_dl_state(
                            downloaded_bytes=downloaded,
                            progress_pct=pct,
                            speed_bps=round(speed_bps, 1),
                            eta_seconds=eta_seconds,
                        )
                        if (
                            idx < total_attempts
                            and (now - attempt_start) >= _STALL_GRACE_SECONDS
                            and elapsed >= _STALL_WINDOW_SECONDS
                        ):
                            win_speed = window_bytes / elapsed
                            if win_speed < _STALL_MIN_SPEED_BYTES_PER_SEC:
                                raise TimeoutError(f"下载速率过低（{win_speed / 1024:.1f} KB/s），切换下一线路")
                            window_start = now
                            window_bytes = 0

            if _DL_CANCEL_EVENT.is_set():
                return

            if expected_size > 0 and downloaded != expected_size:
                corrupt_part = True
                raise ValueError(f"文件大小不匹配（期望 {expected_size}，实际 {downloaded}）")

            actual_sha = _compute_file_sha256(part_path) if resumed else hasher.hexdigest().lower()
            if expected_sha256 and actual_sha != expected_sha256:
                corrupt_part = True
                raise ValueError(f"SHA256 不匹配（期望 {expected_sha256[:12]}…，实际 {actual_sha[:12]}…）")

            os.replace(part_path, target_path)
            _uc.record_preferred_mirror(cand_url)
            _cleanup_stale_installers(target_path.parent, keep_names={target_path.name})
            verified: bool | None = True if expected_sha256 else None
            _update_dl_state(
                status="completed",
                file_path=str(target_path),
                downloaded_bytes=downloaded,
                total_bytes=total or downloaded,
                progress_pct=100.0,
                speed_bps=0.0,
                eta_seconds=0,
                resumed=resumed,
                already_downloaded=False,
                cancelled=False,
                sha256_actual=actual_sha,
                sha256_verified=verified,
                mirror_label=label,
                error="",
                finished_at=datetime.now(UTC).isoformat(),
            )
            log.info("更新安装包下载完成: 线路=%s 续传=%s 路径=%s", label, resumed, target_path)
            return
        except Exception as exc:
            if corrupt_part:
                try:
                    part_path.unlink(missing_ok=True)
                except OSError:
                    log.debug("清理损坏临时安装包失败: %s", part_path, exc_info=True)
            failed_host = (urllib.parse.urlsplit(cand_url).hostname or "").strip().lower()
            if failed_host and failed_host == _uc.get_preferred_mirror():
                _uc.clear_preferred_mirror(failed_host)
            log.warning("更新线路 [%s] 下载失败 (%s/%s): %s", label, idx, total_attempts, exc)
            errors.append(f"{label}: {exc}")

    if _DL_CANCEL_EVENT.is_set():
        return
    _update_dl_state(
        status="failed",
        speed_bps=0.0,
        eta_seconds=None,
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
    check_fn: Any | None = None,
    downloads_dir_fn: Any | None = None,
) -> dict[str, Any]:
    """启动后台线程多线路自动切换下载更新安装包到项目 ``downloads/`` 目录。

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
    if check_fn is None:
        raise ValueError("start_download 必须由上层传入 check_fn")
    info = check_fn(force=False, mirror=effective_mirror or None)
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
    templates = _parse_mirror_templates(effective_mirror)
    url_ok, url_reason = outbound_http.validate_official_asset_url(
        raw_asset_url,
        mirror_templates=templates,
        check_dns=False,
    )
    if not url_ok:
        return {
            "ok": False,
            "status": "failed",
            "error": url_reason,
        }

    expected_sha = _uc.extract_sha256(selected_asset.get("sha256"))
    expected_size = max(0, int(selected_asset.get("size") or 0))
    target_name = str(selected_asset.get("name") or "").strip()
    safe_name = _safe_installer_name(target_name, raw_asset_url)
    dl_dir = downloads_dir_fn() if downloads_dir_fn is not None else _uc.downloads_dir()
    target_path = dl_dir / safe_name

    _cleanup_stale_installers(dl_dir, keep_names={safe_name, safe_name + ".part"})

    matched_local, actual_local_sha = find_verified_local_installer(target_path, expected_sha, expected_size)
    if matched_local:
        file_size = expected_size
        try:
            file_size = target_path.stat().st_size
        except OSError:
            log.debug("读取本地已校验安装包大小失败: %s", target_path, exc_info=True)
        _update_dl_state(
            status="completed",
            filename=safe_name,
            url=raw_asset_url,
            file_path=str(target_path),
            downloaded_bytes=file_size,
            total_bytes=file_size,
            progress_pct=100.0,
            speed_bps=0.0,
            eta_seconds=0,
            resumed=False,
            already_downloaded=True,
            cancelled=False,
            sha256_expected=expected_sha,
            sha256_actual=actual_local_sha,
            sha256_verified=True,
            mirror_label="本地缓存",
            attempt=1,
            total_attempts=1,
            tried_mirrors=[],
            error="",
            finished_at=datetime.now(UTC).isoformat(),
        )
        snapshot = get_download_status()
        return {
            "ok": True,
            **snapshot,
            "progress": 100.0,
            "path": str(target_path),
        }

    part_path = target_path.with_suffix(target_path.suffix + ".part")
    existing_part = 0
    if part_path.is_file():
        try:
            existing_part = part_path.stat().st_size
        except OSError:
            existing_part = 0
    remaining_bytes = max(0, expected_size - min(existing_part, expected_size)) if expected_size > 0 else 0
    space_ok, space_err = _check_disk_space(dl_dir, remaining_bytes)
    if not space_ok:
        return {
            "ok": False,
            "status": "failed",
            "error": space_err,
        }

    latest_ver = str(info.get("latest_version") or version or "").strip()
    candidate_urls = _resolve_candidate_urls(
        raw_asset_url,
        version=latest_ver,
        filename=safe_name,
        mirror_spec=effective_mirror,
    )
    if not candidate_urls:
        candidate_urls = [raw_asset_url]

    _DL_CANCEL_EVENT.clear()
    _update_dl_state(
        status="downloading",
        filename=safe_name,
        url=candidate_urls[0],
        file_path=str(target_path),
        downloaded_bytes=min(existing_part, expected_size) if expected_size > 0 else existing_part,
        total_bytes=expected_size,
        progress_pct=round(min(existing_part, expected_size) * 100.0 / expected_size, 1) if expected_size > 0 else 0.0,
        speed_bps=0.0,
        eta_seconds=None,
        resumed=existing_part > 0,
        already_downloaded=False,
        cancelled=False,
        sha256_expected=expected_sha,
        sha256_actual="",
        sha256_verified=None,
        mirror_label=_mirror_label(candidate_urls[0]),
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


def _is_windows() -> bool:
    """判断当前是否运行在 Windows 平台（便于单测精准替身而不污染全局 os.name）。"""
    return os.name == "nt"


def _open_path(target: Path) -> None:
    """使用操作系统默认程序打开文件或目录。"""
    if _is_windows():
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


def _launch_silent_installer(target: Path) -> None:
    """在 Windows 下以 Inno Setup 静默升级 + 自动重启参数启动安装包。"""
    if _is_windows() and target.suffix.lower() == ".exe":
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
    _open_path(target)


def open_installer_or_dir(
    *,
    dir_only: bool = False,
    silent: bool = False,
    downloads_dir_fn: Any | None = None,
) -> dict[str, Any]:
    """打开已通过 SHA256 校验的安装包或仅打开 ``downloads/`` 目录。

    参数:
        dir_only: 为 True 时仅打开下载目录，绝不执行任何文件。
        silent: 为 True 时使用 Inno Setup 静默升级并在完成后自动重启新版。
    """
    state = get_download_status()
    file_path = Path(state["file_path"]) if state.get("file_path") else None
    dl_dir = downloads_dir_fn() if downloads_dir_fn is not None else _uc.downloads_dir()
    dl_dir.mkdir(parents=True, exist_ok=True)

    if dir_only:
        _open_path(dl_dir)
        return {"ok": True, "mode": "directory", "path": str(dl_dir), "dir": str(dl_dir), "silent": False}

    unverified = False
    message = ""
    if state.get("status") == "completed" and file_path is not None and file_path.is_file():
        ext_ok = file_path.suffix.lower() in _ALLOWED_INSTALLER_EXTENSIONS
        verified_ok = state.get("sha256_verified") is True
        if ext_ok and verified_ok:
            if silent:
                _launch_silent_installer(file_path)
            else:
                _open_path(file_path)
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

    _open_path(dl_dir)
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
