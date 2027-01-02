"""应用更新检测与下载模块的共享常量、路径与纯工具函数（消除 update_* 间循环导入）。"""

from __future__ import annotations

import hashlib
import ipaddress
import re
import shutil
import threading
import urllib.parse
from pathlib import Path
from typing import Any

from core import outbound_http
from core.logger import log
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

_PREFERRED_MIRROR_LOCK = threading.Lock()
_PREFERRED_MIRROR_HOST: str = ""


def record_preferred_mirror(url: str) -> None:
    """记录最近一次成功完成检测或下载的镜像主机名，后续自动置顶优先使用。"""
    global _PREFERRED_MIRROR_HOST
    host = (urllib.parse.urlsplit(str(url or "").strip()).hostname or "").strip().lower()
    if not host:
        return
    with _PREFERRED_MIRROR_LOCK:
        _PREFERRED_MIRROR_HOST = host


def get_preferred_mirror() -> str:
    """返回当前记忆的最快镜像主机名；无记录时返回空串。"""
    with _PREFERRED_MIRROR_LOCK:
        return _PREFERRED_MIRROR_HOST


def clear_preferred_mirror(host: str | None = None) -> None:
    """清空优先镜像记忆；传入 host 时仅在匹配当前记忆时清空。"""
    global _PREFERRED_MIRROR_HOST
    target = str(host or "").strip().lower() if host is not None else None
    with _PREFERRED_MIRROR_LOCK:
        if target is None or target == _PREFERRED_MIRROR_HOST:
            _PREFERRED_MIRROR_HOST = ""


def prioritize_candidate_urls(urls: list[str]) -> list[str]:
    """若记忆了优先镜像主机名且在候选列表中命中，将其移至首位并保持其余顺序不变。"""
    if len(urls) <= 1:
        return list(urls)
    preferred = get_preferred_mirror()
    if not preferred:
        return list(urls)
    front: list[str] = []
    rest: list[str] = []
    for item in urls:
        host = (urllib.parse.urlsplit(item).hostname or "").strip().lower()
        if host == preferred and not front:
            front.append(item)
        else:
            rest.append(item)
    return front + rest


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
    return prioritize_candidate_urls(out)


def mirror_hosts_from_spec(mirror_spec: str) -> tuple[str, ...]:
    """从镜像配置串提取去重后的合法镜像模板主机名列表（供重定向白名单透传）。"""
    hosts: list[str] = []
    seen: set[str] = set()
    for tpl in parse_mirror_templates(mirror_spec):
        host = (urllib.parse.urlsplit(tpl).hostname or "").strip().lower()
        if host and host not in seen:
            seen.add(host)
            hosts.append(host)
    return tuple(hosts)


_MULTI_LABEL_PUBLIC_SUFFIXES = frozenset(
    {
        "co.uk",
        "org.uk",
        "ac.uk",
        "com.cn",
        "net.cn",
        "org.cn",
        "gov.cn",
        "edu.cn",
        "com.hk",
        "com.tw",
        "co.jp",
        "ne.jp",
        "or.jp",
        "com.au",
        "net.au",
        "org.au",
    }
)


def mirror_operator_key(host_or_url: str) -> str:
    """提取镜像的独立根域/运营方标识，将同一运营方的多级子域归并为单一投票实体。"""
    raw = str(host_or_url or "").strip()
    if not raw:
        return ""
    raw_host = (urllib.parse.urlsplit(raw).hostname or "") if "://" in raw else raw
    host = raw_host.strip().lower().rstrip(".")
    if not host:
        return ""
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass
    labels = [part for part in host.split(".") if part]
    if len(labels) <= 2:
        return ".".join(labels)
    if ".".join(labels[-2:]) in _MULTI_LABEL_PUBLIC_SUFFIXES and len(labels) >= 3:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def mirror_label(url: str) -> str:
    """返回供界面与日志展示的简洁线路名称。"""
    raw = str(url or "").strip()
    if not raw:
        return "未知线路"
    if outbound_http.is_github_asset_url(raw):
        return "GitHub 直连"
    parsed = urllib.parse.urlsplit(raw)
    return (parsed.hostname or "").strip().lower() or "镜像"


