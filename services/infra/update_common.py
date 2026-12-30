"""应用更新检测与下载模块的共享常量、路径与纯工具函数（消除 update_* 间循环导入）。"""

from __future__ import annotations

import re
import urllib.parse
from pathlib import Path
from typing import Any

from core import outbound_http
from core.paths import app_root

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
REQUEST_TIMEOUT_SECONDS = 15.0
DOWNLOAD_TIMEOUT_SECONDS = 25.0
DOWNLOAD_CHUNK_SIZE = 256 * 1024
USER_AGENT = "EVE-Online-Industrial-Assistant-Updater/1.0"
ALLOWED_INSTALLER_EXTENSIONS = frozenset({".exe", ".msi", ".dmg", ".appimage", ".zip"})
MAX_JSON_BYTES = 10 * 1024 * 1024


def downloads_dir() -> Path:
    """返回项目根目录下的 ``downloads/`` 安装包下载目录。"""
    return Path(app_root()) / "downloads"


def extract_sha256(digest: Any) -> str:
    """提取并规范化 64 位小写 SHA-256 摘要，无效返回空串。"""
    raw = str(digest or "").strip().lower()
    if raw.startswith("sha256:"):
        raw = raw[len("sha256:") :]
    return raw if re.fullmatch(r"[0-9a-f]{64}", raw) else ""


def parse_mirror_templates(mirror_spec: str, default_mirrors: tuple[str, ...] = DEFAULT_DOWNLOAD_MIRRORS) -> list[str]:
    """解析用户自定义镜像与内置默认镜像列表为去重后的 HTTPS 模板列表。"""
    spec = str(mirror_spec or "").strip()
    if spec.lower() in ("none", "direct", "off"):
        return []
    raw_items: list[str] = []
    if spec:
        raw_items.extend(re.split(r"[,;\s]+", spec))
    raw_items.extend(default_mirrors)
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


def apply_mirror_template(template: str, asset_url: str, *, version: str = "", filename: str = "") -> str:
    """将资产 URL、版本号与文件名代入镜像模板。"""
    safe_file = urllib.parse.quote(filename or "", safe="")
    return template.replace("{url}", asset_url).replace("{version}", version or "").replace("{file}", safe_file)


def resolve_candidate_urls(
    asset_url: str,
    *,
    version: str = "",
    filename: str = "",
    mirror_spec: str = "",
) -> list[str]:
    """展开官方 GitHub 资产对应的多镜像候选 URL 列表（末尾保留直连兜底）。"""
    raw_url = str(asset_url or "").strip()
    if not raw_url:
        return []
    if not outbound_http.is_github_asset_url(raw_url):
        return [raw_url]
    out: list[str] = []
    seen: set[str] = set()
    for tpl in parse_mirror_templates(mirror_spec):
        cand = apply_mirror_template(tpl, raw_url, version=version, filename=filename)
        if cand and cand not in seen:
            seen.add(cand)
            out.append(cand)
    if raw_url not in seen:
        out.append(raw_url)
    return out


def mirror_label(url: str) -> str:
    """返回供界面与日志展示的简洁线路名称。"""
    raw = str(url or "").strip()
    if not raw:
        return "未知线路"
    if outbound_http.is_github_asset_url(raw):
        return "GitHub 直连"
    parsed = urllib.parse.urlsplit(raw)
    return (parsed.hostname or "").strip().lower() or "镜像"
