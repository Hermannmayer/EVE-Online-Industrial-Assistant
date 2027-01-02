"""应用更新检测与安装包多镜像自动切换下载服务。

下载状态管理、后台下载线程与本地打开逻辑见 ``update_download``。
"""

from __future__ import annotations

import concurrent.futures
import re
import threading
import time
import tomllib
import urllib.parse
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core import outbound_http
from core.logger import log
from core.paths import app_root
from core.version import __version__ as DEFAULT_VERSION
from services.infra import update_download as _ud
from services.infra import update_mirror_fallback as _umf
from services.infra import user_settings
from services.infra.update_download import (
    _ALLOWED_INSTALLER_EXTENSIONS,
    _BENCHMARK_FAKEIP_NET,
    _DL_LOCK,
    _DL_STATE,
    _DL_THREAD,
    _LINK_LOCAL_NET,
    _TRUSTED_DOWNLOAD_HOSTS,
    _apply_mirror_template,
    _download_worker,
    _is_blocked_ip,
    _is_github_asset_url,
    _mirror_label,
    _open_path,
    _parse_mirror_templates,
    _resolve_candidate_urls,
    _update_dl_state,
    _validate_download_url,
    _validate_https_host_and_dns,
    get_download_status,
)

__all__ = [
    "DEFAULT_DOWNLOAD_MIRRORS",
    "DEFAULT_VERSION",
    "GITHUB_RELEASES_API_URL",
    "UPDATE_CACHE_TTL_SECONDS",
    "_ALLOWED_INSTALLER_EXTENSIONS",
    "_BENCHMARK_FAKEIP_NET",
    "_CACHE_LOCK",
    "_DL_LOCK",
    "_DL_STATE",
    "_DL_THREAD",
    "_DOWNLOAD_CHUNK_SIZE",
    "_DOWNLOAD_TIMEOUT_SECONDS",
    "_LAST_CHECK_MIRROR",
    "_LAST_CHECK_RESULT",
    "_LAST_CHECK_TS",
    "_LINK_LOCAL_NET",
    "_REQUEST_TIMEOUT_SECONDS",
    "_TRUSTED_DOWNLOAD_HOSTS",
    "_USER_AGENT",
    "_apply_mirror_template",
    "_download_worker",
    "_enrich_sha256_from_official_manifest",
    "_extract_sha256",
    "_fetch_json",
    "_is_blocked_ip",
    "_is_github_asset_url",
    "_is_newer_version",
    "_mirror_label",
    "_normalize_version_tuple",
    "_open_path",
    "_parse_github_release_payload",
    "_parse_manifest_payload",
    "_parse_mirror_templates",
    "_pick_preferred_asset",
    "_resolve_candidate_urls",
    "_ud",
    "_umf",
    "_update_dl_state",
    "_validate_download_url",
    "_validate_https_host_and_dns",
    "check_for_update",
    "cancel_download",
    "downloads_dir",
    "get_current_version",
    "get_download_status",
    "open_installer_or_dir",
    "start_download",
    "user_settings",
]

GITHUB_RELEASES_API_URL = "https://api.github.com/repos/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest"
DEFAULT_DOWNLOAD_MIRRORS: tuple[str, ...] = (
    "https://gh-proxy.com/{url}",
    "https://hk.gh-proxy.com/{url}",
    "https://edgeone.gh-proxy.com/{url}",
    "https://cdn.gh-proxy.com/{url}",
    "https://gh-proxy.org/{url}",
    "https://ghproxy.net/{url}",
)
UPDATE_CACHE_TTL_SECONDS = 12 * 3600
_REQUEST_TIMEOUT_SECONDS = 15.0
_OFFICIAL_RACE_GRACE_SECONDS = 1.2
_DOWNLOAD_TIMEOUT_SECONDS = 25.0
_DOWNLOAD_CHUNK_SIZE = 256 * 1024
_USER_AGENT = "EVE-Online-Industrial-Assistant-Updater/1.0"

