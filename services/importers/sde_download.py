"""SDE zip 下载、完整性校验、防 Zip-Bomb 解压与发布源/新鲜度管理。"""

import asyncio
import json
import os
import shutil
import tempfile
import time
import zipfile
from collections.abc import Callable

import aiohttp
import yaml

from core.logger import log


def sde_source() -> str:
    """当前 SDE 发布源（`EVE_SDE_SOURCE`，非法值回退 legacy 并告警）。"""
    from services.importers import sde_constants as _mod

    raw = (os.environ.get(_mod.SDE_SOURCE_ENV) or "").strip().lower()
    if not raw:
        return _mod.SDE_SOURCE_LEGACY
    if raw not in _mod.SDE_SELECTABLE_SOURCES:
        log.warning(
            "未知 %s=%r，回退 legacy（可选: %s）",
            _mod.SDE_SOURCE_ENV,
            raw,
            ", ".join(_mod.SDE_SELECTABLE_SOURCES),
        )
        return _mod.SDE_SOURCE_LEGACY
    return raw


def yaml_files_for(source: str | None = None) -> set[str]:
    """某发布源需要提取到 `data/` 的缓存文件集合（新源少了 agents/researchAgents）。"""
    from services.importers import sde_constants as _mod

    src = source or sde_source()
    if src == _mod.SDE_SOURCE_STATIC_DATA:
        return _mod.YAML_FILES - _mod.STATIC_DATA_UNAVAILABLE
    return set(_mod.YAML_FILES)


def _zip_member_name(zf: zipfile.ZipFile, cache_name: str, source: str) -> str | None:
    """缓存文件名 → zip 内成员名（兼容新旧两种布局；找不到 → None）。"""
    from services.importers import sde_constants as _mod

    names = zf.namelist()
    if source == _mod.SDE_SOURCE_STATIC_DATA:
        exact = _mod.STATIC_DATA_ZIP_NAMES.get(cache_name)
        if exact and exact in names:
            return exact
        return None
    target = _mod.ZIP_LOOKUP.get(cache_name, cache_name)
    for name in names:
        if name.endswith(target):
            return name
    return None


def _zip_layout_source(zf: zipfile.ZipFile) -> str:
    """从 zip 中央目录判断布局来源：根目录有 types.yaml/_sde.yaml → 新扁平包。"""
    from services.importers import sde_constants as _mod

    names = set(zf.namelist())
    if "types.yaml" in names or "_sde.yaml" in names or "npcStations.yaml" in names:
        return _mod.SDE_SOURCE_STATIC_DATA
    return _mod.SDE_SOURCE_LEGACY


