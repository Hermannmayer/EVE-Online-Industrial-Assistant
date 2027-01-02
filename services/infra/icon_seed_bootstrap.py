"""按 iconID 去重的静态图标种子包（icons-seed.zip）极速恢复与本地路径解析。

设计要点：
- 全量 EVE 物品 21,785 个仅对应约 3,371 张不重复 iconID，按 iconID 去重打包后约 12–16 MB。
- 解压到 ``{icon_cache_dir}/_by_icon_id/{icon_id}.png`` 与 ``{icon_cache_dir}/type_to_icon.json``，
  避免在 Windows NTFS 上创建/删除 2 万+ 零碎小文件。
- 优先使用本地预置 ``icons-seed.zip``，缺失时自动通过内置 6 条国内镜像 + GitHub 直连下载。
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path

from core.logger import log
from core.paths import app_root, icon_cache_dir
from core.version import __version__
from services.infra import update_common, update_mirror_fallback, update_service, user_settings

ICONS_SEED_FILENAME = "icons-seed.zip"
BY_ICON_ID_SUBDIR = "_by_icon_id"
TYPE_TO_ICON_FILENAME = "type_to_icon.json"
_ICONS_DOWNLOAD_TIMEOUT = 20.0
_LATEST_ICONS_URL = (
    "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/latest/download/icons-seed.zip"
)
_VERSIONED_ICONS_URL_TEMPLATE = (
    "https://github.com/Hermannmayer/EVE-Online-Industrial-Assistant/releases/download/v{version}/icons-seed.zip"
)
_RESTORE_LOCK = threading.Lock()
_USER_AGENT = "EVE-Online-Industrial-Assistant-IconsSeed/1.0"

_MAP_LOCK = threading.Lock()
_CACHED_MAP_PATH: str = ""
_CACHED_MAP_MTIME: float = -1.0
_CACHED_TYPE_TO_ICON: dict[int, int] = {}


def invalidate_icon_map_cache() -> None:
    """清空内存中的 type_id -> icon_id 映射缓存。"""
    global _CACHED_MAP_PATH, _CACHED_MAP_MTIME, _CACHED_TYPE_TO_ICON
    with _MAP_LOCK:
        _CACHED_MAP_PATH = ""
        _CACHED_MAP_MTIME = -1.0
        _CACHED_TYPE_TO_ICON = {}


def load_type_to_icon_map(cache_dir: str | Path | None = None) -> dict[int, int]:
    """读取去重图标映射表 ``type_to_icon.json``（按文件 mtime 做内存缓存）。"""
    global _CACHED_MAP_PATH, _CACHED_MAP_MTIME, _CACHED_TYPE_TO_ICON
    base_dir = Path(cache_dir) if cache_dir is not None else Path(icon_cache_dir())
    map_path = base_dir / TYPE_TO_ICON_FILENAME
    map_key = str(map_path)
    try:
        st = map_path.stat()
    except OSError:
        return {}
    with _MAP_LOCK:
        if _CACHED_MAP_PATH == map_key and _CACHED_MAP_MTIME == st.st_mtime:
            return _CACHED_TYPE_TO_ICON
        try:
            raw = json.loads(map_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            log.debug("读取 type_to_icon.json 失败", exc_info=True)
            return {}
        parsed: dict[int, int] = {}
        if isinstance(raw, dict):
            for k, v in raw.items():
                try:
                    tid = int(k)
                    iid = int(v)
                    if tid > 0 and iid > 0:
                        parsed[tid] = iid
                except (TypeError, ValueError):
                    continue
        _CACHED_MAP_PATH = map_key
        _CACHED_MAP_MTIME = st.st_mtime
        _CACHED_TYPE_TO_ICON = parsed
        return _CACHED_TYPE_TO_ICON


def resolve_cached_icon_path(type_id: int, *, icon_root: Path | None = None) -> Path | None:
    """解析本地图标文件路径：优先兼容 ``{type_id}.png``，其次查去重 ``_by_icon_id/{icon_id}.png``。"""
    tid = int(type_id)
    if tid <= 0:
        return None
    root = (icon_root or Path(icon_cache_dir())).resolve()
    direct = (root / f"{tid}.png").resolve()
    if direct.parent == root and direct.is_file():
        return direct
    mapping = load_type_to_icon_map()
    icon_id = mapping.get(tid)
    if not icon_id:
        return None
    dedup_dir = (root / BY_ICON_ID_SUBDIR).resolve()
    dedup = (dedup_dir / f"{icon_id}.png").resolve()
    if dedup.parent == dedup_dir and dedup.is_file():
        return dedup
    return None


def present_dedup_type_ids(cache_dir: str | Path | None = None) -> set[int]:
    """返回所有已在去重目录 ``_by_icon_id/`` 中存在对应 PNG 的 ``type_id`` 集合。"""
    base_dir = Path(cache_dir) if cache_dir is not None else Path(icon_cache_dir())
    mapping = load_type_to_icon_map(base_dir)
    if not mapping:
        return set()
    dedup_dir = base_dir / BY_ICON_ID_SUBDIR
    if not dedup_dir.is_dir():
        return set()
    existing_icon_ids: set[int] = set()
    try:
        for entry in dedup_dir.iterdir():
            if entry.suffix.lower() == ".png" and entry.stem.isdigit():
                existing_icon_ids.add(int(entry.stem))
    except OSError:
        return set()
    return {tid for tid, iid in mapping.items() if iid in existing_icon_ids}


def count_dedup_cached_types(cache_dir: str | Path | None = None) -> int:
    """统计已通过去重图标包覆盖的 ``type_id`` 数量；指定目录不存在时返回 0。"""
    target = Path(cache_dir) if cache_dir is not None else Path(icon_cache_dir())
    if not target.is_dir():
        return 0
    return len(present_dedup_type_ids(target))


def find_local_icons_seed_zip() -> Path | None:
    """按优先级定位本地预置 ``icons-seed.zip``。"""
    candidates = (
        Path(app_root()) / "seed" / ICONS_SEED_FILENAME,
        Path(__file__).resolve().parents[2].parent / "seed" / ICONS_SEED_FILENAME,
        Path(__file__).resolve().parents[2]
        / "desktop-electron"
        / "resources"
        / "backend"
        / "seed"
        / ICONS_SEED_FILENAME,
    )
    for path in candidates:
        if path.is_file() and path.stat().st_size > 1024:
            return path
    return None


def _fetch_sums_text_from_release(raw_asset_url: str, *, mirror_spec: str) -> str:
    """尝试从同 Release 目录拉取 SHA256SUMS.txt 文本；失败时返回空串。"""
    if "/" not in raw_asset_url:
        return ""
    sums_url = raw_asset_url.rsplit("/", 1)[0] + "/SHA256SUMS.txt"
    cands = update_service._resolve_candidate_urls(sums_url, filename="SHA256SUMS.txt", mirror_spec=mirror_spec)
    extra_hosts = update_common.mirror_hosts_from_spec(mirror_spec)
    for cand in cands or [sums_url]:
        ok, _ = update_service._validate_download_url(cand, mirror_prefix=mirror_spec)
        if not ok:
            continue
        try:
            req = urllib.request.Request(cand, headers={"User-Agent": _USER_AGENT})
            with update_mirror_fallback.safe_urlopen(req, timeout=6.0, extra_allowed_hosts=extra_hosts) as resp:
                content_type = str(resp.headers.get("Content-Type") or "").lower()
                if "text/html" in content_type:
                    continue
                return bytes(resp.read(256 * 1024)).decode("utf-8", errors="replace")
        except Exception as exc:
            log.debug("拉取图标包校验清单 SHA256SUMS.txt 失败 (%s): %s", update_service._mirror_label(cand), exc)
    return ""


def _download_icons_seed_zip(dest: Path, progress_cb: Callable[[int, str], None] | None = None) -> bool:
    """通过内置 6 条国内镜像 + GitHub 直连下载 ``icons-seed.zip``（含 SHA256SUMS.txt 核验）。"""
    settings = user_settings.load_settings()
    mirror_spec = str(settings.get("update_mirror_prefix") or "").strip()
    ver = __version__.lstrip("vV")
    raw_urls = [
        _VERSIONED_ICONS_URL_TEMPLATE.format(version=ver),
        _LATEST_ICONS_URL,
    ]
    extra_hosts = update_common.mirror_hosts_from_spec(mirror_spec)
    candidates: list[tuple[str, str]] = []
    seen: set[str] = set()
    for raw_url in raw_urls:
        resolved = update_service._resolve_candidate_urls(
            raw_url,
            version=ver,
            filename=ICONS_SEED_FILENAME,
            mirror_spec=mirror_spec,
        )
        for u in resolved or [raw_url]:
            if u not in seen:
                seen.add(u)
                candidates.append((u, raw_url))

    sums_cache: dict[str, str] = {}
    for idx, (cand_url, base_raw_url) in enumerate(candidates, start=1):
        label = update_service._mirror_label(cand_url)
        ok, reason = update_service._validate_download_url(cand_url, mirror_prefix=mirror_spec)
        if not ok:
            log.debug("跳过无效图标包线路 [%s]: %s", label, reason)
            continue
        try:
            if progress_cb:
                progress_cb(8, f"正在通过 {label} 下载去重图标包 ({idx}/{len(candidates)})...")
            req = urllib.request.Request(cand_url, headers={"User-Agent": _USER_AGENT})
            with update_mirror_fallback.safe_urlopen(
                req, timeout=_ICONS_DOWNLOAD_TIMEOUT, extra_allowed_hosts=extra_hosts
            ) as resp:
                content_type = str(resp.headers.get("Content-Type") or "").lower()
                if "text/html" in content_type:
                    raise ValueError("代理返回 HTML 错误页")
                with dest.open("wb") as fh:
                    while chunk := resp.read(256 * 1024):
                        fh.write(chunk)
            if not zipfile.is_zipfile(dest):
                dest.unlink(missing_ok=True)
                continue
            if base_raw_url not in sums_cache:
                sums_cache[base_raw_url] = _fetch_sums_text_from_release(base_raw_url, mirror_spec=mirror_spec)
            sums_text = sums_cache[base_raw_url]
            if sums_text and not update_common.verify_bytes_sha256_from_sums(dest, ICONS_SEED_FILENAME, sums_text):
                dest.unlink(missing_ok=True)
                raise ValueError("icons-seed.zip SHA-256 校验不匹配")
            log.info("去重图标包下载成功: 线路=%s", label)
            return True
        except Exception as exc:
            dest.unlink(missing_ok=True)
            log.debug("图标包线路 [%s] 下载失败: %s", label, exc)
    return False


def try_restore_icons_seed(progress_cb: Callable[[int, str], None] | None = None) -> tuple[bool, str]:
    """尝试从本地预置包或国内加速镜像恢复去重图标包。

    返回 ``(True, 消息)`` 表示恢复成功；``(False, 原因)`` 时调用方应回退逐个拉取。
    """
    with _RESTORE_LOCK:
        return _try_restore_icons_seed_locked(progress_cb=progress_cb)


def _try_restore_icons_seed_locked(progress_cb: Callable[[int, str], None] | None = None) -> tuple[bool, str]:
    cache_dir = Path(icon_cache_dir())
    dedup_dir = cache_dir / BY_ICON_ID_SUBDIR
    map_target = cache_dir / TYPE_TO_ICON_FILENAME

    if count_dedup_cached_types() >= 10_000:
        return True, "去重图标包已就绪"

    with tempfile.TemporaryDirectory(prefix="eve-icons-seed-") as temp_name:
        temp = Path(temp_name)
        seed_zip = find_local_icons_seed_zip()
        if seed_zip is None:
            downloaded = temp / ICONS_SEED_FILENAME
            if not _download_icons_seed_zip(downloaded, progress_cb=progress_cb):
                return False, "未找到本地图标种子包且镜像下载失败"
            seed_zip = downloaded

        if progress_cb:
            progress_cb(65, "正在解压去重图标包...")

        dedup_dir.mkdir(parents=True, exist_ok=True)
        extracted_pngs = 0
        raw_map: bytes | None = None
        try:
            with zipfile.ZipFile(seed_zip, "r") as zf:
                for info in zf.infolist():
                    if info.is_dir():
                        continue
                    norm = info.filename.replace("\\", "/").lstrip("/")
                    if norm == TYPE_TO_ICON_FILENAME:
                        raw_map = zf.read(info)
                        continue
                    parts = norm.split("/")
                    if len(parts) == 2 and parts[0] == "icons" and parts[1].endswith(".png"):
                        stem = parts[1][:-4]
                        if not stem.isdigit():
                            continue
                        target_png = (dedup_dir / f"{stem}.png").resolve()
                        if target_png.parent != dedup_dir.resolve():
                            continue
                        tmp_png = target_png.with_name(f".{target_png.name}.tmp")
                        try:
                            tmp_png.write_bytes(zf.read(info))
                            os.replace(tmp_png, target_png)
                        finally:
                            tmp_png.unlink(missing_ok=True)
                        extracted_pngs += 1
        except Exception as exc:
            log.warning("解压去重图标包失败: %s", exc)
            return False, f"解压图标包失败: {exc}"

        if raw_map is None or extracted_pngs < 100:
            return False, f"图标包内容不完整（icons={extracted_pngs}）"

        try:
            parsed_map = json.loads(raw_map.decode("utf-8"))
            if not isinstance(parsed_map, dict) or len(parsed_map) < 100:
                return False, "图标包 type_to_icon.json 无效"
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return False, f"图标包映射表解析失败: {exc}"

        with tempfile.NamedTemporaryFile(
            prefix=f".{TYPE_TO_ICON_FILENAME}.", suffix=".tmp", dir=str(map_target.parent), delete=False
        ) as tmp_fh:
            tmp_fh.write(raw_map)
            staged_map = Path(tmp_fh.name)
        try:
            os.replace(staged_map, map_target)
        finally:
            staged_map.unlink(missing_ok=True)

    invalidate_icon_map_cache()
    if progress_cb:
        progress_cb(100, f"已通过去重图标包极速恢复（{extracted_pngs} 张去重图标）")
    log.info("已通过去重图标包极速恢复: %d 张唯一图标", extracted_pngs)
    return True, f"已通过去重图标包极速恢复（{extracted_pngs} 张去重图标）"
