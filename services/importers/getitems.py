"""
物品数据拉取 — 从 SDE zip 本地解析 typeIDs.yaml / groupIDs.yaml / marketGroups.yaml

流程：
  1. 检查本地缓存 data/typeIDs.yaml 等是否存在
  2. 若不存在 → 下载 SDE zip(~112MB)，提取所需的 YAML 文件并缓存
  3. 解析 YAML → 批量写入 reference.db 的 item 表 + market_tree 表

首次拉取需要下载一次 SDE zip，后续跳过。
"""

import asyncio
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite
from tqdm import tqdm

from core.logger import log
from core.paths import reference_db_path
from core.sql_utils import chunked, in_placeholders
from services.importers.sde_cache import ensure_sde_cache, load_yaml_async, warn_if_sde_stale
from services.infra.db_locks import get_db_write_lock
from services.infra.init_check import ITEMS_NAMED_READY

DATABASE_PATH = reference_db_path()
_INITIAL_DATABASE_PATH = DATABASE_PATH


def _db_path() -> str:
    return DATABASE_PATH if DATABASE_PATH != _INITIAL_DATABASE_PATH else reference_db_path()


BATCH_SIZE = 500
START_TYPE_ID = 17  # 基础矿物 34+ 也在范围内


@asynccontextmanager
async def _ref_db():
    """reference.db 写库上下文：per-DB 写锁 + 连接。

    blueprints 步骤的 fill_missing_blueprint_names 与 sde_data 的 item 表更新
    可能并发写 reference.db，写库阶段显式串行防 database is locked。
    """
    async with get_db_write_lock("ref"):
        target = _db_path()
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        db = aiosqlite.connect(target, timeout=30)
        try:
            await db.__aenter__()  # 激活连接（启动后台线程）
            yield db
        finally:
            await db.close()


async def initialize_database():
    """初始化数据库结构"""
    async with _ref_db() as db:
        await db.execute("""
            CREATE TABLE IF NOT EXISTS item (
                type_id INTEGER PRIMARY KEY,
                en_name TEXT, zh_name TEXT,
                group_id INTEGER,
                en_group_name TEXT, zh_group_name TEXT,
                market_group_id INTEGER,
                en_market_group_name TEXT, zh_market_group_name TEXT,
                volume REAL, iconID INTEGER,
                meta_group_id INTEGER, category_id INTEGER
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS market_tree (
                market_group_id INTEGER PRIMARY KEY,
                parent_group_id INTEGER,
                en_name TEXT, zh_name TEXT, icon_id INTEGER
            )
        """)
        # 名称索引：item 表此前只有主键，剪贴板导入的名称解析只能全表扫 5 万行。
        # 老库由下次初始化补齐（这里先到先建，sde_loader 侧同样会建，IF NOT EXISTS 幂等）。
        from services.infra.item_kind import item_name_index_sql

        for idx_sql in item_name_index_sql():
            await db.execute(idx_sql)
        await db.commit()


# ─── 写入 item 表 ───


def _build_group_lookup(data: dict) -> dict[int, tuple[str, str]]:
    result: dict[int, tuple[str, str]] = {}
    for sid, item in data.items():
        gid = int(sid) if not isinstance(sid, int) else sid
        name = item.get("name", {}) or {}
        en = (name.get("en") or "") if isinstance(name, dict) else ""
        zh = (name.get("zh") or "") if isinstance(name, dict) else ""
        result[gid] = (en, zh)
    return result


