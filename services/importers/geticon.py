"""
geticon.py — 从 EVE Image Server 批量拉取物品图标

用共享的 SDE 缓存（typeIDs.yaml）预筛出有图标的物品，跳过无图标条目。
按 iconID 去重，相同图标只下载一次后复制到其余 type_id。

图标缓存位置：data/caches/icons/{type_id}.png
"""

import asyncio
import os
import sys
from pathlib import Path

import aiohttp

from core.logger import log
from core.paths import icon_cache_dir, reference_db_path

# ── 配置 ──
ICON_CACHE_DIR = Path(icon_cache_dir())
ESI_IMAGE_BASE = "https://images.evetech.net/types"
CONCURRENCY = 100  # 并发数（EVE Image Server 可承受）
ICON_SIZE = 64  # 图标尺寸(px): 32, 64, 128, 256

ICON_CACHE_DIR.mkdir(parents=True, exist_ok=True)


def _load_type_ids_with_icons() -> set[int]:
    """从 SDE 缓存（typeIDs.yaml）读取有 iconID 的 type_id，避免无效请求"""
    from services.importers.sde_cache import load_yaml

    data = load_yaml("typeIDs.yaml")
    if not data:
        return set()

    result = set()
    for tid_str, tdata in data.items():
        tid = int(tid_str) if isinstance(tid_str, str) else tid_str
        if tid < 178:
            continue
        # 必须给三元表达式加括号：`or` 优先级高于 `if/else`，不加会解析为
        # (iconID or iconID) if isinstance(icon, dict) else 0 → 无 icon 键时恒为 0
        icon_id = tdata.get("iconID") or (
            tdata.get("icon", {}).get("iconID") if isinstance(tdata.get("icon"), dict) else 0
        )
        if icon_id and int(icon_id) > 0:
            result.add(tid)
    return result


def _get_type_ids_from_db() -> list[int]:
    """从数据库获取所有可交易物品（兜底方案）"""
    import sqlite3

    db_path = reference_db_path()
    if not os.path.exists(db_path):
        log.error(f"数据库不存在: {db_path}")
        return []

    conn = sqlite3.connect(db_path, timeout=30.0)
    conn.execute("PRAGMA busy_timeout = 30000")
    cursor = conn.cursor()
    cursor.execute("SELECT type_id FROM item WHERE market_group_id IS NOT NULL AND market_group_id > 0")
    type_ids = [row[0] for row in cursor.fetchall()]
    conn.close()
    return type_ids


def _load_type_icon_map() -> dict[int, int]:
    """从 typeIDs.yaml 构建 {type_id: iconID} 映射，用于 iconID 去重"""
    from services.importers.sde_cache import load_yaml

    data = load_yaml("typeIDs.yaml")
    if not data:
        return {}

    result: dict[int, int] = {}
    for tid_str, tdata in data.items():
        tid = int(tid_str) if isinstance(tid_str, str) else tid_str
        if tid < 178:
            continue
        icon_id = tdata.get("iconID") or 0
        if not icon_id:
            icon = tdata.get("icon", {})
            if isinstance(icon, dict):
                icon_id = icon.get("iconID", 0)
        if icon_id and int(icon_id) > 0:
            result[tid] = int(icon_id)
    return result


def _build_icon_groups(type_ids: list[int], type_icon_map: dict[int, int]) -> dict[int, list[int]]:
    """按 iconID 对 type_id 分组，相同 iconID 的 type 共享同一个图标文件"""
    groups: dict[int, list[int]] = {}
    for tid in type_ids:
        icon_id = type_icon_map.get(tid, tid)  # 无映射时以自身为分组 key
        groups.setdefault(icon_id, []).append(tid)
    return groups


async def download_icon(
    session: aiohttp.ClientSession,
    type_id: int,
    semaphore: asyncio.Semaphore,
    progress: list,
) -> bool:
    """为单个 type_id 下载图标（向后兼容包装，委托给 download_icon_for_group）"""
    return await download_icon_for_group(session, type_id, [type_id], semaphore, progress)


def _current_icon_cache_dir() -> Path:
    """运行期动态获取并确保图标缓存目录存在，兼容 EVE_ASSISTANT_APP_ROOT 切换。"""
    cache_dir = Path(icon_cache_dir())
    cache_dir.mkdir(parents=True, exist_ok=True)
    return cache_dir


