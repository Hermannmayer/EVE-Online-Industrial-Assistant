"""
SDE zip 缓存共享工具 — 下载/缓存/加载 SDE 的 YAML 数据文件

被 getitems.py、geticon.py、getimplantdata.py、sde_loader.py 等模块共用。
"""
# ruff: noqa: E402

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import threading

import yaml

from core.logger import log
from core.paths import reference_db_path

CACHE_DIR = os.path.join(os.path.dirname(reference_db_path()), "..", "data")

SDE_ZIP_URL = "https://eve-static-data-export.s3-eu-west-1.amazonaws.com/tranquility/sde.zip"

SDE_ZIP_PATH = os.path.join(CACHE_DIR, "sde.zip")

ZIP_PART_PATH = SDE_ZIP_PATH + ".part"  # 下载中断残留 = 断点，下次 Range 续传

MANIFEST_PATH = os.path.join(CACHE_DIR, "sde_cache_manifest.json")

MANIFEST_VERSION = 1

SDE_LATEST_URL = "https://developers.eveonline.com/static-data/tranquility/latest.jsonl"

_FRESHNESS: dict[str, object] = {}

_DL_MAX_RETRIES = 5

_DL_DEFAULT_BACKOFF = 30.0

YAML_FILES = {
    "typeIDs.yaml",  # ← 缓存名，zip 内实际名为 types.yaml（见 ZIP_LOOKUP）
    "groupIDs.yaml",  # ← 缓存名，zip 内实际名为 groups.yaml（见 ZIP_LOOKUP）
    "marketGroups.yaml",
    "metaGroups.yaml",
    "typeMaterials.yaml",
    "dogmaAttributes.yaml",
    "dogmaEffects.yaml",
    "iconIDs.yaml",
    "categories.yaml",
    "staStations.yaml",
    "stationOperations.yaml",
    "stationServices.yaml",
    "researchAgents.yaml",
    "npcCorporations.yaml",
    "agents.yaml",
}

ZIP_LOOKUP = {
    "typeIDs.yaml": "types.yaml",
    "groupIDs.yaml": "groups.yaml",
}

SDE_SOURCE_ENV = "EVE_SDE_SOURCE"

SDE_SOURCE_LEGACY = "legacy"

SDE_SOURCE_STATIC_DATA = "static-data"

SDE_SELECTABLE_SOURCES = (SDE_SOURCE_LEGACY, SDE_SOURCE_STATIC_DATA)

SDE_ZIP_URL_ENV = "EVE_SDE_ZIP_URL"

SDE_STATIC_DATA_ZIP_TEMPLATE = (
    "https://developers.eveonline.com/static-data/tranquility/eve-online-static-data-{build}-yaml.zip"
)

STATIC_DATA_ZIP_NAMES: dict[str, str] = {
    "typeIDs.yaml": "types.yaml",
    "groupIDs.yaml": "groups.yaml",
    "marketGroups.yaml": "marketGroups.yaml",
    "metaGroups.yaml": "metaGroups.yaml",
    "typeMaterials.yaml": "typeMaterials.yaml",
    "dogmaAttributes.yaml": "dogmaAttributes.yaml",
    "dogmaEffects.yaml": "dogmaEffects.yaml",
    "iconIDs.yaml": "icons.yaml",  # 新源改名（旧源 iconIDs.yaml）
    "categories.yaml": "categories.yaml",
    "staStations.yaml": "npcStations.yaml",  # ← 改名；新成员不含 stationName
    "stationOperations.yaml": "stationOperations.yaml",
    "stationServices.yaml": "stationServices.yaml",
    "npcCorporations.yaml": "npcCorporations.yaml",
}

STATIC_DATA_UNAVAILABLE: frozenset[str] = frozenset({"agents.yaml", "researchAgents.yaml"})

_LAST_RESOLVED_BUILD: int | None = None

UNIVERSE_CACHE_PATH = os.path.join(CACHE_DIR, "universe_data.json")

_YAML_CACHE: dict[str, dict] = {}

_YAML_CACHE_LOCK = threading.Lock()

_load_locks: dict[str, asyncio.Lock] = {}

_zip_dl_lock = threading.Lock()


def cache_path(name: str) -> str:
    return os.path.join(CACHE_DIR, name)


_MAX_ZIP_MEMBER_SIZE = 512 * 1024 * 1024

_MAX_ZIP_COMPRESSION_RATIO = 100