def _resolve_sde_zip_url_sync() -> tuple[str, int | None]:
    """同步解析当前源应下载的 zip URL（+ 新源的 build 号）。

    - 测试/内网：`EVE_SDE_ZIP_URL` 显式覆盖（返回 build=None，由 zip 自身 `_sde.yaml` 兜底）。
    - legacy：常量 `SDE_ZIP_URL`。
    - static-data：请求 `latest.jsonl` 拿 build 再拼模板 URL；失败则抛错（opt-in 源不静默降级，
      否则会拿旧包当新源数据）。
    """
    from services.importers import sde_constants as _mod

    override = (os.environ.get(_mod.SDE_ZIP_URL_ENV) or "").strip()
    if override:
        if not override.lower().startswith("https://"):
            raise ValueError(f"{_mod.SDE_ZIP_URL_ENV} 必须使用 https:// 协议: {override!r}")
        return override, None
    if sde_source() == _mod.SDE_SOURCE_LEGACY:
        return _mod.SDE_ZIP_URL, None
    from core.outbound_http import OutboundPolicy, open_url

    try:
        with open_url(_mod.SDE_LATEST_URL, policy=OutboundPolicy.OFFICIAL_SIGNED_ASSET, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
    except OSError as e:
        raise RuntimeError(
            f"新 SDE 源需要先拿到官方 build 号，但请求 {_mod.SDE_LATEST_URL} 失败：{e}。"
            f"离线/内网可设 {_mod.SDE_ZIP_URL_ENV} 指向已下载的 yaml zip。"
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
        raise RuntimeError(f"官方 {_mod.SDE_LATEST_URL} 里找不到 sde.buildNumber")
    _mod._LAST_RESOLVED_BUILD = build
    return _mod.SDE_STATIC_DATA_ZIP_TEMPLATE.format(build=build), build


def _all_cached() -> bool:
    """YAML 缓存是否完整：完成标记存在 + 标记内文件集合与当前 YAML_FILES 一致 + 每个文件非空。

    标记缺失一律按未完成处理（升级兼容见 _backfill_manifest_from_zip）。
    """
    from services.importers import sde_constants as _mod

    try:
        with open(_mod.resolve_manifest_path(), encoding="utf-8") as f:
            manifest = json.load(f)
    except (OSError, ValueError):
        return False
    if manifest.get("version") != _mod.MANIFEST_VERSION:
        return False
    source = sde_source()
    if set(manifest.get("files") or ()) != yaml_files_for(source):
        return False  # 本版/本源要求的 YAML 集合变了（新增/删除/换源）→ 重新提取
    # 旧 manifest（A 段之前）没记 source：只对 legacy 兼容；static-data 必须重新提取。
    if manifest.get("source") not in (None, source):
        return False
    for fname in yaml_files_for(source):
        path = _mod.cache_path(fname)
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            return False
    return True


def validate_zip_member(info: zipfile.ZipInfo) -> None:
    """校验 Zip 成员大小与压缩比，防止 Zip Bomb 与路径穿越。"""
    from services.importers import sde_constants as _mod

    norm = info.filename.replace("\\", "/")
    if norm.startswith("/") or ".." in norm.split("/"):
        raise ValueError(f"非法 Zip 成员路径: {info.filename!r}")
    if info.file_size < 0 or info.file_size > _mod._MAX_ZIP_MEMBER_SIZE:
        raise ValueError(f"Zip 成员体积超限: {info.filename} ({info.file_size} bytes)")
    if info.file_size > 0:
        if info.compress_size <= 0:
            raise ValueError(f"Zip 成员压缩体积异常: {info.filename}")
        ratio = info.file_size / info.compress_size
        if ratio > _mod._MAX_ZIP_COMPRESSION_RATIO:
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
    from services.importers import sde_constants as _mod

    dest = _mod.cache_path(fname)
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
    from services.importers import sde_constants as _mod

    try:
        with open(_mod.resolve_manifest_path(), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and data.get("version") == _mod.MANIFEST_VERSION else {}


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
    from services.importers import sde_constants as _mod

    src = source or sde_source()
    cache_dir = _mod.resolve_cache_dir()
    os.makedirs(cache_dir, exist_ok=True)
    manifest_path = _mod.resolve_manifest_path()
    fd, tmp = tempfile.mkstemp(dir=cache_dir, prefix=".manifest_", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "version": _mod.MANIFEST_VERSION,
                    "files": sorted(yaml_files_for(src)),
                    "build": build,
                    "source": src,
                },
                f,
            )
        os.replace(tmp, manifest_path)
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
    from services.importers import sde_constants as _mod

    sde_zip_path = _mod.resolve_sde_zip_path()
    if not os.path.exists(sde_zip_path):
        return False
    build = None
    try:
        with zipfile.ZipFile(sde_zip_path) as zf:
            sizes = {info.filename: info.file_size for info in zf.infolist()}
            build = _zip_build_number(zf)
            source = _zip_layout_source(zf)
    except (zipfile.BadZipFile, OSError):
        return False
    for fname in yaml_files_for(source):
        dest = _mod.cache_path(fname)
        if not os.path.exists(dest):
            return False
        if source == _mod.SDE_SOURCE_STATIC_DATA:
            zip_name = _mod.STATIC_DATA_ZIP_NAMES.get(fname)
            if not zip_name:
                return False
        else:
            zip_name = _mod.ZIP_LOOKUP.get(fname, fname)
            matches = [name for name in sizes if name.endswith(zip_name)]
            zip_name = matches[0] if matches else None
        if not zip_name or zip_name not in sizes or sizes[zip_name] != os.path.getsize(dest):
            return False
    _write_manifest(build=build, source=source)
    return True


def _validate_and_finalize() -> None:
    """校验 zip 完整性并原子 rename；损坏则删 .part 抛错（下次从头下载）。"""
    from services.importers import sde_constants as _mod

    zip_part_path = _mod.resolve_zip_part_path()
    try:
        with zipfile.ZipFile(zip_part_path) as zf:
            if zf.testzip() is not None:
                raise zipfile.BadZipFile("corrupted member")
    except (zipfile.BadZipFile, zipfile.LargeZipFile):
        os.remove(zip_part_path)
        raise
    os.replace(zip_part_path, _mod.resolve_sde_zip_path())


def _retry_after_seconds(resp: aiohttp.ClientResponse) -> float:
    """429/503 的等待时长：优先服务端 Retry-After（秒），缺失/非法则用默认退避。"""
    from services.importers import sde_constants as _mod

    try:
        return max(0.0, float(resp.headers.get("Retry-After", "")))
    except ValueError:
        return _mod._DL_DEFAULT_BACKOFF


_DL_TOTAL_TIMEOUT_S = 1800.0
_DL_LOW_SPEED_WINDOW_S = 60.0
_DL_LOW_SPEED_LIMIT_BPS = 10 * 1024.0


async def _download_zip(progress_cb: Callable[[int, str], None] | None = None, url: str | None = None) -> str:
    """下载 SDE zip 到 .part（断点续传 + 流式写盘 + 总超时/低速熔断）。由 _zip_dl_lock 保证串行。

    限流（429/503）不立即失败：按 Retry-After 等待后重试，最多 _DL_MAX_RETRIES 次。
    重试时重新计算 .part 大小与 Range 头，续传位置只前进不回退。
    `url` 省略时按当前源解析（见 `_resolve_sde_zip_url_sync`）。
    """
    from services.importers import sde_constants as _mod

    download_url = url or _resolve_sde_zip_url_sync()[0]
    zip_part_path = _mod.resolve_zip_part_path()
    sde_zip_path = _mod.resolve_sde_zip_path()
    max_retries = _mod._DL_MAX_RETRIES
    dl_deadline = time.monotonic() + _DL_TOTAL_TIMEOUT_S
    timeout = aiohttp.ClientTimeout(total=_DL_TOTAL_TIMEOUT_S, sock_connect=30, sock_read=120)
    for attempt in range(max_retries + 1):
        if time.monotonic() >= dl_deadline:
            raise TimeoutError(f"SDE 下载超出总超时 {_DL_TOTAL_TIMEOUT_S:.0f}s，已保留断点文件: {zip_part_path}")
        offset = os.path.getsize(zip_part_path) if os.path.exists(zip_part_path) else 0
        headers = {"Range": f"bytes={offset}-"} if offset else {}
        async with aiohttp.ClientSession(trust_env=True, timeout=timeout) as session:
            async with session.get(download_url, headers=headers) as resp:
                if resp.status in (429, 503):
                    if attempt >= max_retries:
                        raise RuntimeError(
                            f"SDE 下载持续被限流（HTTP {resp.status}，已重试 {attempt} 次）；"
                            f"已保留断点文件，稍后重试即可续传: {zip_part_path}"
                        )
                    wait = _retry_after_seconds(resp)
                    log.warning(
                        "SDE 下载被限流（HTTP %s），%.0fs 后重试（第 %d/%d 次）",
                        resp.status,
                        wait,
                        attempt + 1,
                        max_retries,
                    )
                    await asyncio.sleep(wait)
                    continue
                if resp.status == 206:  # 断点续传
                    cr = str(resp.headers.get("Content-Range") or "").strip()
                    range_ok = False
                    total = 0
                    if cr.lower().startswith("bytes ") and "/" in cr:
                        span_part, total_part = cr[6:].split("/", 1)
                        if "-" in span_part:
                            start_str = span_part.split("-", 1)[0].strip()
                            if start_str.isdigit() and int(start_str) == offset:
                                range_ok = True
                                total = int(total_part) if total_part.strip().isdigit() else 0
                    if range_ok:
                        mode = "ab"
                    else:
                        log.warning(
                            "SDE 206 Content-Range 异常或偏移不匹配 (%s, expected=%s)，回退全量重下", cr, offset
                        )
                        offset = 0
                        mode = "wb"
                        total = (
                            int(resp.headers.get("Content-Length", 0))
                            if str(resp.headers.get("Content-Length", "")).isdigit()
                            else 0
                        )
                elif resp.status == 200:  # 服务器不支持 Range → 全量重下
                    offset = 0
                    mode = "wb"
                    total = int(resp.headers.get("Content-Length", 0))
                elif resp.status == 416 and offset > 0:
                    # Range 不满足：.part 已完整（并发下载残留）→ 直接校验完成
                    log.info("SDE 包 Range 不满足（.part 已完整），直接校验...")
                    _validate_and_finalize()
                    return sde_zip_path
                else:
                    resp.raise_for_status()
                    return sde_zip_path

                log.info(
                    f"下载 SDE 数据包: {total / 1024 / 1024:.1f} MB"
                    + (f"（从 {offset / 1024 / 1024:.1f} MB 续传）" if offset else "")
                )
                t_start = time.time()
                window_start = time.monotonic()
                window_bytes = 0
                with open(zip_part_path, mode) as f:
                    async for chunk in resp.content.iter_chunked(256 * 1024):
                        now_mono = time.monotonic()
                        if now_mono >= dl_deadline:
                            raise TimeoutError(
                                f"SDE 下载超出总超时 {_DL_TOTAL_TIMEOUT_S:.0f}s，已保留断点文件: {zip_part_path}"
                            )
                        f.write(chunk)
                        window_bytes += len(chunk)
                        win_elapsed = now_mono - window_start
                        if win_elapsed >= _DL_LOW_SPEED_WINDOW_S:
                            bps = window_bytes / max(win_elapsed, 0.001)
                            if bps < _DL_LOW_SPEED_LIMIT_BPS:
                                raise RuntimeError(
                                    f"SDE 下载持续低速（{bps / 1024:.1f} KB/s < "
                                    f"{_DL_LOW_SPEED_LIMIT_BPS / 1024:.1f} KB/s），"
                                    f"已熔断并保留断点文件: {zip_part_path}"
                                )
                            window_start = now_mono
                            window_bytes = 0
                        if progress_cb:
                            done = os.path.getsize(zip_part_path)
                            elapsed = max(0.001, time.time() - t_start)
                            speed = done / elapsed / 1024 / 1024
                            progress_cb(
                                min(99, int(done / max(total, 1) * 100)),
                                f"SDE 包下载 {done // 1048576}/{total // 1048576} MB ({speed:.1f} MB/s)",
                            )

        _validate_and_finalize()
        return sde_zip_path
    raise RuntimeError("SDE 下载重试耗尽")  # 循环内必 return 或 raise，此行只为类型收窄


def _cached_zip_matches_source() -> bool:
    """本地 sde.zip 的**布局**是否与当前源一致（换源后必须重下，不能拿旧包当新源）。"""
    from services.importers import sde_constants as _mod

    sde_zip_path = _mod.resolve_sde_zip_path()
    if not os.path.exists(sde_zip_path):
        return False
    try:
        with zipfile.ZipFile(sde_zip_path) as zf:
            return _zip_layout_source(zf) == sde_source()
    except (zipfile.BadZipFile, OSError):
        return False


def _drop_stale_zip() -> None:
    """换源时删掉与当前源布局不符的旧 zip/.part（可重下；不删已提取的 YAML）。"""
    from services.importers import sde_constants as _mod

    for path in (_mod.resolve_sde_zip_path(), _mod.resolve_zip_part_path()):
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError as e:
            log.warning("换源清理旧 SDE 包失败 %s: %s", path, e)


def _sync_ensure_zip(progress_cb: Callable[[int, str], None] | None = None) -> str:
    """线程安全的 zip 下载（threading.Lock 串行，跨线程/事件循环安全）。"""
    from services.importers import sde_constants as _mod

    with _mod._zip_dl_lock:
        # 只有 opt-in 的新源才做「布局核对 + 换源清理」；legacy 默认路径保持原行为
        # （不多碰文件系统：既有测试按调用次数桩了 os.path.exists）。
        if sde_source() == _mod.SDE_SOURCE_STATIC_DATA and not _cached_zip_matches_source():
            _drop_stale_zip()
        if os.path.exists(_mod.resolve_sde_zip_path()):
            return _mod.resolve_sde_zip_path()
        url, _build = _resolve_sde_zip_url_sync()
        asyncio.run(_download_zip(progress_cb, url))
        return _mod.resolve_sde_zip_path()


async def ensure_sde_zip(progress_cb: Callable[[int, str], None] | None = None) -> str:
    """确保 data/sde.zip 完整存在（断点续传 + 流式写盘 + 跨线程串行单飞）。

    - `.part` 残留 → 带 Range 头从断点续传（S3 静态托管支持 206）
    - 流式写盘：`iter_chunked` 边下边写，不再 112MB 全进内存
    - 完成后 zipfile.testzip() 校验，损坏删 `.part` 从头再来
    - 下载在后台线程执行：asyncio.Lock 绑定事件循环，并行步骤及重试跨
      asyncio.run 时不可靠；threading.Lock 与线程/事件循环无关，只下载一次。
    """
    from services.importers import sde_constants as _mod

    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, _sync_ensure_zip, progress_cb)
    return _mod.resolve_sde_zip_path()


def _sync_ensure_sde_cache(progress_cb: Callable[[int, str], None] | None = None) -> None:
    """线程安全的下载+提取（threading.Lock 串行）。"""
    from services.importers import sde_constants as _mod

    with _mod._zip_dl_lock:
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
    from services.importers import sde_constants as _mod

    sde_zip_path = _mod.resolve_sde_zip_path()
    if not os.path.exists(sde_zip_path):
        return False
    try:
        with zipfile.ZipFile(sde_zip_path) as zf:
            if zf.testzip() is not None:
                raise zipfile.BadZipFile("corrupted member")
    except (zipfile.BadZipFile, zipfile.LargeZipFile, OSError) as e:
        log.warning("本地 sde.zip 不可用（%s），删除后重新下载", e)
        try:
            os.remove(sde_zip_path)
        except OSError:
            pass  # 删不掉（被占用等）不值得中断下载
        return False
    return True


async def _download_and_extract(progress_cb: Callable[[int, str], None] | None = None) -> None:
    """下载 SDE zip + 提取所需 YAML（由 _zip_dl_lock 保证串行）。

    每个 YAML 先写 .part 再原子替换；全部到位后才写完成标记。
    缺任一文件则不写标记（下次启动重新提取），且不会删除 .part 之外的任何缓存。
    """
    from services.importers import sde_constants as _mod

    source = sde_source()
    files = yaml_files_for(source)
    if source == _mod.SDE_SOURCE_STATIC_DATA and not _cached_zip_matches_source():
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
        stale = _mod.cache_path(fname) + ".part"
        if os.path.exists(stale):
            try:
                os.unlink(stale)
            except OSError as e:
                log.warning("清理提取残留失败 %s: %s", stale, e)

    missing: list[str] = []
    build: int | None = _mod._LAST_RESOLVED_BUILD
    with zipfile.ZipFile(_mod.resolve_sde_zip_path()) as zf:
        build = _zip_build_number(zf) or build
        for fname in sorted(files):
            zip_name = _zip_member_name(zf, fname, source)
            if zip_name is None:
                log.warning(
                    "SDE 包中未找到 %s (→ %s, 源=%s)",
                    fname,
                    _mod.STATIC_DATA_ZIP_NAMES.get(fname, fname),
                    source,
                )
                missing.append(fname)
                continue
            size = extract_zip_member_atomic(zf, zip_name, _mod.cache_path(fname))
            log.info("  已缓存: %s (%s) %.1f MB", fname, zip_name, size / 1024 / 1024)

    if missing:
        # 不写标记 → 下次启动重试；此时 _all_cached() 为假，不会把缺文件的缓存当成完整缓存
        log.error("SDE YAML 提取不完整，缺少: %s（未写完成标记，下次启动会重新提取）", ", ".join(missing))
        return
    if source == _mod.SDE_SOURCE_STATIC_DATA:
        # 新源不发布 agents/researchAgents：删掉旧源遗留的缓存文件，避免 sde_loader 读到旧数据
        for stale_name in _mod.STATIC_DATA_UNAVAILABLE:
            stale_path = _mod.cache_path(stale_name)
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
    from services.importers import sde_constants as _mod

    try:
        with zipfile.ZipFile(_mod.resolve_sde_zip_path()) as zf:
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
    from services.importers import sde_constants as _mod

    os.makedirs(_mod.resolve_cache_dir(), exist_ok=True)

    if _all_cached():
        sizes = ", ".join(
            f"{fname}={os.path.getsize(_mod.cache_path(fname)) / 1024 / 1024:.1f}MB"
            for fname in sorted(_mod.YAML_FILES)
            if os.path.exists(_mod.cache_path(fname))
        )
        log.info(f"SDE YAML 缓存已就绪 ({sizes})")
        return

    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, _sync_ensure_sde_cache, progress_cb)


async def fetch_latest_sde_build(timeout: int = 10) -> int | None:
    """官方 `latest.jsonl` 的当前 build 号（1 次小请求）。失败/离线 → None。"""
    from services.importers import sde_constants as _mod

    try:
        async with aiohttp.ClientSession(
            trust_env=True,
            timeout=aiohttp.ClientTimeout(total=timeout),
            headers={"Accept": "application/json", "User-Agent": "EveApp/1.0"},
        ) as session:
            async with session.get(_mod.SDE_LATEST_URL) as resp:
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
    from services.importers import sde_constants as _mod

    local = cached_sde_build()
    remote = await fetch_latest_sde_build()
    stale = is_sde_stale(remote, local)
    # 发布模式：整体替换引用（先 `clear()` 再 `update()` 会让并发读看到半空 dict）。
    # 读侧 `get_sde_freshness()` 先取全局引用再 `dict(...)` 快照 —— 要么旧完整 dict、要么新完整 dict。
    _mod._FRESHNESS = {
        "local_build": local,
        "remote_build": remote,
        "stale": stale,
        "source": sde_source(),
    }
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
    from services.importers import sde_constants as _mod

    snapshot = _mod._FRESHNESS
    return dict(snapshot)
