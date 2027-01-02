"""国内镜像 update.json 检测兜底：当直连 GitHub Releases API 超时或限流时自动回退。"""

from __future__ import annotations

import concurrent.futures
import time
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from typing import Any

from core import outbound_http
from core.logger import log
from services.infra import update_common as _uc

OFFICIAL_LATEST_MANIFEST_URL = (
    "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest/download/update.json"
)
MAX_JSON_BYTES = _uc.MAX_JSON_BYTES
_SafeHttpsRedirectHandler = outbound_http._OfficialRedirectHandler
_CONSENSUS_WAIT_SECONDS = 0.45


def _manifest_fingerprint(parsed: dict[str, Any]) -> tuple[str, str, int]:
    """提取清单共识指纹 (version, sha256, size)。"""
    raw_asset = parsed.get("asset")
    asset: dict[str, Any] = raw_asset if isinstance(raw_asset, dict) else {}
    return (
        str(parsed.get("latest_version") or "").strip().lstrip("vV"),
        _uc.extract_sha256(asset.get("sha256")),
        max(0, int(asset.get("size") or 0)),
    )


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
                extra_allowed_hosts=_uc.mirror_hosts_from_spec(mirror_prefix),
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
            parsed["manifest_consensus"] = False
            parsed["silent_install_allowed"] = False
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
    consensus_window_seconds: float = _CONSENSUS_WAIT_SECONDS,
) -> dict[str, Any] | None:
    """并发拉取多条镜像 update.json；≥2 个不同域名一致时置 manifest_consensus=True。"""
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
    first_hit: tuple[str, dict[str, Any]] | None = None
    hosts_by_fp: dict[tuple[str, str, int], set[str]] = {}
    deadline: float | None = None
    try:
        pending = {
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
        }
        while pending:
            wait_timeout = None if deadline is None else max(0.0, deadline - time.monotonic())
            if deadline is not None and wait_timeout == 0.0:
                break
            done, pending = concurrent.futures.wait(
                pending,
                timeout=wait_timeout,
                return_when=concurrent.futures.FIRST_COMPLETED,
            )
            if not done:
                break
            for fut in done:
                try:
                    hit_url, parsed = fut.result()
                except Exception as exc:
                    log.debug("镜像竞速任务异常: %s", exc)
                    continue
                if parsed is None:
                    continue
                if first_hit is None:
                    first_hit = (hit_url, parsed)
                    deadline = time.monotonic() + max(0.0, consensus_window_seconds)
                host = (urllib.parse.urlsplit(hit_url).hostname or "").strip().lower()
                fp = _manifest_fingerprint(parsed)
                seen_hosts = hosts_by_fp.setdefault(fp, set())
                if host:
                    seen_hosts.add(host)
                if len(seen_hosts) >= 2:
                    parsed["manifest_consensus"] = True
                    parsed["silent_install_allowed"] = True
                    _uc.record_preferred_mirror(hit_url)
                    return parsed
    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    if first_hit is not None:
        hit_url, parsed = first_hit
        parsed["manifest_consensus"] = False
        parsed["silent_install_allowed"] = False
        _uc.record_preferred_mirror(hit_url)
        return parsed
    return None


def safe_urlopen(
    req: urllib.request.Request,
    *,
    timeout: float,
    extra_allowed_hosts: Sequence[str] = (),
) -> Any:
    """委托统一出站网关执行带每跳白名单校验与 Fake-IP 放行的安全 urlopen。"""
    return outbound_http.open_url(
        req,
        policy=outbound_http.OutboundPolicy.OFFICIAL_SIGNED_ASSET,
        timeout=timeout,
        extra_allowed_hosts=extra_allowed_hosts,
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