_UNIVERSE_REGION_FILE = "region.yaml"

_UNIVERSE_CONSTELLATION_FILE = "constellation.yaml"

_UNIVERSE_SYSTEM_SUFFIXES = ("solarsystem.yaml", "system.yaml")


def load_yaml(name: str) -> dict:
    """从本地缓存加载 SDE YAML 文件（CSafeLoader 加速；≥1MB 走磁盘 pickle 缓存；进程内二次缓存）

    磁盘 pickle 缓存：typeIDs.yaml（148MB，解析 ~29s）解析一次后持久化到 name.pkl，
    下次加载约 1-2s。SDE 版本更新（yaml 文件 mtime 变化）自动触发重新解析。

    注意：返回的是共享对象，调用方不得修改其内容。
    """
    with _YAML_CACHE_LOCK:
        if name in _YAML_CACHE:
            return _YAML_CACHE[name]
        path = cache_path(name)
        if not os.path.exists(path):
            return {}
        data = _load_yaml_from_disk(name, path)
        _YAML_CACHE[name] = data
        return data


_DISK_CACHE_SIZE_THRESHOLD = 1024 * 1024


def _json_cache_path(name: str) -> str:
    """YAML 解析结果的磁盘 JSON 缓存路径（name.yaml → name.json）"""
    return cache_path(name[: -len(".yaml")] + ".json") if name.endswith(".yaml") else cache_path(name + ".json")


def _restore_int_keys(obj: object) -> object:
    """将 JSON 反序列化后的纯整数字符串键还原为 int。"""
    if isinstance(obj, dict):
        restored = {}
        for k, v in obj.items():
            if isinstance(k, str):
                try:
                    ik = int(k)
                    if str(ik) == k:
                        k = ik
                except ValueError:
                    pass
            restored[k] = _restore_int_keys(v)
        return restored
    if isinstance(obj, list):
        return [_restore_int_keys(item) for item in obj]
    return obj


def _load_yaml_from_disk(name: str, path: str) -> dict:
    """解析 YAML，优先命中磁盘 JSON 缓存（缓存不可用/损坏时静默回退正常解析）"""
    try:
        if os.path.getsize(path) >= _DISK_CACHE_SIZE_THRESHOLD:
            jpath = _json_cache_path(name)
            if os.path.exists(jpath) and os.path.getmtime(jpath) >= os.path.getmtime(path):
                with open(jpath, encoding="utf-8") as f:
                    cached = json.load(f)
                restored = _restore_int_keys(cached)
                return restored if isinstance(restored, dict) else {}
    except Exception:
        log.debug("YAML 磁盘缓存读取失败，回退正常解析", exc_info=True)

    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    with open(path, encoding="utf-8") as f:
        data = yaml.load(f, Loader=loader) or {}

    try:
        if os.path.getsize(path) >= _DISK_CACHE_SIZE_THRESHOLD:
            jpath = _json_cache_path(name)
            os.makedirs(os.path.dirname(jpath), exist_ok=True)
            fd, tmp = tempfile.mkstemp(dir=os.path.dirname(jpath), prefix=".yaml_", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False)
                os.replace(tmp, jpath)
            except Exception:
                try:
                    os.unlink(tmp)
                except OSError:
                    pass
                raise
    except Exception:
        log.debug("YAML JSON 写入失败（只影响下次加载速度）", exc_info=True)
    return data


async def load_yaml_async(name: str) -> dict:
    """异步加载 SDE YAML：首次大文件（typeIDs.yaml 148MB 约 29s）在
    to_thread 中解析，不阻塞事件循环；二次命中进程内缓存（瞬时）。

    按文件名使用独立 asyncio.Lock 双检锁，既避免同文件重复解析，又允许不同文件并行解析。
    """
    if name in _YAML_CACHE:
        return _YAML_CACHE[name]
    lock = _load_locks.get(name)
    if lock is None:
        lock = asyncio.Lock()
        _load_locks[name] = lock
    async with lock:
        if name in _YAML_CACHE:  # double-check：等待期间可能已被其它协程解析
            return _YAML_CACHE[name]
        return await asyncio.to_thread(load_yaml, name)


def clear_yaml_cache() -> None:
    """释放 YAML 解析缓存（初始化完成后调用，释放 typeIDs.yaml 等大文件内存）"""
    with _YAML_CACHE_LOCK:
        _YAML_CACHE.clear()


