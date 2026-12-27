"""
SDE zip 缓存共享工具 — 下载/缓存/加载 SDE 的 YAML 数据文件

被 getitems.py、geticon.py、getimplantdata.py、sde_loader.py 等模块共用。
"""

import asyncio
import json
import os
import shutil
import tempfile
import threading
import time
import zipfile
from collections.abc import Callable, Mapping

import aiohttp
import yaml

from core.logger import log
from core.paths import is_frozen, reference_db_path

CACHE_DIR = os.path.join(os.path.dirname(reference_db_path()), "..", "data")
SDE_ZIP_URL = "https://eve-static-data-export.s3-eu-west-1.amazonaws.com/tranquility/sde.zip"
SDE_ZIP_PATH = os.path.join(CACHE_DIR, "sde.zip")
ZIP_PART_PATH = SDE_ZIP_PATH + ".part"  # 下载中断残留 = 断点，下次 Range 续传

# YAML 提取完成标记：15 个文件全部原子落盘后才写。
# 只按「文件存在」判定会让「提取到一半被杀」的残留被当成完整缓存 ——
# 后续导入缺物品/蓝图数据，表现为数据不完整而不是明确失败，极难排查。
MANIFEST_PATH = os.path.join(CACHE_DIR, "sde_cache_manifest.json")
MANIFEST_VERSION = 1

#: 官方 SDE 发布源的 build 号指针（02-03 A 段）。旧 S3 `sde.zip` 自 2025-07-07 起
#: 被冻结；这个 JSONL 每次启动只请求一次（~100B），用来判断本地缓存是否过期。
#: 真正迁移到新发布源（扁平 102 文件包，`fsd/`/`bsd/`/`universe/` 已消失）属 B 段，
#: 需要逐导入器适配，本轮只做**新鲜度检测与告警**，不做静默重下。
SDE_LATEST_URL = "https://developers.eveonline.com/static-data/tranquility/latest.jsonl"

#: 最近一次新鲜度检查结果（供 UI/诊断读取；`get_sde_freshness()`）。
_FRESHNESS: dict[str, object] = {}

# 下载限流重试：429/503 时按服务端 Retry-After 等待，否则用默认退避
_DL_MAX_RETRIES = 5
_DL_DEFAULT_BACKOFF = 30.0

# 已知的 SDE YAML 文件名（来自 sde.zip/fsd/ 或 bsd/）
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

# 缓存文件名 → zip 内实际文件名（当两者不一致时）
ZIP_LOOKUP = {
    "typeIDs.yaml": "types.yaml",
    "groupIDs.yaml": "groups.yaml",
}

# ════════════════════════════════════════════════════════════════
#  02-03 B 段：可切换的 SDE 发布源（默认旧 S3 保持不变）
# ════════════════════════════════════════════════════════════════
#
# 官方自 2025-07-07 起把 SDE 迁到 `developers.eveonline.com/static-data/`：新包是
# **扁平 102 个 YAML 文件**（根目录直接是 types.yaml/blueprints.yaml/...，没有 fsd/、bsd/、
# universe/ 目录），且部分数据改名/消失（npcStations.yaml 取代 bsd/staStations.yaml 且
# 不含 stationName；agents.yaml / researchAgents.yaml 不再发布；区域/星座/星系名内联在
# mapRegions/mapConstellations/mapSolarSystems.yaml）。
# 本模块只负责「下载缓存 + 布局/字段映射 + 源感知 manifest」；各导入器按映射表适配
# （station 名保护见 sde_loader.write_stations）。

#: 源选择环境变量：`legacy`（默认，旧 S3 冻结包）| `static-data`（官方新扁平包，opt-in）。
SDE_SOURCE_ENV = "EVE_SDE_SOURCE"
SDE_SOURCE_LEGACY = "legacy"
SDE_SOURCE_STATIC_DATA = "static-data"
SDE_SELECTABLE_SOURCES = (SDE_SOURCE_LEGACY, SDE_SOURCE_STATIC_DATA)

#: 显式覆盖 zip URL（测试/内网/固定版本验证用；不改变默认行为）。
SDE_ZIP_URL_ENV = "EVE_SDE_ZIP_URL"

#: 新源 URL 模板：build 号来自 `latest.jsonl`（`SDE_LATEST_URL`）。
SDE_STATIC_DATA_ZIP_TEMPLATE = (
    "https://developers.eveonline.com/static-data/tranquility/eve-online-static-data-{build}-yaml.zip"
)

#: 新源（扁平布局）里「缓存文件名 → zip 成员名」。新源没有 agents/researchAgents，
#: 且 station 数据改名 + 缺字段（stationName 没了）——导入器侧按本表 + 字段映射适配。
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

#: 新源不再发布的文件（导入器必须降级：保留旧库数据、不拿空数据覆盖）。
STATIC_DATA_UNAVAILABLE: frozenset[str] = frozenset({"agents.yaml", "researchAgents.yaml"})

#: 最近一次从 `latest.jsonl` 解析出的 build（下载/提取时记录到 manifest）。
_LAST_RESOLVED_BUILD: int | None = None


def sde_source() -> str:
    """当前 SDE 发布源（`EVE_SDE_SOURCE`，非法值回退 legacy 并告警）。"""
    raw = (os.environ.get(SDE_SOURCE_ENV) or "").strip().lower()
    if not raw:
        return SDE_SOURCE_LEGACY
    if raw not in SDE_SELECTABLE_SOURCES:
        log.warning("未知 %s=%r，回退 legacy（可选: %s）", SDE_SOURCE_ENV, raw, ", ".join(SDE_SELECTABLE_SOURCES))
        return SDE_SOURCE_LEGACY
    return raw


def yaml_files_for(source: str | None = None) -> set[str]:
    """某发布源需要提取到 `data/` 的缓存文件集合（新源少了 agents/researchAgents）。"""
    src = source or sde_source()
    if src == SDE_SOURCE_STATIC_DATA:
        return YAML_FILES - STATIC_DATA_UNAVAILABLE
    return set(YAML_FILES)


def _zip_member_name(zf: zipfile.ZipFile, cache_name: str, source: str) -> str | None:
    """缓存文件名 → zip 内成员名（兼容新旧两种布局；找不到 → None）。"""
    names = zf.namelist()
    if source == SDE_SOURCE_STATIC_DATA:
        exact = STATIC_DATA_ZIP_NAMES.get(cache_name)
        if exact and exact in names:
            return exact
        return None
    target = ZIP_LOOKUP.get(cache_name, cache_name)
    for name in names:
        if name.endswith(target):
            return name
    return None


def _zip_layout_source(zf: zipfile.ZipFile) -> str:
    """从 zip 中央目录判断布局来源：根目录有 types.yaml/_sde.yaml → 新扁平包。"""
    names = set(zf.namelist())
    if "types.yaml" in names or "_sde.yaml" in names or "npcStations.yaml" in names:
        return SDE_SOURCE_STATIC_DATA
    return SDE_SOURCE_LEGACY