async def download_icon_for_group(
    session: aiohttp.ClientSession,
    icon_id: int,
    type_ids: list[int],
    semaphore: asyncio.Semaphore,
    progress: list,
    count: int | None = None,
) -> bool:
    """为同一 iconID 的一组 type_id 下载/复制图标（组内只下载一次）。

    状态处理：
      - 200 → 写 .png + 复制组内
      - 400/404 → 确定性失败（服务端拒绝该 type / 无图标），写 .noicon，不重试
      - 429 → 读 Retry-After 后重试（最多 3 次）
      - 5xx/超时/ClientError → 瞬态失败，重试；耗尽后不写 .noicon（下次可重试）
    """
    cache_dir = _current_icon_cache_dir()
    representative = type_ids[0]
    dest_path = cache_dir / f"{representative}.png"
    # 进度按「这组实际缺文件的数量」加，不是整组长度：组代表已有 png 时只是复制，
    # 把整组都记成「已处理」会让进度跑得比真实缺口快（界面上看到的总数也会虚高）。
    step = len(type_ids) if count is None else max(0, int(count))
    noicon_path = cache_dir / f"{representative}.noicon"

    def _write_png_atomic(target: Path, payload: bytes) -> None:
        tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        try:
            tmp.write_bytes(payload)
            os.replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)

    # 检查代表 type_id 的缓存状态；命中时补齐组内缺失的复制文件
    if dest_path.exists():
        icon_data = dest_path.read_bytes()
        for dup_tid in type_ids[1:]:
            dup_path = cache_dir / f"{dup_tid}.png"
            if not dup_path.exists():
                _write_png_atomic(dup_path, icon_data)
        progress[0] += step
        return True
    if noicon_path.exists():
        progress[0] += step
        return False

    # 下载代表 type_id 的图标（100 并发 + 瞬态错误最多重试 3 次）
    url = f"{ESI_IMAGE_BASE}/{representative}/icon?size={ICON_SIZE}"
    for attempt in range(3):
        retry_wait = 0.0
        async with semaphore:
            try:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                    if resp.status == 200:
                        icon_data = await resp.read()
                        _write_png_atomic(dest_path, icon_data)
                        # 为组内其他 type_id 复制图标（不重复下载）
                        for dup_tid in type_ids[1:]:
                            dup_path = cache_dir / f"{dup_tid}.png"
                            if not dup_path.exists():
                                _write_png_atomic(dup_path, icon_data)
                        progress[1] += 1
                        progress[0] += step
                        return True
                    if resp.status in (400, 404):
                        # 确定性失败（EVE Image Server 对无图标/被拒 type 返回 400 或 404）：
                        # 永久标记 noicon，重试不会改变结果
                        for dup_tid in type_ids:
                            (cache_dir / f"{dup_tid}.noicon").touch()
                        progress[0] += step
                        return False
                    if resp.status == 429:
                        retry_after = resp.headers.get("Retry-After", "30")
                        wait = int(retry_after) if retry_after.isdigit() else 30
                        log.warning(f"  icon_id={icon_id} 429 限流，等待 {wait}s 后重试 ({attempt + 1}/3)")
                        retry_wait = float(min(wait, 60))
                    else:
                        # 其他 5xx 等瞬态错误：不标记 noicon，等待后重试
                        log.warning(f"  icon_id={icon_id} HTTP {resp.status}（瞬态，不标记 noicon）")
                        retry_wait = 1.0
            except (TimeoutError, aiohttp.ClientError) as e:
                log.warning(f"  icon_id={icon_id} (代表 type_id={representative}) 下载异常: {e}（下次可重试）")
                retry_wait = 1.0
        if retry_wait > 0:
            await asyncio.sleep(retry_wait)

    # 3 次重试耗尽（瞬态失败）：跳过本次，不写 noicon，下次初始化可重试
    log.warning(f"  icon_id={icon_id} 重试 3 次仍失败，跳过（未标记 noicon）")
    progress[0] += step
    return False


def _cached_names() -> set[str]:
    """缓存目录里现有的文件名（一次 scandir）。

    2 万个 type 逐个 `Path.exists()` 在 Windows 上要几秒（每次都要走一遍 Win32 属性查询）；
    目录名集合一次读出来，后面的「这组还要不要处理」就是纯内存判断。
    """
    try:
        with os.scandir(_current_icon_cache_dir()) as entries:
            return {entry.name for entry in entries if entry.is_file()}
    except OSError:
        # 吞的是「目录不存在/不可读」：当作全都没有，下载函数会自己建文件或失败
        return set()


def _pending_groups(icon_groups: dict[int, list[int]], names: set[str]) -> list[tuple[int, list[int], int]]:
    """只留还有文件缺失的组，并带上「这组缺几个 type 的文件」。

    组代表已有 png 但组内还缺复制件的组**仍然保留**：`download_icon_for_group` 遇到这种组
    会直接把已有的 PNG 复制过去，不发请求（补复制也必须走到，否则那些 type 永远缺图标）。
    返回值里的第三个元素用于进度计数：只算真正缺文件的 type，不能按整组长度算。
    """
    pending: list[tuple[int, list[int], int]] = []
    for icon_id, tids in icon_groups.items():
        missing = sum(1 for tid in tids if f"{tid}.png" not in names and f"{tid}.noicon" not in names)
        if missing:
            pending.append((icon_id, tids, missing))
    return pending


