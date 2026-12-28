"""国内镜像 update.json 检测兜底：当直连 GitHub Releases API 超时或限流时自动回退。"""

from __future__ import annotations

import urllib.parse
import urllib.request
from typing import Any

from core.logger import log

OFFICIAL_LATEST_MANIFEST_URL = (
    "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest/download/update.json"
)


def try_check_via_mirror_manifest(
    *,
    current_version: str,
    mirror_prefix: str,
) -> dict[str, Any] | None:
    """通过内置国内镜像拉取官方 latest/download/update.json 完成更新检测。"""
    from services.infra import update_service

    candidates = update_service._resolve_candidate_urls(
        OFFICIAL_LATEST_MANIFEST_URL,
        filename="update.json",
        mirror_spec=mirror_prefix,
    )
    for cand_url in candidates:
        ok_u, _ = update_service._validate_download_url(cand_url, mirror_prefix=mirror_prefix)
        if not ok_u:
            continue
        try:
            manifest_data = update_service._fetch_json(cand_url, timeout=8.0)
            parsed = update_service._parse_manifest_payload(
                manifest_data,
                current_version=current_version,
                mirror_prefix=mirror_prefix,
            )
            if parsed.get("ok"):
                parsed["source"] = "mirror_manifest"
                return parsed
        except Exception as exc:
            log.debug("镜像检测 update.json 失败 (%s): %s", update_service._mirror_label(cand_url), exc)
    return None


class _SafeHttpsRedirectHandler(urllib.request.HTTPRedirectHandler):
    """重定向每跳均复验 HTTPS 与公网 DNS，防 302 跳转绕过 SSRF 防护。"""

    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        from services.infra import update_service

        ok, reason = update_service._validate_https_host_and_dns(urllib.parse.urlsplit(str(newurl or "").strip()))
        if not ok:
            raise ValueError(f"重定向目标被拒绝: {reason}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def safe_urlopen(req: urllib.request.Request, *, timeout: float) -> Any:
    """带每跳 SSRF 重定向校验的安全 urlopen。"""
    opener = urllib.request.build_opener(_SafeHttpsRedirectHandler())
    return opener.open(req, timeout=timeout)


MAX_JSON_BYTES = 10 * 1024 * 1024


def is_newer_version(latest: str, current: str, norm_fn: Any) -> bool:
    """SemVer 版本比较：预发布版低于同号正式版。"""
    if not latest:
        return False
    lat_t, cur_t = norm_fn(latest), norm_fn(current)
    if lat_t != cur_t:
        return bool(lat_t > cur_t)
    cur_pre = "-" in str(current or "").strip().lstrip("vV").split("+", 1)[0]
    lat_pre = "-" in str(latest or "").strip().lstrip("vV").split("+", 1)[0]
    return cur_pre and not lat_pre