def _resolve_sde_zip_url_sync() -> tuple[str, int | None]:
    """同步解析当前源应下载的 zip URL（+ 新源的 build 号）。

    - 测试/内网：`EVE_SDE_ZIP_URL` 显式覆盖（返回 build=None，由 zip 自身 `_sde.yaml` 兜底）。
    - legacy：常量 `SDE_ZIP_URL`。
    - static-data：请求 `latest.jsonl` 拿 build 再拼模板 URL；失败则抛错（opt-in 源不静默降级，
      否则会拿旧包当新源数据）。
    """
    override = (os.environ.get(SDE_ZIP_URL_ENV) or "").strip()
    if override:
        if not override.lower().startswith("https://"):
            raise ValueError(f"{SDE_ZIP_URL_ENV} 必须使用 https:// 协议: {override!r}")
        return override, None
    if sde_source() == SDE_SOURCE_LEGACY:
        return SDE_ZIP_URL, None
    import urllib.request

    try:
        with urllib.request.urlopen(SDE_LATEST_URL, timeout=15) as resp:  # 固定官方 HTTPS 常量
            raw = resp.read().decode("utf-8")
    except OSError as e:
        raise RuntimeError(
            f"新 SDE 源需要先拿到官方 build 号，但请求 {SDE_LATEST_URL} 失败：{e}。"
            f"离线/内网可设 {SDE_ZIP_URL_ENV} 指向已下载的 yaml zip。"
        ) from e
    build: int | None = None
    for line in raw.splitlines():
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("_key") == "sde" and data.get("buildNumber") is not None:
            build = int(data["buildNumber"])
            break
    if build is None:
        raise RuntimeError(f"官方 {SDE_LATEST_URL} 里找不到 sde.buildNumber")
    global _LAST_RESOLVED_BUILD
    _LAST_RESOLVED_BUILD = build
    return SDE_STATIC_DATA_ZIP_TEMPLATE.format(build=build), build


# Universe 数据 JSON 缓存路径（避免每次从 ZIP 解析 50K+ YAML 文件）
UNIVERSE_CACHE_PATH = os.path.join(CACHE_DIR, "universe_data.json")

# 进程内 YAML 解析缓存：避免初始化时反复解析大文件（typeIDs.yaml 148MB 解析 ~29s）
# 初始化完成后由 clear_yaml_cache() 释放，避免长期占用内存
_YAML_CACHE: dict[str, dict] = {}
_YAML_CACHE_LOCK = threading.Lock()

# 大 YAML 首次解析的按文件名并发锁（load_yaml_async 双检锁，允许不同文件并行解析）
_load_locks: dict[str, asyncio.Lock] = {}

# SDE zip 下载+提取的跨线程锁：asyncio.Lock 绑定事件循环，并行初始化步骤
# （items/sde_core/blueprints）及重试跨 asyncio.run 时会报 "bound to a different
# event loop"，并发下载冲突；threading.Lock 与线程/事件循环无关，保证只下载一次。
_zip_dl_lock = threading.Lock()


def cache_path(name: str) -> str:
    return os.path.join(CACHE_DIR, name)


def _all_cached() -> bool:
    """YAML 缓存是否完整：完成标记存在 + 标记内文件集合与当前 YAML_FILES 一致 + 每个文件非空。

    标记缺失一律按未完成处理（升级兼容见 _backfill_manifest_from_zip）。
    """
    try:
        with open(MANIFEST_PATH, encoding="utf-8") as f:
            manifest = json.load(f)
    except (OSError, ValueError):
        return False
    if manifest.get("version") != MANIFEST_VERSION:
        return False
    source = sde_source()
    if set(manifest.get("files") or ()) != yaml_files_for(source):
        return False  # 本版/本源要求的 YAML 集合变了（新增/删除/换源）→ 重新提取
    # 旧 manifest（A 段之前）没记 source：只对 legacy 兼容；static-data 必须重新提取。
    if manifest.get("source") not in (None, source):
        return False
    for fname in yaml_files_for(source):
        path = cache_path(fname)
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            return False
    return True


_MAX_ZIP_MEMBER_SIZE = 512 * 1024 * 1024
_MAX_ZIP_COMPRESSION_RATIO = 100


def validate_zip_member(info: zipfile.ZipInfo) -> None:
    """校验 Zip 成员大小与压缩比，防止 Zip Bomb 与路径穿越。"""
    norm = info.filename.replace("\\", "/")
    if norm.startswith("/") or ".." in norm.split("/"):
        raise ValueError(f"非法 Zip 成员路径: {info.filename!r}")
    if info.file_size < 0 or info.file_size > _MAX_ZIP_MEMBER_SIZE:
        raise ValueError(f"Zip 成员体积超限: {info.filename} ({info.file_size} bytes)")
    if info.file_size > 0:
        if info.compress_size <= 0:
            raise ValueError(f"Zip 成员压缩体积异常: {info.filename}")
        ratio = info.file_size / info.compress_size
        if ratio > _MAX_ZIP_COMPRESSION_RATIO:
            raise ValueError(f"Zip 成员压缩比过高 ({ratio:.1f}x): {info.filename}")


def extract_zip_member_atomic(zf: zipfile.ZipFile, member_name: str, dest_path: str) -> int:
    """校验 Zip 成员并流式原子落盘，返回解压字节数。"""
    info = zf.getinfo(member_name)
    validate_zip_member(info)
    parent = os.path.dirname(dest_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    part = dest_path + ".part"
    try:
        with zf.open(info, "r") as src, open(part, "wb") as dst:
            shutil.copyfileobj(src, dst, length=1024 * 1024)
            dst.flush()
            os.fsync(dst.fileno())
        os.replace(part, dest_path)
        return info.file_size
    except OSError:
        try:
            os.unlink(part)
        except OSError:
            pass
        raise


def _write_yaml_atomic(fname: str, raw: str) -> None:
    """写 <目标>.part 后原子替换 —— 中断只留 .part，目标文件不会是半写状态。"""
    dest = cache_path(fname)
    part = dest + ".part"
    try:
        with open(part, "w", encoding="utf-8") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, dest)
    except OSError:  # 写盘/替换失败：清掉本轮 .part 再上抛
        try:
            os.unlink(part)
        except OSError:
            pass  # 清理时的 OSError（文件不存在等）不值得掩盖原始错误
        raise


