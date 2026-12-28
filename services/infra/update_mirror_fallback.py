"""国内镜像 update.json 检测兜底：当直连 GitHub Releases API 超时或限流时自动回退。"""

from __future__ import annotations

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