async def write_items(progress_cb: Callable[[int, str], None] | None = None):
    """从缓存的 typeIDs.yaml + groupIDs.yaml + marketGroups.yaml 批量写入 item 表"""
    async with _ref_db() as db:
        c = await db.execute("SELECT COUNT(*) FROM item WHERE en_name IS NOT NULL AND en_name != ''")
        row = await c.fetchone()
        named = row[0] if row else 0
        if named >= ITEMS_NAMED_READY:
            log.info(f"所有物品信息已就绪 ({named} 条)，跳过")
            return

    log.info("加载 SDE YAML 数据...")
    if progress_cb:
        progress_cb(45, "加载 typeIDs.yaml...")
    type_ids = await load_yaml_async("typeIDs.yaml")
    if progress_cb:
        progress_cb(55, "加载 groupIDs.yaml...")
    groups = await load_yaml_async("groupIDs.yaml")
    if progress_cb:
        progress_cb(60, "加载 marketGroups.yaml...")
    mkt_groups = await load_yaml_async("marketGroups.yaml")

    group_names = _build_group_lookup(groups)
    mg_names = _build_group_lookup(mkt_groups)

    items = []
    for tid_str, tdata in type_ids.items():
        tid = int(tid_str) if not isinstance(tid_str, int) else tid_str
        if tid < START_TYPE_ID:
            continue

        name_data = tdata.get("name", {}) or {}
        en_name = (name_data.get("en") or "") if isinstance(name_data, dict) else ""
        zh_name = (name_data.get("zh") or "") if isinstance(name_data, dict) else ""
        group_id = tdata.get("groupID")
        volume = tdata.get("volume", 0.0)
        portion_size = int(tdata.get("portionSize") or 1)
        market_group_id = tdata.get("marketGroupID")

        en_group, zh_group = group_names.get(group_id, ("", ""))
        en_mkt, zh_mkt = mg_names.get(market_group_id, ("", ""))
        mg_entry = (
            (mkt_groups.get(market_group_id) or mkt_groups.get(str(market_group_id)) or {})
            if market_group_id is not None
            else {}
        )
        icon_id = (tdata.get("iconID") or 0) or (mg_entry.get("iconID", 0) if isinstance(mg_entry, dict) else 0) or 0

        items.append(
            (
                en_name,
                zh_name,
                group_id,
                en_group,
                zh_group,
                market_group_id,
                en_mkt,
                zh_mkt,
                volume,
                icon_id,
                portion_size,
                tid,
            )
        )

    if not items:
        log.info("没有需要写入的物品数据")
        return

    log.info(f"共 {len(items)} 个物品，写入数据库...")
    if progress_cb:
        progress_cb(70, f"写入 {len(items)} 条物品数据...")
    async with _ref_db() as db:
        cols_cur = await db.execute("PRAGMA table_info(item)")
        item_cols = {r[1] for r in await cols_cur.fetchall()}
        if "portion_size" not in item_cols:
            await db.execute("ALTER TABLE item ADD COLUMN portion_size INTEGER DEFAULT 1")
            await db.commit()
        for i in tqdm(range(0, len(items), BATCH_SIZE), desc="物品"):
            batch = items[i : i + BATCH_SIZE]
            await db.executemany(
                """INSERT INTO item
                   (en_name, zh_name, group_id, en_group_name, zh_group_name,
                    market_group_id, en_market_group_name, zh_market_group_name,
                    volume, iconID, portion_size, type_id)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(type_id) DO UPDATE SET
                       en_name = excluded.en_name,
                       zh_name = excluded.zh_name,
                       group_id = excluded.group_id,
                       en_group_name = excluded.en_group_name,
                       zh_group_name = excluded.zh_group_name,
                       market_group_id = excluded.market_group_id,
                       en_market_group_name = excluded.en_market_group_name,
                       zh_market_group_name = excluded.zh_market_group_name,
                       volume = excluded.volume,
                       iconID = excluded.iconID,
                       portion_size = excluded.portion_size""",
                batch,
            )
            # 每批提交一次：把单事务写锁持有时间从数秒降到 <200ms，
            # 避免并行初始化时其它写 reference.db 的步骤撞锁报 database is locked
            await db.commit()
            pct = 70 + int((i + len(batch)) / len(items) * 15)
            if progress_cb:
                progress_cb(pct, f"写入物品数据... {min(i + BATCH_SIZE, len(items))}/{len(items)}")
    log.info("物品数据写入完成")


# ─── 写入 market_tree 表 ───


async def write_market_tree():
    """从 marketGroups.yaml 写入 market_tree 表"""
    async with _ref_db() as db:
        c = await db.execute("SELECT COUNT(*) FROM market_tree")
        if (await c.fetchone())[0] > 500:
            log.info("market_tree 已就绪，跳过")
            return

    data = await load_yaml_async("marketGroups.yaml")
    if not data:
        return

    rows = []
    for sid, item in data.items():
        mgid = int(sid) if not isinstance(sid, int) else sid
        name_data = item.get("nameID", item.get("name", {})) or {}
        en = (name_data.get("en") or "") if isinstance(name_data, dict) else ""
        zh = (name_data.get("zh") or "") if isinstance(name_data, dict) else ""
        rows.append((mgid, item.get("parentGroupID"), en, zh, item.get("iconID", 0)))

    async with _ref_db() as db:
        await db.execute("DELETE FROM market_tree")
        await db.executemany(
            "INSERT INTO market_tree VALUES (?, ?, ?, ?, ?)",
            rows,
        )
        await db.commit()
    log.info(f"market_tree 写入完成，共 {len(rows)} 条")


# ─── 主入口 ───