def _read_manifest() -> dict:
    """读完成标记；缺失/损坏/版本不符 → 空 dict。"""
    try:
        with open(MANIFEST_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and data.get("version") == MANIFEST_VERSION else {}


def cached_sde_build() -> int | None:
    """本地缓存对应的 SDE build 号；旧 manifest 没记过 → None（= 未知，视同过期）。"""
    build = _read_manifest().get("build")
    try:
        return int(build) if build is not None else None
    except (TypeError, ValueError):
        return None


def is_sde_stale(remote_build: int | None, local_build: int | None) -> bool:
    """官方 build 比本地新（或本地未知）⇒ 过期。官方拿不到时不判过期（离线可用）。"""
    if remote_build is None:
        return False
    return local_build is None or remote_build > local_build


def _zip_build_number(zf: zipfile.ZipFile) -> int | None:
    """从 zip 的 `_sde.yaml`（新发布源的 build 元数据）读 build 号；旧包没有 → None。"""
    try:
        raw = zf.read("_sde.yaml")
        data = yaml.safe_load(raw) or {}
        build = (data.get("sde") or {}).get("buildNumber") if isinstance(data, dict) else None
        return int(build) if build is not None else None
    except (KeyError, ValueError, TypeError, yaml.YAMLError):
        return None


def _write_manifest(build: int | None = None, source: str | None = None) -> None:
    """原子写完成标记（临时文件名唯一，多进程互踩不影响正确性）。

    build = 产生这批 YAML 的 SDE build 号（旧冻结包没有 → None，读端视同未知）；
    source = 这批缓存的发布源（legacy / static-data，换源后 `_all_cached` 判否以触发重导）。
    """
    src = source or sde_source()
    fd, tmp = tempfile.mkstemp(dir=CACHE_DIR, prefix=".manifest_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(
                {"version": MANIFEST_VERSION, "files": sorted(yaml_files_for(src)), "build": build, "source": src},
                f,
            )
        os.replace(tmp, MANIFEST_PATH)
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _backfill_manifest_from_zip() -> bool:
    """升级兼容：老缓存没有标记 → 用 zip 中央目录里的成员大小逐个比对，全对才补写标记。

    比对大小是精确校验（不是「文件存在」的弱化版）：旧版提取是
    `open(dest,"w")` 一次性写整个字符串，中途被杀必然留下尺寸不符的截断文件。
    已知残留漏洞：zip 已被清理时无法校验 → 返回 False，交回正常下载/提取路径。
    """
    if not os.path.exists(SDE_ZIP_PATH):
        return False
    build = None
    try:
        with zipfile.ZipFile(SDE_ZIP_PATH) as zf:
            sizes = {info.filename: info.file_size for info in zf.infolist()}
            build = _zip_build_number(zf)
            source = _zip_layout_source(zf)
    except (zipfile.BadZipFile, OSError):
        return False
    for fname in yaml_files_for(source):
        dest = cache_path(fname)
        if not os.path.exists(dest):
            return False
        if source == SDE_SOURCE_STATIC_DATA:
            zip_name = STATIC_DATA_ZIP_NAMES.get(fname)
            if not zip_name:
                return False
        else:
            zip_name = ZIP_LOOKUP.get(fname, fname)
            matches = [name for name in sizes if name.endswith(zip_name)]
            zip_name = matches[0] if matches else None
        if not zip_name or zip_name not in sizes or sizes[zip_name] != os.path.getsize(dest):
            return False
    _write_manifest(build=build, source=source)
    return True


def _universe_cache_has_names(systems: list) -> bool:
    """universe JSON 缓存有效性：至少一个星系带非空名。

    旧版缓存（名称全空，写入后污染 solar_system 表）应视为损坏，触发重新解析。
    """
    for s in systems:
        if (s.get("solar_system_name") or "").strip():
            return True
    return False


def _validate_and_finalize() -> None:
    """校验 zip 完整性并原子 rename；损坏则删 .part 抛错（下次从头下载）。"""
    try:
        with zipfile.ZipFile(ZIP_PART_PATH) as zf:
            if zf.testzip() is not None:
                raise zipfile.BadZipFile("corrupted member")
    except (zipfile.BadZipFile, zipfile.LargeZipFile):
        os.remove(ZIP_PART_PATH)
        raise
    os.replace(ZIP_PART_PATH, SDE_ZIP_PATH)


def _retry_after_seconds(resp: aiohttp.ClientResponse) -> float:
    """429/503 的等待时长：优先服务端 Retry-After（秒），缺失/非法则用默认退避。"""
    try:
        return max(0.0, float(resp.headers.get("Retry-After", "")))
    except ValueError:
        return _DL_DEFAULT_BACKOFF


async def _download_zip(progress_cb: Callable[[int, str], None] | None = None, url: str | None = None) -> str:
    """下载 SDE zip 到 .part（断点续传 + 流式写盘）。由 _zip_dl_lock 保证串行。

    限流（429/503）不立即失败：按 Retry-After 等待后重试，最多 _DL_MAX_RETRIES 次。
    重试时重新计算 .part 大小与 Range 头，续传位置只前进不回退。
    `url` 省略时按当前源解析（见 `_resolve_sde_zip_url_sync`）。
    """
    download_url = url or _resolve_sde_zip_url_sync()[0]
    timeout = aiohttp.ClientTimeout(total=None, sock_connect=30, sock_read=120)
    for attempt in range(_DL_MAX_RETRIES + 1):
        offset = os.path.getsize(ZIP_PART_PATH) if os.path.exists(ZIP_PART_PATH) else 0
        headers = {"Range": f"bytes={offset}-"} if offset else {}
        async with aiohttp.ClientSession(trust_env=True, timeout=timeout) as session:
            async with session.get(download_url, headers=headers) as resp:
                if resp.status in (429, 503):
                    if attempt >= _DL_MAX_RETRIES:
                        raise RuntimeError(
                            f"SDE 下载持续被限流（HTTP {resp.status}，已重试 {attempt} 次）；"
                            f"已保留断点文件，稍后重试即可续传: {ZIP_PART_PATH}"
                        )
                    wait = _retry_after_seconds(resp)
                    log.warning(
                        "SDE 下载被限流（HTTP %s），%.0fs 后重试（第 %d/%d 次）",
                        resp.status,
                        wait,
                        attempt + 1,
                        _DL_MAX_RETRIES,
                    )
                    await asyncio.sleep(wait)
                    continue
                if resp.status == 206:  # 断点续传
                    mode = "ab"
                    total = int(resp.headers.get("Content-Range", "/0").rsplit("/", 1)[1])
                elif resp.status == 200:  # 服务器不支持 Range → 全量重下
                    offset = 0
                    mode = "wb"
                    total = int(resp.headers.get("Content-Length", 0))
                elif resp.status == 416 and offset > 0:
                    # Range 不满足：.part 已完整（并发下载残留）→ 直接校验完成
                    log.info("SDE 包 Range 不满足（.part 已完整），直接校验...")
                    _validate_and_finalize()
                    return SDE_ZIP_PATH
                else:
                    resp.raise_for_status()
                    return SDE_ZIP_PATH

                log.info(
                    f"下载 SDE 数据包: {total / 1024 / 1024:.1f} MB"
                    + (f"（从 {offset / 1024 / 1024:.1f} MB 续传）" if offset else "")
                )
                t_start = time.time()
                with open(ZIP_PART_PATH, mode) as f:
                    async for chunk in resp.content.iter_chunked(256 * 1024):
                        f.write(chunk)
                        if progress_cb:
                            done = os.path.getsize(ZIP_PART_PATH)
                            elapsed = max(0.001, time.time() - t_start)
                            speed = done / elapsed / 1024 / 1024
                            progress_cb(
                                min(99, int(done / max(total, 1) * 100)),
                                f"SDE 包下载 {done // 1048576}/{total // 1048576} MB ({speed:.1f} MB/s)",
                            )

        _validate_and_finalize()
        return SDE_ZIP_PATH
    raise RuntimeError("SDE 下载重试耗尽")  # 循环内必 return 或 raise，此行只为类型收窄


def _cached_zip_matches_source() -> bool:
    """本地 sde.zip 的**布局**是否与当前源一致（换源后必须重下，不能拿旧包当新源）。"""
    if not os.path.exists(SDE_ZIP_PATH):
        return False
    try:
        with zipfile.ZipFile(SDE_ZIP_PATH) as zf:
            return _zip_layout_source(zf) == sde_source()
    except (zipfile.BadZipFile, OSError):
        return False


def _drop_stale_zip() -> None:
    """换源时删掉与当前源布局不符的旧 zip/.part（可重下；不删已提取的 YAML）。"""
    for path in (SDE_ZIP_PATH, ZIP_PART_PATH):
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError as e:
            log.warning("换源清理旧 SDE 包失败 %s: %s", path, e)


def _sync_ensure_zip(progress_cb: Callable[[int, str], None] | None = None) -> str:
    """线程安全的 zip 下载（threading.Lock 串行，跨线程/事件循环安全）。"""
    with _zip_dl_lock:
        # 只有 opt-in 的新源才做「布局核对 + 换源清理」；legacy 默认路径保持原行为
        # （不多碰文件系统：既有测试按调用次数桩了 os.path.exists）。
        if sde_source() == SDE_SOURCE_STATIC_DATA and not _cached_zip_matches_source():
            _drop_stale_zip()
        if os.path.exists(SDE_ZIP_PATH):
            return SDE_ZIP_PATH
        url, _build = _resolve_sde_zip_url_sync()
        asyncio.run(_download_zip(progress_cb, url))
        return SDE_ZIP_PATH


async def ensure_sde_zip(progress_cb: Callable[[int, str], None] | None = None) -> str:
    """确保 data/sde.zip 完整存在（断点续传 + 流式写盘 + 跨线程串行单飞）。

    - `.part` 残留 → 带 Range 头从断点续传（S3 静态托管支持 206）
    - 流式写盘：`iter_chunked` 边下边写，不再 112MB 全进内存
    - 完成后 zipfile.testzip() 校验，损坏删 `.part` 从头再来
    - 下载在后台线程执行：asyncio.Lock 绑定事件循环，并行步骤及重试跨
      asyncio.run 时不可靠；threading.Lock 与线程/事件循环无关，只下载一次。
    """
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, _sync_ensure_zip, progress_cb)
    return SDE_ZIP_PATH