def is_silent_install_allowed(check_result: dict[str, Any] | None) -> bool:
    """判断检测结果是否满足自动静默安装信任条件（官方 GitHub API 或多源独立镜像共识）。"""
    if not isinstance(check_result, dict) or not check_result.get("ok"):
        return False
    source = str(check_result.get("source") or "").strip()
    return source in ("github", "github_api") or bool(check_result.get("manifest_consensus"))


def verify_bytes_sha256_from_sums(data_path: Path, filename: str, sums_text: str) -> bool:
    """在 SHA256SUMS.txt 文本中查找对应文件名条目并核验本地文件摘要；无条目返回 True。"""
    target_lower = filename.strip().lower()
    expected = ""
    for line in sums_text.splitlines():
        parts = line.strip().split()
        if len(parts) < 2:
            continue
        sha = extract_sha256(parts[0])
        entry_name = parts[-1].lstrip("*").strip().lower()
        if sha and entry_name == target_lower:
            expected = sha
            break
    if not expected:
        return True
    actual = compute_file_sha256(data_path)
    return actual == expected


DISK_SAFETY_MARGIN_BYTES: int = 64 * 1024 * 1024
STALE_INSTALLER_PREFIXES: tuple[str, ...] = ("eve-industrial-assistant-",)


def compute_file_sha256(path: Path) -> str:
    """流式计算本地文件 SHA-256（小写十六进制）。"""
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(DOWNLOAD_CHUNK_SIZE)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest().lower()


def safe_installer_name(raw_name: str, fallback_url: str) -> str:
    """规范化安装包文件名，防止路径穿越并限定扩展名白名单。"""
    parsed = urllib.parse.urlparse(fallback_url)
    safe_name = Path(raw_name or Path(parsed.path).name or "EVE-Industrial-Assistant-Setup.exe").name
    if not safe_name or safe_name in (".", "..") or Path(safe_name).suffix.lower() not in ALLOWED_INSTALLER_EXTENSIONS:
        safe_name = "EVE-Industrial-Assistant-Setup.exe"
    return safe_name


def parse_content_range_total(header_val: str | None) -> int:
    """从 Content-Range 响应头（如 'bytes 100-199/500'）解析总字节数。"""
    raw = str(header_val or "").strip()
    if "/" not in raw:
        return 0
    total_part = raw.rsplit("/", 1)[1].strip()
    return int(total_part) if total_part.isdigit() else 0


def cleanup_stale_installers(dl_dir: Path, *, keep_names: set[str]) -> int:
    """清理 downloads/ 下历史版本的旧安装包及残留 .part 文件，仅匹配官方前缀。"""
    if not dl_dir.is_dir():
        return 0
    keep_lower = {name.lower() for name in keep_names}
    removed = 0
    for entry in dl_dir.iterdir():
        if not entry.is_file():
            continue
        lower_name = entry.name.lower()
        if lower_name in keep_lower or not lower_name.startswith(STALE_INSTALLER_PREFIXES):
            continue
        if not (lower_name.endswith(".exe") or lower_name.endswith(".msi") or lower_name.endswith(".part")):
            continue
        try:
            entry.unlink(missing_ok=True)
            removed += 1
        except OSError:
            log.debug("清理旧安装包失败: %s", entry, exc_info=True)
    return removed


def check_disk_space(
    dl_dir: Path,
    required_bytes: int,
    *,
    safety_margin_bytes: int = DISK_SAFETY_MARGIN_BYTES,
) -> tuple[bool, str]:
    """预检目标下载目录所在磁盘是否有足够空间（含安全冗余）。"""
    if required_bytes <= 0:
        return True, ""
    try:
        dl_dir.mkdir(parents=True, exist_ok=True)
        usage = shutil.disk_usage(dl_dir)
    except OSError as exc:
        log.debug("检查磁盘空间失败，跳过预检: %s", exc)
        return True, ""
    needed = required_bytes + safety_margin_bytes
    if usage.free < needed:
        need_mb = round(needed / (1024 * 1024), 1)
        free_mb = round(usage.free / (1024 * 1024), 1)
        return False, f"磁盘可用空间不足（需要约 {need_mb} MB，当前可用 {free_mb} MB）"
    return True, ""