def reset_async_locks() -> None:
    """重置按文件名隔离的 asyncio.Lock（_load_locks）。

    asyncio.Lock 惰性绑定首次使用的事件循环，初始化重试会新建 asyncio.run()
    导致跨循环复用报错，故每次 asyncio.run 前调用（由 InitService.start 负责）。
    SDE 下载用 threading.Lock（_zip_dl_lock），与事件循环无关，无需重置。
    """
    _load_locks.clear()


# 显式 re-export 原有公开与半公开符号，保持 Facade 与 monkeypatch 兼容
from .sde_download import (  # noqa: E402
    _all_cached as _all_cached,
)
from .sde_download import (
    _backfill_manifest_from_zip as _backfill_manifest_from_zip,
)
from .sde_download import (
    _cached_zip_matches_source as _cached_zip_matches_source,
)
from .sde_download import (
    _download_and_extract as _download_and_extract,
)
from .sde_download import (
    _download_zip as _download_zip,
)
from .sde_download import (
    _drop_stale_zip as _drop_stale_zip,
)
from .sde_download import (
    _read_manifest as _read_manifest,
)
from .sde_download import (
    _resolve_sde_zip_url_sync as _resolve_sde_zip_url_sync,
)
from .sde_download import (
    _retry_after_seconds as _retry_after_seconds,
)
from .sde_download import (
    _sync_ensure_sde_cache as _sync_ensure_sde_cache,
)
from .sde_download import (
    _sync_ensure_zip as _sync_ensure_zip,
)
from .sde_download import (
    _validate_and_finalize as _validate_and_finalize,
)
from .sde_download import (
    _write_manifest as _write_manifest,
)
from .sde_download import (
    _write_yaml_atomic as _write_yaml_atomic,
)
from .sde_download import (
    _zip_build_number as _zip_build_number,
)
from .sde_download import (
    _zip_is_usable as _zip_is_usable,
)
from .sde_download import (
    _zip_layout_source as _zip_layout_source,
)
from .sde_download import (
    _zip_layout_source_quiet as _zip_layout_source_quiet,
)
from .sde_download import (
    _zip_member_name as _zip_member_name,
)
from .sde_download import (
    cached_sde_build as cached_sde_build,
)
from .sde_download import (
    ensure_sde_cache as ensure_sde_cache,
)
from .sde_download import (
    ensure_sde_zip as ensure_sde_zip,
)
from .sde_download import (
    extract_zip_member_atomic as extract_zip_member_atomic,
)
from .sde_download import (
    fetch_latest_sde_build as fetch_latest_sde_build,
)
from .sde_download import (
    get_sde_freshness as get_sde_freshness,
)
from .sde_download import (
    is_sde_stale as is_sde_stale,
)
from .sde_download import (
    sde_source as sde_source,
)
from .sde_download import (
    validate_zip_member as validate_zip_member,
)
from .sde_download import (
    warn_if_sde_stale as warn_if_sde_stale,
)
from .sde_download import (
    yaml_files_for as yaml_files_for,
)
from .sde_universe import (  # noqa: E402
    _attach_universe_geo as _attach_universe_geo,
)
from .sde_universe import (
    _build_name_map as _build_name_map,
)
from .sde_universe import (
    _fast_parse_solarsystem_yaml as _fast_parse_solarsystem_yaml,
)
from .sde_universe import (
    _flat_name_map as _flat_name_map,
)
from .sde_universe import (
    _flat_zip_systems as _flat_zip_systems,
)
from .sde_universe import (
    _localized_name as _localized_name,
)
from .sde_universe import (
    _normalize_system_dir as _normalize_system_dir,
)
from .sde_universe import (
    _parse_universe_chunk as _parse_universe_chunk,
)
from .sde_universe import (
    _parse_universe_chunk_with_names as _parse_universe_chunk_with_names,
)
from .sde_universe import (
    _universe_cache_has_names as _universe_cache_has_names,
)
from .sde_universe import (
    _universe_geo_maps as _universe_geo_maps,
)
from .sde_universe import (
    _universe_path_geo as _universe_path_geo,
)
from .sde_universe import (
    ensure_universe_cache as ensure_universe_cache,
)
from .sde_universe import (
    load_universe_geo as load_universe_geo,
)
from .sde_universe import (
    load_universe_geo_maps as load_universe_geo_maps,
)