_CACHE_LOCK = threading.Lock()
_LAST_CHECK_TS: float = 0.0
_LAST_CHECK_MIRROR: str = ""
_LAST_CHECK_RESULT: dict[str, Any] | None = None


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
    """判断 ``latest`` 是否严格高于 ``current``（预发布版低于同号正式版）。"""
    return _umf.is_newer_version(latest, current, _normalize_version_tuple)


def _extract_sha256(digest: Any) -> str:
    raw = str(digest or "").strip().lower()
    if raw.startswith("sha256:"):
        raw = raw[len("sha256:") :]
    return raw if re.fullmatch(r"[0-9a-f]{64}", raw) else ""


def _fetch_json(
    url: str,
    *,
    timeout: float = _REQUEST_TIMEOUT_SECONDS,
    extra_allowed_hosts: Sequence[str] = (),
) -> dict[str, Any]:
    """发起受限 HTTPS GET 并解析 JSON 对象；支持透传 extra_allowed_hosts 允许自定义镜像重定向。"""
    raw_url = str(url or "").strip()
    is_official = _is_github_asset_url(raw_url) or raw_url == GITHUB_RELEASES_API_URL
    if not is_official:
        ok, reason = _validate_https_host_and_dns(urllib.parse.urlsplit(raw_url))
        if not ok:
            raise ValueError(reason)
    policy = (
        outbound_http.OutboundPolicy.TRUSTED_API if is_official else outbound_http.OutboundPolicy.OFFICIAL_SIGNED_ASSET
    )
    return outbound_http.fetch_json(
        raw_url,
        policy=policy,
        timeout=timeout,
        headers={
            "User-Agent": _USER_AGENT,
            "Accept": "application/json",
        },
        max_bytes=_umf.MAX_JSON_BYTES,
        extra_allowed_hosts=extra_allowed_hosts,
    )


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
                "url": asset_url,
                "raw_url": asset_url,
                "size": int(entry.get("size") or 0),
                "sha256": _extract_sha256(entry.get("sha256")),
            }
        )
    preferred = _pick_preferred_asset(normalized_assets)
    notes = str(data.get("notes") or "")
    raw_release_url = str(data.get("releaseUrl") or data.get("html_url") or "").strip()
    release_url = raw_release_url if raw_release_url.lower().startswith("https://") else ""
    candidates = (
        _resolve_candidate_urls(
            str(preferred["raw_url"]),
            version=latest_version,
            filename=str(preferred["name"]),
            mirror_spec=mirror_prefix,
        )
        if preferred
        else []
    )
    return {
        "ok": True,
        "source": "manifest",
        "manifest_consensus": False,
        "silent_install_allowed": False,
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
        "mirror_candidates": [_mirror_label(u) for u in candidates],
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
                "url": asset_url,
                "raw_url": asset_url,
                "size": int(entry.get("size") or 0),
                "sha256": _extract_sha256(entry.get("digest")),
            }
        )
    preferred = _pick_preferred_asset(normalized_assets)
    notes = str(data.get("body") or "")
    raw_html_url = str(data.get("html_url") or "").strip()
    html_url = raw_html_url if raw_html_url.lower().startswith("https://") else ""
    candidates = (
        _resolve_candidate_urls(
            str(preferred["raw_url"]),
            version=latest_version,
            filename=str(preferred["name"]),
            mirror_spec=mirror_prefix,
        )
        if preferred
        else []
    )
    return {
        "ok": True,
        "source": "github",
        "manifest_consensus": True,
        "silent_install_allowed": True,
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
        "mirror_candidates": [_mirror_label(u) for u in candidates],
        "error": "",
    }