def _sync_ensure_sde_cache(progress_cb: Callable[[int, str], None] | None = None) -> None:
    """线程安全的下载+提取（threading.Lock 串行）。"""
    with _zip_dl_lock:
        if _all_cached():
            return
        if _backfill_manifest_from_zip():
            log.info("SDE YAML 缓存校验通过（无完成标记），已补写标记，无需重新提取")
            return
        asyncio.run(_download_and_extract(progress_cb))


def _zip_is_usable() -> bool:
    """本地 sde.zip 能否直接复用：存在且成员校验通过。

    损坏的包直接删掉（留着会让每次提取都失败）。没这个检查时，只要走到
    「需要重新提取」，`_download_zip` 就会因为只看 .part 而重下一遍 112MB。
    """
    if not os.path.exists(SDE_ZIP_PATH):
        return False
    try:
        with zipfile.ZipFile(SDE_ZIP_PATH) as zf:
            if zf.testzip() is not None:
                raise zipfile.BadZipFile("corrupted member")
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError) as e:
        log.warning("本地 sde.zip 不可用（%s），删除后重新下载", e)
        try:
            os.remove(SDE_ZIP_PATH)
        except OSError:
            pass  # 删不掉（被占用等）不值得中断下载
        return False
    return True


async def _download_and_extract(progress_cb: Callable[[int, str], None] | None = None) -> None:
    """下载 SDE zip + 提取所需 YAML（由 _zip_dl_lock 保证串行）。

    每个 YAML 先写 .part 再原子替换；全部到位后才写完成标记。
    缺任一文件则不写标记（下次启动重新提取），且不会删除 .part 之外的任何缓存。
    """
    source = sde_source()
    files = yaml_files_for(source)
    if source == SDE_SOURCE_STATIC_DATA and not _cached_zip_matches_source():
        _drop_stale_zip()
    if _zip_is_usable():
        log.info("本地已有可用的 sde.zip（布局=%s），跳过下载，直接提取 YAML", _zip_layout_source_quiet())
    else:
        url, _build = _resolve_sde_zip_url_sync()
        log.info("本地无 SDE 缓存，下载 SDE 数据包（源=%s）... URL: %s", source, url)
        await _download_zip(progress_cb, url)
    log.info("提取 YAML 文件（源=%s）...", source)
    # 清掉上一轮提取残留的 .part（不碰 ZIP_PART_PATH：那是下载断点）
    for fname in files:
        stale = cache_path(fname) + ".part"
        if os.path.exists(stale):
            try:
                os.unlink(stale)
            except OSError as e:
                log.warning("清理提取残留失败 %s: %s", stale, e)

    missing: list[str] = []
    build: int | None = _LAST_RESOLVED_BUILD
    with zipfile.ZipFile(SDE_ZIP_PATH) as zf:
        build = _zip_build_number(zf) or build
        for fname in sorted(files):
            zip_name = _zip_member_name(zf, fname, source)
            if zip_name is None:
                log.warning("SDE 包中未找到 %s (→ %s, 源=%s)", fname, STATIC_DATA_ZIP_NAMES.get(fname, fname), source)
                missing.append(fname)
                continue
            size = extract_zip_member_atomic(zf, zip_name, cache_path(fname))
            log.info("  已缓存: %s (%s) %.1f MB", fname, zip_name, size / 1024 / 1024)

    if missing:
        # 不写标记 → 下次启动重试；此时 _all_cached() 为假，不会把缺文件的缓存当成完整缓存
        log.error("SDE YAML 提取不完整，缺少: %s（未写完成标记，下次启动会重新提取）", ", ".join(missing))
        return
    if source == SDE_SOURCE_STATIC_DATA:
        # 新源不发布 agents/researchAgents：删掉旧源遗留的缓存文件，避免 sde_loader 读到旧数据
        for stale_name in STATIC_DATA_UNAVAILABLE:
            stale_path = cache_path(stale_name)
            if os.path.exists(stale_path):
                try:
                    os.unlink(stale_path)
                    log.info("新源不发布 %s，已移除旧缓存（导入器将保留旧库数据并告警）", stale_name)
                except OSError as e:
                    log.warning("移除旧源遗留缓存失败 %s: %s", stale_path, e)
    _write_manifest(build=build, source=source)
    log.info("SDE YAML 缓存完成（源=%s, build=%s）", source, build)


def _zip_layout_source_quiet() -> str:
    """日志用：本地 zip 布局（读不到 → unknown）。"""
    try:
        with zipfile.ZipFile(SDE_ZIP_PATH) as zf:
            return _zip_layout_source(zf)
    except (zipfile.BadZipFile, OSError):
        return "unknown"


async def ensure_sde_cache(progress_cb: Callable[[int, str], None] | None = None):
    """确保 SDE zip 中所需的 YAML 文件已缓存到本地

    只会下载一次 zip，提取所有需要的 YAML 文件后缓存到 data/ 目录，
    同时将完整 zip 保存到磁盘以便 universe/ 目录遍历。

    下载+提取跨线程单飞（_zip_dl_lock）：items/sde_core/blueprints 等并行步骤
    同时进入时只执行一次，避免并发重复提取 148MB typeIDs.yaml。
    """
    os.makedirs(CACHE_DIR, exist_ok=True)

    if _all_cached():
        sizes = ", ".join(
            f"{fname}={os.path.getsize(cache_path(fname)) / 1024 / 1024:.1f}MB"
            for fname in sorted(YAML_FILES)
            if os.path.exists(cache_path(fname))
        )
        log.info(f"SDE YAML 缓存已就绪 ({sizes})")
        return

    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, _sync_ensure_sde_cache, progress_cb)


async def fetch_latest_sde_build(timeout: int = 10) -> int | None:
    """官方 `latest.jsonl` 的当前 build 号（1 次小请求）。失败/离线 → None。"""
    try:
        async with aiohttp.ClientSession(
            trust_env=True,
            timeout=aiohttp.ClientTimeout(total=timeout),
            headers={"Accept": "application/json", "User-Agent": "EveApp/1.0"},
        ) as session:
            async with session.get(SDE_LATEST_URL) as resp:
                if resp.status != 200:
                    return None
                text = await resp.text()
    except (TimeoutError, aiohttp.ClientError, OSError):
        return None
    for line in text.splitlines():
        try:
            data = json.loads(line)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("_key") == "sde":
            try:
                return int(data["buildNumber"])
            except (KeyError, TypeError, ValueError):
                return None
    return None