async def download_all(session: aiohttp.ClientSession, type_ids: list, progress_cb=None):
    """批量下载图标（按 iconID 去重，相同图标只下载一次，**已缓存的整组跳过**）。

    用户报过「本来只缺 3000 个，下载一部分后像在全部重新下载」：老实现把全部
    `type_ids`（约 2 万，含大量已缓存的）都塞进队列，进度也按全部计数 —— 已缓存的
    虽然不发请求，但进度条从 0 走到 2 万，界面上就是「又从头下了一遍」。
    现在先按缓存目录挑出缺失组，进度只按缺失数走。
    """
    semaphore = asyncio.Semaphore(CONCURRENCY)
    progress: list = [0, 0]  # [已处理 type 数, 新下载图标数]

    # 构建 iconID 分组，再按缓存目录筛掉已完成的组
    type_icon_map = _load_type_icon_map()
    icon_groups = _build_icon_groups(type_ids, type_icon_map)
    pending = _pending_groups(icon_groups, _cached_names())
    total = sum(missing for _icon_id, _tids, missing in pending)
    missing_by_icon = {icon_id: missing for icon_id, _tids, missing in pending}
    items = [(icon_id, tids) for icon_id, tids, _missing in pending]

    log.info(
        "候选=%d，按 iconID 分组 %d 组；已缓存/已标记 %d 组，本次待处理 %d 组 / %d 个 type",
        len(type_ids),
        len(icon_groups),
        len(icon_groups) - len(items),
        len(items),
        total,
    )

    if not items:
        if progress_cb:
            progress_cb(100, "图标已全部就绪")
        log.info("图标缓存已完整，无需下载")
        return

    # 后台轮询共享进度并上报（不侵入单个下载函数）
    async def _monitor():
        last = -1
        while progress[0] < total:
            processed = min(progress[0], total)
            if processed != last and progress_cb:
                progress_cb(int(processed / max(total, 1) * 100), f"图标 {processed}/{total}")
                last = processed
            await asyncio.sleep(0.2)

    monitor = asyncio.create_task(_monitor()) if items else None
    try:
        # 分批提交：一次性为「唯一图标数」建协程，内存按图标数涨
        # （实测 5000 个 → 堆峰值 32.3MB；全量 1.8 万 → 100MB+）。
        # 批内并发仍由 Semaphore(CONCURRENCY) 约束，批间顺序推进，并发上限不变。
        batch_size = CONCURRENCY * 4
        for i in range(0, len(items), batch_size):
            await asyncio.gather(
                *[
                    download_icon_for_group(session, icon_id, tids, semaphore, progress, count=missing_by_icon[icon_id])
                    for icon_id, tids in items[i : i + batch_size]
                ]
            )
    finally:
        if monitor is not None:
            monitor.cancel()
            try:
                await monitor
            except asyncio.CancelledError:
                pass

    if progress_cb:
        progress_cb(100, f"图标 {total}/{total}")

    log.info(
        "完成! 本次处理 %d 个 type / %d 组，新下载 %d 个图标（全量 %d 组）",
        total,
        len(items),
        progress[1],
        len(icon_groups),
    )


async def main(progress_cb=None, type_ids: list[int] | None = None):
    """批量拉取物品图标；未显式传入 `type_ids` 时优先走国内镜像恢复去重图标包，失败后回退逐组拉取。"""
    _current_icon_cache_dir()
    if type_ids is None:
        from services.infra.icon_seed_bootstrap import try_restore_icons_seed

        restored, msg = await asyncio.to_thread(try_restore_icons_seed, progress_cb)
        if restored:
            log.info("图标初始化完成（去重种子包）: %s", msg)
            return
        log.info("去重图标包未命中（%s），回退 EVE Image Server 逐组拉取", msg)
    if type_ids is not None:
        resolved_ids = [int(tid) for tid in type_ids if int(tid) > 0]
    else:
        # 预热 typeIDs.yaml（to_thread 解析，不阻塞事件循环）——
        # 让 _load_type_ids_with_icons 里的同步 load_yaml 命中缓存，避免卡住 29s
        from services.importers.sde_cache import load_yaml_async

        await load_yaml_async("typeIDs.yaml")
        # 优先从 SDE 缓存获取有图标的 type_id（减少无效 404 请求）
        resolved_ids = [tid for tid in _load_type_ids_with_icons() if tid > 0]
        if not resolved_ids:
            log.info("SDE 缓存不可用，降级到数据库查询")
            resolved_ids = [tid for tid in _get_type_ids_from_db() if tid > 0]

    if not resolved_ids:
        log.error("没有需要下载图标的物品")
        return

    log.info(f"候选物品数: {len(resolved_ids)}（已缓存的组在 download_all 里筛掉，不重复处理）")

    async with aiohttp.ClientSession(
        trust_env=True,
        headers={"Accept": "image/png", "User-Agent": "EveDataCrawler/1.0"},
        timeout=aiohttp.ClientTimeout(total=30),
        connector=aiohttp.TCPConnector(limit=CONCURRENCY, limit_per_host=CONCURRENCY),
    ) as session:
        await download_all(session, resolved_ids, progress_cb)


if __name__ == "__main__":
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    cli_ids = [int(arg) for arg in sys.argv[1:] if arg.isdigit() and int(arg) > 0]
    asyncio.run(main(type_ids=cli_ids or None))