def _enrich_sha256_from_official_manifest(result: dict[str, Any]) -> None:
    """若首选资产缺少 SHA-256，仅直连官方 Release 的 ``update.json`` 尝试补齐校验值。"""
    preferred = result.get("asset")
    if not isinstance(preferred, dict) or preferred.get("sha256"):
        return
    assets = result.get("assets")
    if not isinstance(assets, list):
        return
    manifest_url = ""
    for item in assets:
        if not isinstance(item, dict):
            continue
        if str(item.get("name") or "").strip().lower() == "update.json":
            cand = str(item.get("raw_url") or item.get("url") or "").strip()
            if _is_github_asset_url(cand):
                manifest_url = cand
                break
    if not manifest_url:
        return
    try:
        manifest_data = _fetch_json(manifest_url, timeout=8.0)
    except Exception:
        log.debug("直连官方 update.json 补齐 SHA-256 失败，保留原有结果", exc_info=True)
        return
    m_assets = manifest_data.get("assets")
    if not isinstance(m_assets, list):
        return
    sha_by_name: dict[str, str] = {}
    for entry in m_assets:
        if not isinstance(entry, dict):
            continue
        name = str(entry.get("name") or "").strip().lower()
        sha = _extract_sha256(entry.get("sha256"))
        if name and sha:
            sha_by_name[name] = sha
    for item in assets:
        if not isinstance(item, dict) or item.get("sha256"):
            continue
        name = str(item.get("name") or "").strip().lower()
        if name in sha_by_name:
            item["sha256"] = sha_by_name[name]
    pref_name = str(preferred.get("name") or "").strip().lower()
    if pref_name in sha_by_name:
        preferred["sha256"] = sha_by_name[pref_name]


def start_download(
    url: str | None = None,
    *,
    sha256: str | None = None,
    filename: str | None = None,
    mirror: str | None = None,
    version: str | None = None,
) -> dict[str, Any]:
    """启动更新安装包后台多线路下载（显式注入 check_for_update 与 downloads_dir）。"""
    return _ud.start_download(
        url=url,
        sha256=sha256,
        filename=filename,
        mirror=mirror,
        version=version,
        check_fn=check_for_update,
        downloads_dir_fn=downloads_dir,
    )


def cancel_download() -> dict[str, Any]:
    """请求取消当前正在进行的安装包后台下载，保留 .part 以便断点续传。"""
    return _ud.cancel_download()


def open_installer_or_dir(*, dir_only: bool = False, silent: bool = False) -> dict[str, Any]:
    """打开已校验安装包或所在目录（fail-closed：仅 GitHub API 或多源独立镜像共识允许静默安装）。"""
    allow_silent = False
    with _CACHE_LOCK:
        cached = dict(_LAST_CHECK_RESULT) if _LAST_CHECK_RESULT is not None else None
    if cached is not None and cached.get("ok"):
        allow_silent = _ud._uc.is_silent_install_allowed(cached)
    return _ud.open_installer_or_dir(
        dir_only=dir_only,
        silent=silent,
        allow_silent=allow_silent,
        downloads_dir_fn=downloads_dir,
    )