async def warn_if_sde_stale() -> dict:
    """02-03 A 段：检测本地 SDE build 是否落后官方并告警（不触发重下/重导）。

    Returns:
        `{"local_build": int|None, "remote_build": int|None, "stale": bool}`；
        网络失败时 `remote_build=None / stale=False`（离线可用，不误报）。
    """
    local = cached_sde_build()
    remote = await fetch_latest_sde_build()
    stale = is_sde_stale(remote, local)
    # 发布模式：整体替换引用（先 `clear()` 再 `update()` 会让并发读看到半空 dict）。
    # 读侧 `get_sde_freshness()` 先取全局引用再 `dict(...)` 快照 —— 要么旧完整 dict、要么新完整 dict。
    global _FRESHNESS
    _FRESHNESS = {"local_build": local, "remote_build": remote, "stale": stale, "source": sde_source()}
    if stale:
        log.warning(
            "SDE 静态数据已过期：本地 build=%s / 官方 build=%s。"
            "本轮只告警不自动重导（新发布源布局适配见 02-03 B 段）；"
            "新物品/新蓝图在适配完成前不会出现在应用里。",
            local,
            remote,
        )
    return get_sde_freshness()


def get_sde_freshness() -> dict:
    """最近一次 SDE 新鲜度检查结果（未检查过 → 空 dict）。

    并发安全：写侧整体替换 `_FRESHNESS` 引用，这里先取引用再拷贝 —— 不会读到「已 clear
    未 update」的半空状态（06-9 同型缺陷；logistics 有同类端到端回归，这里按判定表不重复写）。
    """
    snapshot = _FRESHNESS
    return dict(snapshot)


def _localized_name(data: Mapping) -> str:
    """取本地化名称里的 `en`（再退 `zh`/纯字符串）；没有 → 空串。"""
    name = data.get("name") if isinstance(data, Mapping) else None
    if isinstance(name, str):
        return name
    if isinstance(name, Mapping):
        for key in ("en", "zh"):
            value = name.get(key)
            if value:
                return str(value)
    return ""


def _flat_zip_systems(zf: zipfile.ZipFile) -> list[dict]:
    """新源（扁平布局）`mapSolarSystems.yaml` → 与旧 universe 解析同形的 systems 列表。

    新源把星系/区域/星座信息内联（`mapSolarSystems.yaml` 每项含 name/regionID/
    constellationID/securityStatus/starID），不再有 `universe/` 目录树。
    """
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    systems: list[dict] = []
    try:
        raw = zf.read("mapSolarSystems.yaml").decode("utf-8")
        data = yaml.load(raw, Loader=loader) or {}
    except (KeyError, yaml.YAMLError, UnicodeDecodeError) as e:
        log.warning("新源 mapSolarSystems.yaml 解析失败，universe 数据为空: %s", e)
        return systems
    if not isinstance(data, dict):
        return systems
    for sid, item in data.items():
        if not isinstance(item, dict):
            continue
        try:
            system_id = int(sid)
        except (TypeError, ValueError):
            continue
        rid = item.get("regionID")
        cid = item.get("constellationID")
        security = item.get("securityStatus", item.get("security", 0.0))
        name = _localized_name(item)
        systems.append(
            {
                "solar_system_id": system_id,
                "solar_system_name": name,
                "security": security if security is not None else 0.0,
                "solarSystemID": system_id,
                "solarSystemName": name,
                "region_id": int(rid) if rid is not None else None,
                "constellation_id": int(cid) if cid is not None else None,
                "regionID": int(rid) if rid is not None else None,
                "constellationID": int(cid) if cid is not None else None,
            }
        )
    return systems