async def main(progress_cb: Callable[[int, str], None] | None = None):
    """主流程：检查数据状态 → 如需更新则下载 SDE zip → 解析 YAML → 批量写入

    Args:
        progress_cb: 可选进度回调 (percent: 0-100, message: str)
    """
    await initialize_database()
    if progress_cb:
        progress_cb(5, "检查数据状态...")

    async with _ref_db() as db:
        c1 = await db.execute("SELECT COUNT(*) FROM item WHERE en_name IS NOT NULL AND en_name != ''")
        r1 = await c1.fetchone()
        named = r1[0] if r1 else 0
        c2 = await db.execute("SELECT COUNT(*) FROM market_tree")
        r2 = await c2.fetchone()
        mt_cnt = r2[0] if r2 else 0

    if named >= ITEMS_NAMED_READY and mt_cnt > 500:
        log.info(f"所有数据已就绪（item={named}, market_tree={mt_cnt}），跳过")
        # 02-03 A 段：数据「就绪」不等于「新鲜」——旧 SDE 源已冻结在 2025-07-07，
        # 这里检查官方 build 号并告警（只告警，不触发重导：新发布源布局适配属 B 段）。
        try:
            await warn_if_sde_stale()
        except Exception:
            # 吞的是「新鲜度检查自身的异常」——它只是告警，绝不能拦住初始化
            log.exception("SDE 新鲜度检查失败（不影响初始化）")
        if progress_cb:
            progress_cb(90, "检查缺失名称...")
        await fill_missing_item_names_from_esi(progress_cb)
        if progress_cb:
            progress_cb(100, "数据已就绪")
        return

    if progress_cb:
        progress_cb(10, "下载/加载 SDE 数据包...")

    def _sde_progress(pct: int, msg: str):
        # SDE 下载 0-99 映射到步骤 10-39，与后续解析(40+)连续，避免进度条跳变
        if progress_cb:
            progress_cb(10 + int(pct * 0.3), msg)

    await ensure_sde_cache(_sde_progress)
    if named < ITEMS_NAMED_READY:
        if progress_cb:
            progress_cb(40, "解析物品 YAML 数据...")
        await write_items(progress_cb)
    if mt_cnt <= 500:
        if progress_cb:
            progress_cb(85, "写入市场分类树...")
        await write_market_tree()
    # ESI 补拉：SDE YAML 中缺失名称的物品（如 21009 等）
    if progress_cb:
        progress_cb(90, "补拉缺失名称...")
    await fill_missing_item_names_from_esi(progress_cb)
    if progress_cb:
        progress_cb(100, "完成")
    log.info("物品数据初始化完成")


# ─── 蓝图名称补拉 ───


async def fill_missing_blueprint_names():
    """补充 item 表中缺失的蓝图名称

    优先从缓存的 typeIDs.yaml 补拉，缓存不可用时降级到 SDE API。
    """
    async with _ref_db() as db:
        from core.paths import blueprint_db_path

        bp_db = blueprint_db_path()
        await db.execute("ATTACH DATABASE ? AS bp_db", (bp_db,))
        c = await db.execute("SELECT DISTINCT blueprint_type_id FROM bp_db.blueprint_activities")
        all_bp_ids = [r[0] async for r in c]
        await db.execute("DETACH DATABASE bp_db")

        missing: list[int] = []
        for batch_ids in chunked(all_bp_ids, 450):
            ph = in_placeholders(len(batch_ids))
            c = await db.execute(
                f"SELECT type_id FROM item WHERE type_id IN ({ph}) AND (zh_name IS NULL OR zh_name = '')",
                batch_ids,
            )
            missing.extend([r[0] async for r in c])

    if not missing:
        log.info("所有蓝图名称已完整，无需补拉")
        return

    log.info(f"发现 {len(missing)} 个蓝图缺少名称，正在补拉...")

    type_ids_data = await load_yaml_async("typeIDs.yaml")
    if type_ids_data:
        batch = []
        for i, tid in enumerate(missing):
            # typeIDs.yaml 键为 int（yaml 未加引号解析），兼容字符串键
            td = type_ids_data.get(tid) or type_ids_data.get(str(tid))
            if not td:
                continue
            nd = td.get("name", {}) or {}
            en = (nd.get("en") or "") if isinstance(nd, dict) else ""
            zh = (nd.get("zh") or "") if isinstance(nd, dict) else ""
            if en or zh:
                batch.append((en, zh, tid))
            if len(batch) >= 50 or (i == len(missing) - 1 and batch):
                async with _ref_db() as db:
                    await db.executemany("UPDATE item SET en_name=?, zh_name=? WHERE type_id=?", batch)
                    await db.commit()
                log.info(f"  已写入 {len(batch)} 条 ({i + 1}/{len(missing)})")
                batch.clear()
        log.info(f"补拉完成，共修复 {len(missing)} 个蓝图名称")
        return

    # 降级到官方 ESI 类型接口（并发 + 全局限流，复用 services.esi.client 的 APIClient）。
    # 旧实现打的是第三方 `sde.jita.space`（已不可达，且按旧 SDE 的 {en,zh} dict 解析
    # `name`）—— 现行 ESI 的 `name` 是**字符串**，必须按 language 分别请求（02-12）。
    from services.esi.client import APIClient

    log.info("本地缓存不可用，降级到 ESI 类型接口补拉...")
    BATCH = 50
    fixed = 0

    async def _fetch_one(client: APIClient, tid: int) -> tuple[int, str, str] | None:
        async def _get(lang: str) -> str:
            data = await client.fetch(
                f"https://esi.evetech.net/latest/universe/types/{tid}/?datasource=tranquility&language={lang}"
            )
            return _esi_name(data)

        zh, en = await asyncio.gather(_get("zh"), _get("en"))
        return (tid, en, zh) if (en or zh) else None

    async with APIClient(concurrency=10, timeout=30) as client:
        for start in range(0, len(missing), BATCH):
            batch_ids = missing[start : start + BATCH]
            results = await asyncio.gather(*[_fetch_one(client, tid) for tid in batch_ids])
            updates = []
            for r in results:
                if r is None:
                    continue
                tid, en, zh = r
                if en or zh:
                    updates.append((en, zh, tid))
            if updates:
                async with _ref_db() as db:
                    await db.executemany(
                        "UPDATE item SET en_name=COALESCE(NULLIF(?, ''), en_name), "
                        "zh_name=COALESCE(NULLIF(?, ''), zh_name) WHERE type_id=?",
                        updates,
                    )
                    await db.commit()
                fixed += len(updates)
                log.info(f"  已修复 {fixed}/{len(missing)}")
    if fixed < len(missing):
        log.warning("补拉完成，共修复 %s/%s 个蓝图名称（失败项下次初始化重试）", fixed, len(missing))
    else:
        log.info(f"补拉完成，共修复 {fixed} 个蓝图名称")