def check_for_update(*, force: bool = False, mirror: str | None = None) -> dict[str, Any]:
    """双源检测更新（含国内镜像 update.json 兜底），内置 12 小时内存节流缓存。"""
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

    extra_mirror_hosts = _ud._uc.mirror_hosts_from_spec(mirror_prefix)
    if manifest_url:
        try:
            manifest_data = _fetch_json(manifest_url, extra_allowed_hosts=extra_mirror_hosts)
            result = _parse_manifest_payload(
                manifest_data,
                current_version=current_version,
                mirror_prefix=mirror_prefix,
            )
        except Exception as exc:
            log.warning("读取 update_manifest_url 失败，回退 GitHub Releases API: %s", exc)
            errors.append(f"manifest: {exc}")

    if result is None:
        direct_only = mirror_prefix.lower() in ("none", "direct", "off")
        if direct_only:
            try:
                gh_data = _fetch_json(GITHUB_RELEASES_API_URL, timeout=8.0)
                result = _parse_github_release_payload(
                    gh_data,
                    current_version=current_version,
                    mirror_prefix=mirror_prefix,
                )
                _enrich_sha256_from_official_manifest(result)
            except Exception as exc:
                log.warning("检查 GitHub Releases API 失败: %s", exc)
                errors.append(f"github: {exc}")
        else:

            def _probe_github() -> dict[str, Any] | None:
                try:
                    gh_data = _fetch_json(GITHUB_RELEASES_API_URL, timeout=8.0)
                    parsed = _parse_github_release_payload(
                        gh_data,
                        current_version=current_version,
                        mirror_prefix=mirror_prefix,
                    )
                    _enrich_sha256_from_official_manifest(parsed)
                    return parsed if parsed.get("ok") else None
                except Exception as exc:
                    log.warning("检查 GitHub Releases API 失败: %s", exc)
                    errors.append(f"github: {exc}")
                    return None

            def _fetch_mirror_json(url: str, *, timeout: float = 6.0) -> dict[str, Any]:
                try:
                    return _fetch_json(url, timeout=timeout, extra_allowed_hosts=extra_mirror_hosts)
                except TypeError:
                    return _fetch_json(url, timeout=timeout)

            def _probe_mirror() -> dict[str, Any] | None:
                return _umf.try_check_via_mirror_manifest(
                    current_version=current_version,
                    mirror_prefix=mirror_prefix,
                    fetch_json_fn=_fetch_mirror_json,
                    parse_manifest_fn=_parse_manifest_payload,
                )

            def _safe_fut_result(fut: concurrent.futures.Future[dict[str, Any] | None]) -> dict[str, Any] | None:
                try:
                    cand = fut.result()
                except Exception as exc:
                    log.debug("更新源并发检测任务异常: %s", exc)
                    return None
                return cand if isinstance(cand, dict) and cand.get("ok") else None

            executor = concurrent.futures.ThreadPoolExecutor(
                max_workers=2,
                thread_name_prefix="update-check-race",
            )
            try:
                gh_fut = executor.submit(_probe_github)
                mirror_fut = executor.submit(_probe_mirror)
                done, _ = concurrent.futures.wait({gh_fut}, timeout=max(0.0, _OFFICIAL_RACE_GRACE_SECONDS))
                if gh_fut in done:
                    gh_res = _safe_fut_result(gh_fut)
                    result = gh_res if gh_res is not None else _safe_fut_result(mirror_fut)
                elif mirror_fut.done():
                    mirror_res = _safe_fut_result(mirror_fut)
                    result = mirror_res if mirror_res is not None else _safe_fut_result(gh_fut)
                else:
                    pending: set[concurrent.futures.Future[dict[str, Any] | None]] = {gh_fut, mirror_fut}
                    while pending and result is None:
                        finished, pending = concurrent.futures.wait(
                            pending,
                            return_when=concurrent.futures.FIRST_COMPLETED,
                        )
                        if gh_fut in finished:
                            gh_res = _safe_fut_result(gh_fut)
                            if gh_res is not None:
                                result = gh_res
                                break
                        if mirror_fut in finished:
                            mirror_res = _safe_fut_result(mirror_fut)
                            if mirror_res is not None:
                                result = mirror_res
                                break
            finally:
                executor.shutdown(wait=False, cancel_futures=True)

    if result is not None and result.get("ok"):
        result.setdefault("manifest_consensus", result.get("source") in ("github", "github_api"))
        result["silent_install_allowed"] = _ud._uc.is_silent_install_allowed(result)
    if result is not None and result.get("ok") and result.get("has_update") and isinstance(result.get("asset"), dict):
        matched, _local_path, _local_sha = _ud.check_local_verified_installer_for_asset(
            result["asset"],
            silent_install_allowed=bool(result.get("silent_install_allowed")),
            downloads_dir_fn=downloads_dir,
        )
        result["already_downloaded"] = bool(matched)
    elif result is not None:
        result.setdefault("already_downloaded", False)

    if result is None:
        result = {
            "ok": False,
            "source": "none",
            "manifest_consensus": False,
            "silent_install_allowed": False,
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
