"""国内镜像 update.json 检测兜底：当直连 GitHub Releases API 超时或限流时自动回退。"""

from __future__ import annotations

import concurrent.futures
import urllib.request
from collections.abc import Callable
from typing import Any

from core import outbound_http
from core.logger import log
from services.infra import update_common as _uc

OFFICIAL_LATEST_MANIFEST_URL = (
    "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest/download/update.json"
)
MAX_JSON_BYTES = _uc.MAX_JSON_BYTES
_SafeHttpsRedirectHandler = outbound_http._OfficialRedirectHandler


def _fetch_and_parse_mirror_manifest(
    cand_url: str,
    *,
    current_version: str,
    mirror_prefix: str,
    timeout: float,
    fetch_json_fn: Callable[..., dict[str, Any]] | None,
    parse_manifest_fn: Callable[..., dict[str, Any]] | None,
) -> tuple[str, dict[str, Any] | None]:
    """拉取并解析单个镜像的 update.json，成功返回 (url, parsed)。"""
    try:
        if fetch_json_fn is None or parse_manifest_fn is None:
            manifest_data = outbound_http.fetch_json(
                cand_url,
                policy=outbound_http.OutboundPolicy.OFFICIAL_SIGNED_ASSET,
                timeout=timeout,
                headers={"User-Agent": _uc.USER_AGENT, "Accept": "application/json"},
                max_bytes=MAX_JSON_BYTES,
            )
        else:
            manifest_data = fetch_json_fn(cand_url, timeout=timeout)
        if parse_manifest_fn is None:
            return cand_url, None
        parsed = parse_manifest_fn(
            manifest_data,
            current_version=current_version,
            mirror_prefix=mirror_prefix,
        )
        if parsed.get("ok"):
            parsed["source"] = "mirror_manifest"
            return cand_url, parsed
    except Exception as exc:
        log.debug("镜像检测 update.json 失败 (%s): %s", _uc.mirror_label(cand_url), exc)
    return cand_url, None


def try_check_via_mirror_manifest(
    *,
    current_version: str,
    mirror_prefix: str,
    fetch_json_fn: Callable[..., dict[str, Any]] | None = None,
    parse_manifest_fn: Callable[..., dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """并发竞速拉取内置国内镜像的官方 latest/download/update.json，返回首个成功结果并记录最快镜像。"""
    candidates = _uc.resolve_candidate_urls(
        OFFICIAL_LATEST_MANIFEST_URL,
        filename="update.json",
        mirror_spec=mirror_prefix,
    )
    templates = _uc.parse_mirror_templates(mirror_prefix)
    valid_candidates: list[str] = []
    for cand_url in candidates:
        ok_u, _ = outbound_http.validate_official_asset_url(
            cand_url,
            mirror_templates=templates,
            check_dns=False,
        )
        if ok_u:
            valid_candidates.append(cand_url)

    if not valid_candidates:
        return None
    if len(valid_candidates) == 1:
        hit_url, parsed = _fetch_and_parse_mirror_manifest(
            valid_candidates[0],
            current_version=current_version,
            mirror_prefix=mirror_prefix,
            timeout=6.0,
            fetch_json_fn=fetch_json_fn,
            parse_manifest_fn=parse_manifest_fn,
        )
        if parsed is not None:
            _uc.record_preferred_mirror(hit_url)
            return parsed
        return None

    executor = concurrent.futures.ThreadPoolExecutor(
        max_workers=min(4, len(valid_candidates)),
        thread_name_prefix="update-mirror-race",
    )
    try:
        futures = [
            executor.submit(
                _fetch_and_parse_mirror_manifest,
                cand_url,
                current_version=current_version,
                mirror_prefix=mirror_prefix,
                timeout=6.0,
                fetch_json_fn=fetch_json_fn,
                parse_manifest_fn=parse_manifest_fn,
            )
            for cand_url in valid_candidates
        ]
        for fut in concurrent.futures.as_completed(futures):
            try:
                hit_url, parsed = fut.result()
            except Exception as exc:
                log.debug("镜像竞速任务异常: %s", exc)
                continue
            if parsed is not None:
                _uc.record_preferred_mirror(hit_url)
                return parsed
    finally:
        executor.shutdown(wait=False, cancel_futures=True)
    return None


def safe_urlopen(req: urllib.request.Request, *, timeout: float) -> Any:
    """委托统一出站网关执行带每跳校验与 Fake-IP 放行的安全 urlopen。"""
    return outbound_http.open_url(
        req,
        policy=outbound_http.OutboundPolicy.OFFICIAL_SIGNED_ASSET,
        timeout=timeout,
    )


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