def _esi_name(data: dict | None) -> str:
    """现行 ESI `/universe/types/{id}/` 的 `name` 是**字符串**（旧 SDE 是 {en,zh} dict）。

    02-12：旧降级分支按 dict 解析，即使站点复活也永远拿不到名字。
    """
    if isinstance(data, dict):
        name = data.get("name")
        return name if isinstance(name, str) else ""
    return ""


async def fill_missing_item_names_from_esi(progress_cb: Callable[[int, str], None] | None = None):
    """从 ESI 补拉 item 表中缺失名称的物品（并发 + 全局限流）。

    用于:
      1. type_id < 178（被 START_TYPE_ID 跳过的基础矿物等）
      2. type_id >= 178 但 YAML 中没有 name 字段（如 21009 等）
    """
    async with _ref_db() as db:
        c = await db.execute(
            "SELECT type_id FROM item WHERE (zh_name IS NULL OR zh_name = '') OR (en_name IS NULL OR en_name = '')"
        )
        missing = [r[0] async for r in c]

    if not missing:
        log.info("所有物品名称已完整，无需补拉")
        if progress_cb:
            progress_cb(100, "名称已完整")
        return

    log.info(f"发现 {len(missing)} 个物品缺少名称，从 ESI 并发补拉...")
    from services.esi.client import APIClient

    BATCH = 100
    fixed = 0

    async def _fetch_one(client: APIClient, tid: int) -> tuple[int, str, str]:
        """并发获取单个物品的 zh + en 名称"""
        base = f"https://esi.evetech.net/latest/universe/types/{tid}/?datasource=tranquility&language="

        async def _get(lang: str) -> str:
            data = await client.fetch(base + lang)
            return (data or {}).get("name", "") or ""

        zh, en = await asyncio.gather(_get("zh"), _get("en"))
        return tid, en, zh

    # APIClient 内部自带 ESI 全局限流(20 req/s) + 并发控制 + 429 重试
    async with APIClient(concurrency=20, timeout=15) as client:
        for start in range(0, len(missing), BATCH):
            batch = missing[start : start + BATCH]
            results = await asyncio.gather(*[_fetch_one(client, tid) for tid in batch])
            updates = [(en, zh, tid) for tid, en, zh in results if en or zh]
            if updates:
                async with _ref_db() as db:
                    await db.executemany(
                        "UPDATE item SET en_name=COALESCE(NULLIF(?, ''), en_name), "
                        "zh_name=COALESCE(NULLIF(?, ''), zh_name) WHERE type_id=?",
                        updates,
                    )
                    await db.commit()
                fixed += len(updates)
                log.info(f"  已修复 {fixed}/{len(missing)}")

            pct = min(95, int((start + BATCH) / len(missing) * 100))
            if progress_cb:
                progress_cb(pct, f"名称补拉... {min(start + BATCH, len(missing))}/{len(missing)}")

    log.info(f"ESI 补拉完成，共修复 {fixed}/{len(missing)} 个物品名称")
    if progress_cb:
        progress_cb(100, f"名称修复: {fixed}/{len(missing)}")


if __name__ == "__main__":
    asyncio.run(main())