def _flat_name_map(zf: zipfile.ZipFile) -> dict[int, str]:
    """新源：从 mapRegions/mapConstellations/mapSolarSystems 的名称内联字段建 `{id: en名}`。"""
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    result: dict[int, str] = {}
    for member in ("mapRegions.yaml", "mapConstellations.yaml", "mapSolarSystems.yaml"):
        try:
            data = yaml.load(zf.read(member).decode("utf-8"), Loader=loader) or {}
        except (KeyError, yaml.YAMLError, UnicodeDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        for raw_id, item in data.items():
            try:
                item_id = int(raw_id)
            except (TypeError, ValueError):
                continue
            name = _localized_name(item) if isinstance(item, Mapping) else ""
            if name:
                result[item_id] = name
    return result


def _build_name_map(zip_path: str) -> dict[int, str]:
    """从 bsd/invNames.yaml 构建 {itemID: itemName} 映射（名称按 itemID 索引）。"""
    json_path = os.path.splitext(zip_path)[0] + "_invnames.json"
    try:
        if os.path.exists(json_path) and os.path.getmtime(json_path) >= os.path.getmtime(zip_path):
            with open(json_path, encoding="utf-8") as f:
                cached = json.load(f)
            if isinstance(cached, dict):
                return {int(k): str(v) for k, v in cached.items()}
    except Exception:
        log.debug("invNames 磁盘缓存读取失败，回退重新解析", exc_info=True)

    result: dict[int, str] = {}
    _Loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    try:
        with zipfile.ZipFile(zip_path, "r") as zf:
            if _zip_layout_source(zf) == SDE_SOURCE_STATIC_DATA:
                result = _flat_name_map(zf)
            else:
                info = zf.getinfo("bsd/invNames.yaml")
                validate_zip_member(info)
                with zf.open(info, "r") as f:
                    rows = yaml.load(f, Loader=_Loader) or []
                for row in rows:
                    if isinstance(row, dict) and row.get("itemName"):
                        try:
                            result[int(row["itemID"])] = row["itemName"]
                        except (TypeError, ValueError):
                            continue
    except Exception as e:
        log.warning("SDE 名称解析失败，星系名将为空: %s", e)
        return result

    try:
        d = os.path.dirname(json_path)
        if d:
            os.makedirs(d, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".invnames_", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False)
            os.replace(tmp, json_path)
        except Exception:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    except Exception:
        log.debug("invNames JSON 写入失败（只影响下次解析速度）", exc_info=True)
    return result


# ════════════════════════════════════════════════════════════
#  universe 路径层级 → 星系所属区域/星座（订单「首位」区域反查依赖）
# ════════════════════════════════════════════════════════════
#
# SDE zip 的 universe/ 是**路径层级**布局（实测 data/sde.zip）：
#   universe/<域>/<区域目录>/region.yaml                      ← 含 regionID
#   universe/<域>/<区域目录>/<星座目录>/constellation.yaml      ← 含 constellationID
#   universe/<域>/<区域目录>/<星座目录>/<星系目录>/solarsystem.yaml
# 星系 YAML 本身**不含** regionID/constellationID，归属只能从路径推。
# ⚠️ 绝不能为回填去解析 8,437 个 solarsystem.yaml：实测单线程约 11 分钟
#    （每文件含 planets/moons/position）。本模块只读 113 个 region.yaml +
#    1,175 个 constellation.yaml（实测 ~1.3s），星系 ID 用目录名/名称反查。

_UNIVERSE_REGION_FILE = "region.yaml"
_UNIVERSE_CONSTELLATION_FILE = "constellation.yaml"
_UNIVERSE_SYSTEM_SUFFIXES = ("solarsystem.yaml", "system.yaml")


def _normalize_system_dir(name: str) -> str:
    """星系目录名 ↔ 库内星系名的宽松匹配键（去空格/大小写/标点）。

    实测 `Old Man Star`（库内名）↔ `OldManStar`（SDE 目录名）这类差异；
    归一后 8,437 个星系只剩 2 个对不上（plexMarketSystem / J140208）。
    """
    return "".join(ch for ch in str(name or "").lower() if ch.isalnum())


def _universe_geo_maps(zf: zipfile.ZipFile) -> tuple[dict[tuple[str, str], int], dict[tuple[str, str, str], int]]:
    """只读 region.yaml + constellation.yaml，返回「路径目录 → ID」两张映射。"""
    region_by_dir: dict[tuple[str, str], int] = {}
    const_by_dir: dict[tuple[str, str, str], int] = {}
    for name in zf.namelist():
        parts = name.split("/")
        if len(parts) == 4 and parts[0] == "universe" and parts[3] == _UNIVERSE_REGION_FILE:
            try:
                data = yaml.safe_load(zf.read(name)) or {}
                region_id = data.get("regionID") if isinstance(data, dict) else None
                if region_id is not None:
                    region_by_dir[(parts[1], parts[2])] = int(region_id)
            except (yaml.YAMLError, UnicodeDecodeError, ValueError, TypeError):
                continue
        elif len(parts) == 5 and parts[0] == "universe" and parts[4] == _UNIVERSE_CONSTELLATION_FILE:
            try:
                data = yaml.safe_load(zf.read(name)) or {}
                constellation_id = data.get("constellationID") if isinstance(data, dict) else None
                if constellation_id is not None:
                    const_by_dir[(parts[1], parts[2], parts[3])] = int(constellation_id)
            except (yaml.YAMLError, UnicodeDecodeError, ValueError, TypeError):
                continue
    return region_by_dir, const_by_dir


def load_universe_geo_maps(zip_path: str) -> tuple[dict[tuple[str, str], int], dict[tuple[str, str, str], int]]:
    """`_universe_geo_maps` 的路径版（供 `asyncio.to_thread` 在后台线程调用）。"""
    with zipfile.ZipFile(zip_path) as zf:
        return _universe_geo_maps(zf)


def _universe_path_geo(
    path: str,
    geo_maps: tuple[dict[tuple[str, str], int], dict[tuple[str, str, str], int]] | None,
) -> tuple[int | None, int | None]:
    """一条 universe 路径 → `(region_id, constellation_id)`（推不出 → None）。"""
    if geo_maps is None:
        return None, None
    parts = path.split("/")
    if len(parts) < 6:
        return None, None
    region_by_dir, const_by_dir = geo_maps
    return region_by_dir.get((parts[1], parts[2])), const_by_dir.get((parts[1], parts[2], parts[3]))


def load_universe_geo(
    zip_path: str,
    name_to_id: Mapping[str, int] | None = None,
) -> dict[int, tuple[int | None, int | None]]:
    """从 SDE zip 的 universe 路径层级解析 `{solar_system_id: (region_id, constellation_id)}`。

    **只读 1,288 个 region/constellation YAML**（不解析星系 YAML，原因见本节注释）。
    星系 ID 的确定顺序：
      1. 星系目录名是数字（abyssal/void 域）→ 直接当 ID；
      2. 否则用 `name_to_id`（调用方给的 星系名→ID 反查，匹配前做 `_normalize_system_dir` 归一）；
      3. 仍匹配不上（归一后实测仅 2 个目录，如 plexMarketSystem/J140208）→ 读该星系
         YAML 的 `solarSystemID` 兜底（只多读个位数文件）。
    推不出 ID 或父级 ID 的项不进结果（调用方保留 NULL，不误写）。
    """
    normalized: dict[str, int] = {}
    for name, system_id in (name_to_id or {}).items():
        key = _normalize_system_dir(name)
        if key:
            normalized.setdefault(key, int(system_id))
    geo: dict[int, tuple[int | None, int | None]] = {}
    with zipfile.ZipFile(zip_path) as zf:
        if _zip_layout_source(zf) == SDE_SOURCE_STATIC_DATA:
            # 新扁平包：mapSolarSystems.yaml 每项直接带 regionID/constellationID
            for system in _flat_zip_systems(zf):
                sid = system.get("solar_system_id")
                if sid is not None:
                    geo[int(sid)] = (system.get("region_id"), system.get("constellation_id"))
            return geo
        geo_maps = _universe_geo_maps(zf)
        for path in zf.namelist():
            if not path.startswith("universe/") or not path.endswith(_UNIVERSE_SYSTEM_SUFFIXES):
                continue
            parts = path.split("/")
            if len(parts) < 6:
                continue
            dir_name = parts[4]
            dir_system_id: int | None = (
                int(dir_name) if dir_name.isdigit() else normalized.get(_normalize_system_dir(dir_name))
            )
            if not dir_system_id:
                # 目录名既不是数字、库内名称也匹配不上：只对这极少数目录读一次该星系
                # YAML 拿权威 solarSystemID，避免留下永久 NULL（也避免每次启动重复回填）。
                try:
                    data = yaml.safe_load(zf.read(path)) or {}
                    raw_id = data.get("solarSystemID")
                except (KeyError, TypeError, ValueError, yaml.YAMLError, UnicodeDecodeError):
                    continue
                if raw_id is None:
                    continue
                try:
                    dir_system_id = int(raw_id)
                except (TypeError, ValueError):
                    continue
            geo[int(dir_system_id)] = _universe_path_geo(path, geo_maps)
    return geo


def _attach_universe_geo(systems: list[dict], geo: Mapping[int, tuple[int | None, int | None]]) -> int:
    """给 systems 附上 `region_id`/`constellation_id`（只填 None，不覆盖已有值）。"""
    filled = 0
    for system in systems:
        raw_system_id = system.get("solar_system_id") or system.get("solarSystemID")
        if raw_system_id is None:
            continue
        try:
            system_id = int(raw_system_id)
        except (TypeError, ValueError):
            continue
        region_id, constellation_id = geo.get(system_id, (None, None))
        if region_id is None and constellation_id is None:
            continue
        if system.get("region_id") is None and region_id is not None:
            system["region_id"] = region_id
            system["regionID"] = region_id
            filled += 1
        if system.get("constellation_id") is None and constellation_id is not None:
            system["constellation_id"] = constellation_id
            system["constellationID"] = constellation_id
    return filled


def _fast_parse_solarsystem_yaml(raw: str, loader: object) -> dict[str, object]:
    """极简逐行提取 solarsystem.yaml 所需的 4 个字段，跳过 planets/moons/position 大块数据。"""
    result: dict[str, object] = {}
    stargates: dict[int, dict[str, int]] = {}
    in_stargates = False
    cur_sg_id: int | None = None

    for line in raw.splitlines():
        if not line or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        if indent == 0:
            in_stargates = False
            cur_sg_id = None
            if stripped.startswith("solarSystemID:"):
                val = stripped.split(":", 1)[1].strip()
                if val.lstrip("-").isdigit():
                    result["solarSystemID"] = int(val)
            elif stripped.startswith("security:"):
                val = stripped.split(":", 1)[1].strip()
                try:
                    result["security"] = float(val)
                except ValueError:
                    pass
            elif stripped.startswith("securityStatus:"):
                val = stripped.split(":", 1)[1].strip()
                try:
                    result["securityStatus"] = float(val)
                except ValueError:
                    pass
            elif stripped.startswith("solarSystemName:"):
                val = stripped.split(":", 1)[1].strip().strip("'\"")
                result["solarSystemName"] = val
            elif stripped == "stargates:":
                in_stargates = True
        elif in_stargates:
            if stripped.endswith(":") and stripped[:-1].isdigit():
                cur_sg_id = int(stripped[:-1])
            elif cur_sg_id is not None and stripped.startswith("destination:"):
                val = stripped.split(":", 1)[1].strip()
                if val.isdigit():
                    stargates[cur_sg_id] = {"destination": int(val)}

    if "solarSystemID" not in result:
        return yaml.load(raw, Loader=loader) or {}
    if stargates:
        result["stargates"] = stargates
    return result


def _parse_universe_chunk(
    paths: list[str],
    zip_path: str,
    name_map: dict[int, str] | None = None,
    geo_maps: tuple[dict[tuple[str, str], int], dict[tuple[str, str, str], int]] | None = None,
) -> tuple[list, list, list, list]:
    """在线程池/进程池 worker 中解析一批 universe YAML 文件（CSafeLoader）

    兼容新旧两种 SDE 格式：
      - 新格式：region/constellation/solarsystem.yaml 仅含 ID，名称走 name_map
        （bsd/invNames.yaml 按 itemID 索引）；stargates 内嵌在 solarsystem.yaml（键 destination）
      - 旧格式：system.yaml 内联 solarSystemName；stargates 独立目录（destinationID）

    Args:
        paths: 该 worker 负责的 universe YAML 路径列表
        zip_path: SDE zip 路径
        name_map: {itemID: itemName} 名称映射（可选，缺失时名称兜底空串）
        geo_maps: `(区域目录→regionID, 星座目录→constellationID)`；星系 YAML 本身没有
            区域归属，必须从**路径层级**推（见本节注释）。None → 不填（region_id=None）

    Returns:
        (regions, constellations, systems, stargates)
    """
    _Loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    name_map = name_map or {}
    regions: list[dict] = []
    constellations: list[dict] = []
    systems: list[dict] = []
    stargates: list[dict] = []

    with zipfile.ZipFile(zip_path, "r") as zf:
        for path in paths:
            try:
                raw = zf.read(path).decode("utf-8")
            except Exception:
                # 吞的是 zip 成员读取/解码异常：单个坏文件不应中断整批解析
                log.debug("universe YAML 成员读取失败，跳过该文件: %s", path, exc_info=True)
                continue

            try:
                if path.endswith("solarsystem.yaml") or path.endswith("system.yaml"):
                    data: dict = _fast_parse_solarsystem_yaml(raw, _Loader)
                else:
                    data = yaml.load(raw, Loader=_Loader) or {}
            except Exception:
                # 吞的是 YAML 语法/结构异常：跳过坏文件继续解析其余（缺星系会在日志可见）
                log.warning("universe YAML 解析失败，跳过该文件: %s", path, exc_info=True)
                continue

            parts = path.split("/")

            if "region.yaml" in path:
                region_id = data.get("regionID")
                if region_id is not None:
                    rid = int(region_id)
                    data["region_id"] = rid
                    data["region_name"] = name_map.get(rid, data.get("regionName", ""))
                    regions.append(data)

            elif "constellation.yaml" in path:
                cid = data.get("constellationID")
                if cid is not None:
                    cid = int(cid)
                    data["constellation_id"] = cid
                    data["constellation_name"] = name_map.get(cid, data.get("constellationName", ""))
                    constellations.append(data)

            elif path.endswith("solarsystem.yaml") or path.endswith("system.yaml"):
                sid = data.get("solarSystemID")
                if sid is not None:
                    sid = int(sid)
                    # 区域/星座归属只能从路径层级推（星系 YAML 里没有 regionID）
                    region_id, constellation_id = _universe_path_geo(path, geo_maps)
                    # 只保留业务字段（写入 solar_system 表用），避免把整个 YAML
                    # （stargates/planets/position 等）塞进 JSON 缓存导致体积膨胀
                    systems.append(
                        {
                            "solar_system_id": sid,
                            "solar_system_name": name_map.get(sid, data.get("solarSystemName", "")),
                            "security": data.get("security", data.get("securityStatus", 0.0)),
                            # 兼容键：write_universe 走 solar_system_id/solarSystemID 等 or 读取
                            "solarSystemID": sid,
                            "solarSystemName": data.get("solarSystemName", ""),
                            "region_id": region_id,
                            "constellation_id": constellation_id,
                            "regionID": region_id,
                            "constellationID": constellation_id,
                        }
                    )
                    # 新格式：stargates 内嵌（键为 stargate_id，值为 {"destination": system_id}）
                    for sg_id, sg in (data.get("stargates") or {}).items():
                        dest = sg.get("destination") if isinstance(sg, dict) else None
                        if dest is not None:
                            stargates.append(
                                {
                                    "stargate_id": int(sg_id),
                                    "solar_system_id": sid,
                                    "destination_system_id": int(dest),
                                }
                            )

            elif "stargates/" in path:
                # 旧格式：独立目录，destinationID
                try:
                    sg_id = int(parts[-1].replace(".yaml", ""))
                    sys_id = int(parts[-3])
                except (ValueError, IndexError):
                    continue
                dest_id = data.get("destinationID")
                if sg_id and dest_id is not None:
                    stargates.append(
                        {
                            "stargate_id": sg_id,
                            "solar_system_id": sys_id,
                            "destination_system_id": int(dest_id),
                        }
                    )

    return regions, constellations, systems, stargates


def _parse_universe_chunk_with_names(
    paths: list[str],
    zip_path: str,
    geo_maps: tuple[dict[tuple[str, str], int], dict[tuple[str, str, str], int]] | None = None,
) -> tuple[list, list, list, list]:
    """进程池 worker：先加载名称映射（pkl 缓存秒级），再解析一批星系 YAML。

    name_map 有 50 万条 itemID→name，若作为参数 pickle 传给每个子进程开销大；
    改为各子进程独立从磁盘 pkl（_build_name_map 缓存）加载，参数只剩 paths/zip_path/geo_maps。
    """
    name_map = _build_name_map(zip_path)
    return _parse_universe_chunk(paths, zip_path, name_map, geo_maps)


async def ensure_universe_cache(progress_cb: Callable[[int, str], None] | None = None):
    """确保 SDE zip 已缓存，解析 universe/ 下全部星系并返回星系数据

    region/constellation 不再作为独立表导入，但**必须用于给星系附区域归属**
    （`solar_system.region_id`，订单「是否在首位」按挂单地点反查区域要用）；
    stargate 无业务读取，仍不解析。

    返回: (regions, constellations, systems, stargates)，其中 regions/constellations/
          stargates 恒为空，systems 为星系 dict 列表（含 region_id / constellation_id，
          由路径层级 geo_maps 附带），供 sde_loader.write_universe 写入。
    """
    await ensure_sde_cache(progress_cb)

    if not os.path.exists(SDE_ZIP_PATH):
        log.warning("SDE 压缩包未缓存，无法处理 universe 数据")
        return [], [], [], []

    # JSON 缓存快速路径：避免每次从 ZIP 解析 6000+ 星系 YAML
    if os.path.exists(UNIVERSE_CACHE_PATH):
        try:
            with open(UNIVERSE_CACHE_PATH, encoding="utf-8") as f:
                data = json.load(f)
            cached_systems = data.get("systems", [])
            cached_source = data.get("source")
            if cached_source not in (None, sde_source()) and cached_source != SDE_SOURCE_LEGACY:
                # 换源（legacy ↔ static-data）→ 旧缓存不可复用（名称/归属口径可能不同）
                log.info("universe 缓存来自其它发布源（%s），丢弃并重新解析", cached_source)
                cached_systems = []
            if not _universe_cache_has_names(cached_systems):
                # 旧缓存星系名全空（写入会污染 solar_system 表）→ 丢弃缓存重新解析
                log.warning("universe 缓存星系名为空，丢弃并重新解析")
            else:
                # 旧缓存（task-15 之前生成的）systems 里没有 region_id/constellation_id：
                # 用路径层级便宜地补上（只读 1,288 个小 YAML，不重解 8,437 个星系文件）。
                # zip 缺失/损坏时保留原缓存继续用（区域归属缺失只影响订单「位次」判定，
                # 绝不能因此让 universe 缓存整体不可用）。
                if any(s.get("region_id") is None for s in cached_systems):
                    name_to_id = {
                        str(s.get("solar_system_name") or ""): int(s.get("solar_system_id") or 0)
                        for s in cached_systems
                        if s.get("solar_system_name")
                    }
                    try:
                        geo = await asyncio.to_thread(load_universe_geo, SDE_ZIP_PATH, name_to_id)
                        filled = _attach_universe_geo(cached_systems, geo)
                        if filled:
                            log.info("universe 缓存已补区域归属: %s 个星系", filled)
                            try:
                                tmp_path = f"{UNIVERSE_CACHE_PATH}.{os.getpid()}.tmp"
                                with open(tmp_path, "w", encoding="utf-8") as wf:
                                    json.dump(data, wf, ensure_ascii=False)
                                os.replace(tmp_path, UNIVERSE_CACHE_PATH)
                            except OSError:
                                log.debug("写回补齐后的 universe 缓存失败（不影响本次使用）", exc_info=True)
                    except (OSError, zipfile.BadZipFile) as e:
                        log.warning("universe 缓存区域归属补齐失败（zip 不可用，保留原缓存）: %s", e)
                log.info(f"Universe JSON 缓存已加载: {len(cached_systems)} systems")
                return [], [], cached_systems, []
        except Exception as e:
            log.warning(f"Universe JSON 缓存读取失败，重新解析: {e}")

    # 新源（扁平 102 文件包）专用快速路径：直接读 mapSolarSystems.yaml（无需 universe/ 目录树）
    try:
        with zipfile.ZipFile(SDE_ZIP_PATH, "r") as zf:
            if _zip_layout_source(zf) == SDE_SOURCE_STATIC_DATA:
                flat_systems = _flat_zip_systems(zf)
                log.info("新源扁平布局：从 mapSolarSystems.yaml 解析 %s 个星系", len(flat_systems))
                try:
                    with open(UNIVERSE_CACHE_PATH, "w", encoding="utf-8") as f:
                        json.dump({"systems": flat_systems, "source": SDE_SOURCE_STATIC_DATA}, f, ensure_ascii=False)
                    log.info("Universe 数据已缓存至: %s（source=static-data）", UNIVERSE_CACHE_PATH)
                except Exception as e:
                    log.warning("Universe JSON 缓存写入失败（不影响使用）: %s", e)
                return [], [], flat_systems, []
    except (zipfile.BadZipFile, OSError):
        pass

    log.info("正在并行解析 universe/ 星系 YAML 文件...")
    if progress_cb:
        progress_cb(10, "解析星系目录...")
    loop = asyncio.get_running_loop()
    # 星系归属只能从路径层级推：先读 113 个 region.yaml + 1,175 个 constellation.yaml（~1.3s）
    geo_maps = await loop.run_in_executor(None, load_universe_geo_maps, SDE_ZIP_PATH)
    # 名称在 bsd/invNames.yaml（按 itemID 索引），解析前先确保主进程构建好
    # invnames.pkl（首次 ~28s，之后秒级；子进程 worker 各自从 pkl 加载）。
    # 同步解析会阻塞事件循环（进度停在 10% 的观感），移入默认线程池执行。
    # 返回值丢弃：主进程只需预热 invnames.pkl 缓存（子进程/线程从磁盘各加载各的）。
    await loop.run_in_executor(None, _build_name_map, SDE_ZIP_PATH)
    with zipfile.ZipFile(SDE_ZIP_PATH, "r") as zf:
        # 只解析星系文件（stargates 无业务使用，跳过；region/constellation 已由
        # geo_maps 从路径层级读好，不单独解析为表）
        all_paths = [
            p
            for p in zf.namelist()
            if p.startswith("universe/") and (p.endswith("solarsystem.yaml") or p.endswith("system.yaml"))
        ]
    total = len(all_paths)
    log.info(f"共 {total} 个星系 YAML 文件需要解析")
    if progress_cb:
        progress_cb(15, f"解析 {total} 个星系 YAML...")

    # 按 CPU 核心数并行切块（yaml 解析为 CPU 密集型）
    workers = min(os.cpu_count() or 2, 8)
    chunks = [all_paths[i::workers] for i in range(workers) if all_paths[i::workers]]

    t0 = time.time()
    systems: list[dict] = []

    # PyYAML C loader 的构造阶段持有 GIL，线程并行无效（8 线程 ≈ 单线程 ~168s），
    # 多进程真并行是唯一出路。文件量小（<200）时进程池启动开销不划算，直接线程池。
    # 冻结环境下 ProcessPoolExecutor 的 spawn 会重入主模块：
    # 无 freeze_support 时子进程挂起且不抛异常，回退兜底救不了 → 一律走线程池。
    if len(all_paths) < 200 or is_frozen():
        results = await asyncio.gather(
            *[asyncio.to_thread(_parse_universe_chunk_with_names, chunk, SDE_ZIP_PATH, geo_maps) for chunk in chunks]
        )
    else:
        try:
            from concurrent.futures import ProcessPoolExecutor

            with ProcessPoolExecutor(max_workers=workers) as pool:
                results = await asyncio.gather(
                    *[
                        loop.run_in_executor(pool, _parse_universe_chunk_with_names, chunk, SDE_ZIP_PATH, geo_maps)
                        for chunk in chunks
                    ]
                )
        except Exception:
            log.warning("多进程解析不可用，回退线程池（较慢）", exc_info=True)
            results = await asyncio.gather(
                *[
                    asyncio.to_thread(_parse_universe_chunk_with_names, chunk, SDE_ZIP_PATH, geo_maps)
                    for chunk in chunks
                ]
            )
    for _r_regions, _r_const, r_sys, _r_sg in results:
        systems.extend(r_sys)

    elapsed = time.time() - t0
    log.info(f"Universe 星系解析完成: {len(systems)} systems（耗时 {elapsed:.0f}s, {workers} workers）")
    if progress_cb:
        progress_cb(70, "星系数据解析完成")

    # 缓存为 JSON（下次启动秒级加载）
    try:
        with open(UNIVERSE_CACHE_PATH, "w", encoding="utf-8") as f:
            json.dump({"systems": systems}, f, ensure_ascii=False)
        log.info(f"Universe 数据已缓存至: {UNIVERSE_CACHE_PATH}")
    except Exception as e:
        log.warning(f"Universe JSON 缓存写入失败（不影响使用）: {e}")

    return [], [], systems, []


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
